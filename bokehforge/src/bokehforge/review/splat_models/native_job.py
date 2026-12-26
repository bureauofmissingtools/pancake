"""Launch a disposable studio or resume a legacy Blender checkpoint."""

import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from PIL import Image

from . import isolation
from .runtime import atomic_json, retry, sha256, stage
from .studio_session import ARTIFACTS

HERE = Path(__file__).parent
METHOD = "native-studio-1"


def sheet(files, dest, cols=2):
    with Image.open(files[0]) as first:
        w, h = first.size
    if max(w, h) > 2048:
        raise ValueError("Oversized proof")
    canvas = Image.new("RGB", (cols*w, len(files)//cols*h))
    for i, path in enumerate(files):
        with Image.open(path) as image:
            if image.size != (w,h):
                raise ValueError("Invalid proof dimensions")
            canvas.paste(image, (i % cols*w, i//cols*h))
    canvas.save(dest)


def inspect(executable, folder, raw, mode, job):
    info = folder / "info.json"
    atomic_json(info, dict(job, mode=mode))
    inputs = {"raw.blend": raw, "info.json": info}
    if mode == "final":
        inputs.update({"transfer.py": HERE / "transfer.py", "maps.png": folder / "maps.png"})
    indices = {"draft": range(6), "guide": range(4), "final": range(4,6), "polished": range(4,6)}[mode]
    with TemporaryDirectory(dir=folder) as scratch:
        tmp = Path(scratch)
        files = {f"{i}.png": tmp / f"{i}.png" for i in indices}
        inventory = folder / f"{mode}-inventory.json"
        clean = folder / f"{mode}.blend"
        isolation.run(executable, HERE / "finish_scene.py", inputs,
                      {"clean.blend": tmp / "clean.blend", "inventory.json": tmp / "inventory.json", **files},
                      timeout=480)
        if mode in ("draft", "guide"):
            sheet(list(files.values())[:4], folder / f"{mode}.png")
        if mode != "guide":
            sheet(list(files.values())[-2:], folder / ("detail.png" if mode == "draft" else "verified.png" if mode == "final" else "polished.png"))
        data = json.loads((tmp / "inventory.json").read_text())
        atomic_json(inventory, data)
        (tmp / "clean.blend").replace(clean)
        return data


def generate(runtime, request, payload, executable, api_env):
    folder = request.parent
    job = payload["job"]
    checkpoint = folder / "studio-job.json"
    if checkpoint.exists() and json.loads(checkpoint.read_text()) != job:
        raise ValueError("Studio checkpoint mismatch")
    artifacts = payload.get("artifacts", [])
    if (not isinstance(artifacts, list) or any(not isinstance(k, str) or k not in ARTIFACTS for k in artifacts)
            or len(set(artifacts)) != len(artifacts)):
        raise ValueError("Unknown studio deliverables")
    # Only old interrupted jobs have a fixed-pass checkpoint.
    if not checkpoint.exists():
        for stale in folder.glob(".studio-*"):
            if stale.is_dir() and not stale.is_symlink():
                shutil.rmtree(stale)
        result = subprocess.run([runtime.client_python, HERE / "autonomous.py", executable],
                                env=api_env, cwd=folder)
        if result.returncode:
            raise SystemExit(result.returncode)  # Preserve the last SDK error line.
        report = json.loads((folder / "generation.json").read_text())
        payload.update(completed_steps=2, studio_digest=report["blend_sha256"])
        atomic_json(request, payload)
        return
    atomic_json(checkpoint, job)
    stage("Checking the Blender isolation boundary")
    isolation.run(executable, HERE / "studio_probe.py", {}, {}, timeout=35)

    def ask(mode, file):
        if file.exists():
            return
        retry(mode, lambda: subprocess.run([runtime.client_python, HERE / "studio_agent.py",
                                          mode, file.name], env=api_env, check=True, cwd=folder))

    def execute(mode, output, previous=None):
        if (folder / f"{output}.blend").exists():
            return
        program = folder / f"{mode}.json"
        raw = folder / "raw.blend"
        for attempt in range(4):
            ask(mode, program)
            inputs = {"program.json": program, "studio.png": folder / "studio.png"}
            if previous:
                inputs["draft.blend"] = folder / previous
            try:
                stage("Executing Blender Python in a private studio")
                isolation.run(executable, HERE / "execute_scene.py", inputs, {"raw.blend": raw})
                stage("Validating evaluated geometry and inspecting Cycles proofs")
                inspect(executable, folder, raw, output, job)
                break
            except isolation.ExecutionError as error:
                if attempt == 3:
                    raise RuntimeError(f"Blender could not finish {mode} after four attempts") from error
                stage("Correcting the current script against Blender diagnostics")
                atomic_json(program.with_suffix(".error"),
                            dict(code=json.loads(program.read_text())["code"], error=str(error)))
                program.replace(folder / f"{mode}-failed-{attempt}.json")
            finally:
                raw.unlink(missing_ok=True)

    stage("Observing the complete subject and its exposed surfaces")
    ask("observe", folder / "studio.png")
    stage("Designing native Blender geometry and shaders")
    execute("build", "draft")
    stage("Inspecting details against the original observations and revising the scene")
    execute("revise", "guide", "draft.blend")
    stage("Reconstructing surface appearance from geometry-conditioned observations")
    ask("paint", folder / "paint.png")
    from .registration import register
    register(folder)
    stage("Fitting surface fields and checking relief under shifted illumination")
    guide = json.loads((folder / "guide-inventory.json").read_text())
    final = folder / "final.blend"
    if not final.exists():
        inspect(executable, folder, folder / "guide.blend", "final", dict(job, frames=guide["frames"]))
    stage("Comparing the projected result under new lighting and refining the same scene")
    execute("polish", "polished", "final.blend")
    final = folder / "polished.blend"
    payload.update(completed_steps=2, studio_digest=sha256(final))
    atomic_json(request, payload)


def publish(folder, payload):
    source = folder / "source.blend"
    receipt = folder / "generation.json"
    digest = payload["studio_digest"]
    if source.exists() and receipt.exists() and sha256(source) == digest:
        report = json.loads(receipt.read_text())
        if report.get("blend_sha256") != digest:
            raise ValueError("Studio receipt changed after inspection")
        for name in payload.get("artifacts", []):
            if name not in ARTIFACTS or sha256(folder / name) != report.get("artifacts", {}).get(name):
                raise ValueError("Studio artifact changed after inspection")
        return
    final = folder / "polished.blend"
    if not final.is_file() or sha256(final) != digest:
        raise ValueError("Studio export changed after inspection")
    report = json.loads((folder / "final-inventory.json").read_text())
    fresh = json.loads((folder / "polished-inventory.json").read_text())
    report.update(fresh)
    report.pop("frames")
    job = payload["job"]
    atomic_json(receipt, dict(**report, prompt=job["prompt"], seed=job["seed"], extent_m=job["extent_m"],
                              method=METHOD, model="Text-to-Blender", planner="gpt-6.3-astra",
                              label=" ".join(job["prompt"].split())[:140], checked=True, revised=True,
                              blend_sha256=digest, source_photo_sha256=sha256(folder / "studio.png"),
                              scripts={k: sha256(folder / f"{k}.json") for k in ("build", "revise", "polish")}))
    final.replace(source)
    for name in ("draft.blend", "guide.blend", "final.blend"):
        (folder / name).unlink(missing_ok=True)
