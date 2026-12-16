"""Job-local checkpoints and isolated runtime for procedural Blender geometry."""

import base64
import json
import os
from pathlib import Path
import subprocess
import sys

from .runtime import atomic_json, retry, sha256, stage

PACKAGE = "quickjs-ng==0.18.0.2"


def prepare(runtime, install_client, package_installer):
    if not runtime.client_ready():
        install_client(runtime)
    root = runtime.client.parent / PACKAGE.replace("==", "-")
    python = root / "bin/python"
    if not python.is_file() or not (root / "ready").exists():
        stage("Installing the isolated surface construction runtime")
        uv = package_installer(root.parent)
        env = {k: v for k, v in os.environ.items() if not k.startswith("OPENAI_")}
        if not python.is_file():
            subprocess.run([uv, "venv", "--python", sys.executable, root], env=env, check=True)
        subprocess.run([uv, "pip", "install", "--python", python, PACKAGE], env=env, check=True)
        subprocess.run([python, "-I", "-c", "import quickjs"], env=env, check=True)
        (root / "ready").touch()
    return python


def construct(request, payload, runtime, python, api_env):
    folder = request.parent
    plan = folder / "plan.json"
    parts = folder / "parts.json"
    job = payload["job"]
    for attempt in range(3):
        if not plan.exists():
            client = [runtime.client_python, Path(__file__).with_name("construction.py"), request]
            retry("construction plan", lambda: subprocess.run(client, env=api_env, check=True))
        saved = json.loads(plan.read_text())
        if any(saved[key] != job[key] for key in ("prompt", "seed")):
            raise ValueError("Construction checkpoint mismatch")
        stage("Compiling parametric surfaces and fibers")
        command = [python, "-I", Path(__file__).with_name("design_runtime.py")]
        result = subprocess.run(command, cwd=folder, env={}, timeout=100, capture_output=True, text=True)
        try:
            if result.returncode:
                raise ValueError(result.stdout[:500] or "Reduce geometry memory use")
            validate(json.loads(parts.read_text()))
            payload.update(draft=sha256(plan))
            atomic_json(request, payload)
            return
        except (ValueError, TypeError, KeyError, IndexError) as error:
            if attempt == 2:
                raise ValueError("Could not compile the construction plan") from None
            stage("Correcting invalid geometry in the construction plan")
            (folder / "correction.txt").write_text(
                f"Correct your first draft below. Preserve this design and return the full corrected body. "
                f"Compilation issue: {str(error)[:500]}\n{saved['code']}")
            plan.replace(folder / f"plan-error-{attempt}.json")


def validate(data):
    import numpy as np

    materials = data["materials"]
    if not (1 <= len(materials) <= 256) or not (data["parts"] or data["hairs"]):
        raise ValueError("Expected material assignments and geometry")
    for spec in materials:
        if not isinstance(spec, dict) or not isinstance(spec["name"], str):
            raise ValueError("Invalid material description")
        if "density" in spec:
            n = spec["n"]
            if (type(n) != int or not 8 <= n <= 128 or not 0 < spec["extinction"] < 1000
                    or len(base64.b64decode(spec["density"], validate=True)) != n**3):
                raise ValueError("Invalid density field")
        for key in ("color", "tint", "absorb", "emission"):
            if key not in spec and key != "color":
                continue
            value = spec[key]
            if isinstance(value, str):
                value = value.removeprefix("#")
                if len(value) not in (3, 6, 8) or int(value, 16) < 0:
                    raise ValueError("Expected hex color")
            elif not isinstance(value, list) or len(value) != 3 or not np.isfinite(value).all():
                raise ValueError("Invalid color")
        if "grain" in spec:
            if not np.isfinite(np.broadcast_to(spec["grain"], (3,))).all():
                raise ValueError("Invalid grain wavelengths")
        for key in ("roughness", "metal", "transmission", "coat", "ior", "sheen", "anisotropy",
                    "film", "sss", "scatter", "bump", "polish", "strength"):
            if key in spec or key == "roughness":
                if not isinstance(spec[key], (float, int)) or not np.isfinite(spec[key]):
                    raise ValueError(f"Invalid {key} value")
    for pieces in (data["parts"], data["hairs"]):
        for piece in pieces:
            m, points, values = piece[:3]
            if type(m) is not int or not 0 <= m < len(materials):
                raise ValueError("Invalid material id")
            p = np.asarray(points, dtype=float)
            if p.ndim != 2 or p.shape[1] != 3 or len(p) < 2 or not np.all(np.abs(p) < 10000):
                raise ValueError(f"Invalid positions in {materials[m]['name']}")
            if pieces is data["parts"]:
                if len(piece) != 4 or not values or any(len(f) < 3 or len(set(f)) != len(f) or
                                     any(type(i) is not int or not 0 <= i < len(p) for i in f) for f in values):
                    raise ValueError(f"Invalid face in {materials[m]['name']}")
            elif np.shape(values) != (len(points),) or not np.all(np.abs(np.asarray(values, float)) < 100):
                raise ValueError("Invalid strand radii")


