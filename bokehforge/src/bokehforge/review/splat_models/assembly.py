"""Resume legacy, already compiled numerical geometry. New jobs use native_job."""

import base64
import json
import os
from pathlib import Path
import subprocess

from .runtime import atomic_json, sha256, stage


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
    validate(json.loads((folder / "parts.json").read_text()))
    job = payload["job"]
    receipt = dict(prompt=job["prompt"], label=" ".join(job["prompt"].split())[:140],
                   seed=job["seed"], model="Text-to-Blender", method="parametric-v3-medium", checked=payload.get("checked"), revised=payload.get("revised"),
                   planner=json.loads(plan.read_text())["model"], plan_sha256=sha256(plan),
                   up="z", extent_m=job["extent_m"], runtime="legacy-arrays")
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