def pack(folder, payload, executable):
    stage("Packing local geometry and optical materials for Cycles")
    plan = folder / "plan.json"
    source = folder / "source.blend"
    metadata = folder / "generation.json"
    if source.exists() and metadata.exists():
        previous = json.loads(metadata.read_text())
        if (previous.get("plan_sha256") == payload["construction"] and
                previous.get("blend_sha256") == sha256(source)):
            return
    if (sha256(plan) != payload["construction"] or
            sha256(folder / "parts.json") != payload["parts_sha256"]):
        raise ValueError("Construction changed after compilation")
    job = payload["job"]
    receipt = dict(prompt=job["prompt"], label=" ".join(job["prompt"].split())[:140],
                   seed=job["seed"], model="Text-to-Blender", method="parametric-v3-medium", checked=payload.get("checked"), revised=payload.get("revised"),
                   planner=json.loads(plan.read_text())["model"], plan_sha256=sha256(plan),
                   up="z", extent_m=job["extent_m"], runtime=PACKAGE)
    if (folder / "studio.png").exists():
        receipt.update(source_photo_sha256=sha256(folder / "studio.png"), image_api={"model": "gpt-image-2.6"})
    atomic_json(folder / "generation.json", receipt)
    env = {k: v for k, v in os.environ.items() if not k.startswith("OPENAI_")}
    subprocess.run([executable, "--background", "--factory-startup", "--disable-autoexec",
                    "--python-exit-code", "1", "--python", str(Path(__file__).with_name("pack.py")),
                    "--", str(folder)], check=True, env=env)
    receipt.update(json.loads((folder / "inventory.json").read_text()))
    receipt["blend_sha256"] = sha256(folder / "source.blend")
    atomic_json(folder / "generation.json", receipt)
    (folder / "parts.json").unlink(missing_ok=True)


def edited_code(code, response):
    """Apply only unambiguous edits in order, retaining the original if none match."""
    text = response.strip()
    if text.startswith("```"):
        text = text.partition("\n")[2].removesuffix("```")
    try:
        pairs = json.loads(text)
    except ValueError:
        return code
    if not isinstance(pairs, list) or len(pairs) > 10:
        return code
    for pair in pairs:
        if (isinstance(pair, list) and len(pair) == 2 and all(isinstance(s, str) for s in pair)
                and pair[0] and code.count(pair[0]) == 1):
            code = code.replace(*pair)
    return code


def inspect_geometry(request, payload, runtime, python, api_env, executable):
    """Refine the numerical draft before packing. An invalid edit leaves the checkpoint intact."""
    from tempfile import TemporaryDirectory

    folder = request.parent
    plan = folder / "plan.json"
    edits = folder / "edits.json"
    if not edits.exists():
        stage("Checking attachments and silhouettes from four Cycles views")
        env = {k: v for k, v in os.environ.items() if not k.startswith("OPENAI_")}
        subprocess.run([executable, "--background", "--factory-startup", "--disable-autoexec",
                        "--python-exit-code", "1", "--python", str(Path(__file__).with_name("pack.py")),
                        "--", str(folder), "--proof"], check=True, env=env)
        stage("Checking the construction against the requested assembly")
        command = [runtime.client_python, Path(__file__).with_name("construction.py"), request, "--inspect"]
        retry("checking attachments", lambda: subprocess.run(command, env=api_env, check=True))
    saved = json.loads(plan.read_text())
    code = edited_code(saved["code"], json.loads(edits.read_text())["response"])
    revised = False
    if code != saved["code"]:
        stage("Validating geometric corrections")
        with TemporaryDirectory(dir=folder) as temp:
            draft = Path(temp)
            atomic_json(draft / "plan.json", dict(saved, code=code))
            result = subprocess.run([python, "-I", Path(__file__).with_name("design_runtime.py")],
                                    cwd=draft, env={}, timeout=100, capture_output=True)
            if not result.returncode:
                try:
                    validate(json.loads((draft / "parts.json").read_text()))
                except (ValueError, TypeError, KeyError, IndexError):
                    stage("Rejected malformed geometry edits")
                else:
                    atomic_json(folder / "initial.json", saved)
                    (draft / "plan.json").replace(plan)
                    (draft / "parts.json").replace(folder / "parts.json")
                    revised = True
            else:
                stage("Rejected noncompiling geometry edits")
    payload.update(checked=True, revised=revised, completed_steps=2, construction=sha256(plan),
                   parts_sha256=sha256(folder / "parts.json"))
    atomic_json(request, payload)
