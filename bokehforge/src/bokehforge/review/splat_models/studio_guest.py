"""Runs entirely inside Bubblewrap. No network client, secrets or host job paths."""

import base64
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import os
from pathlib import Path
import random
import shutil
import socket
import subprocess
import sys
import traceback

CHECKPOINT = Path("/work/checkpoint.blend")


def supervise():
    # Blender writes native logs to stdout. Give protocol replies a separate FD.
    channel = os.dup(1)
    while True:
        status = subprocess.call(
            ["/app/blender", "-b", "--factory-startup", "--disable-autoexec",
             "-t", "6", "--python-exit-code", "47", "--python", "/run.py", "--", str(channel)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, pass_fds=(channel,),
        )
        if status in (0, 47):
            return status


def checkpoint():
    import bpy
    temporary = CHECKPOINT.with_suffix(".new.blend")
    bpy.ops.wm.save_as_mainfile(filepath=str(temporary), copy=True, compress=True, check_existing=False)
    temporary.replace(CHECKPOINT)


def image(path):
    path = Path(path).resolve()
    if not path.is_relative_to("/work") or not path.is_file() or path.stat().st_size > 7 * 1024**2:
        raise ValueError("Use a PNG or JPEG under /work smaller than 7 MiB")
    raw = path.read_bytes()
    if not raw.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
        raise ValueError("Expected PNG or JPEG")
    return {"image": base64.b64encode(raw).decode("ascii")}


def perform(command, scope, job):
    import bpy
    action = command["action"]
    if action == "python":
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            exec(compile(command["code"], "artist.py", "exec"), scope)
        return {"text": output.getvalue()[-10000:] or "OK"}
    if action == "view":
        return image(command["path"])
    if action == "checkpoint":
        checkpoint()
        return {"text": "Saved /work/checkpoint.blend"}
    if action == "submit":
        from finish_scene import finish_asset
        for name in job["artifacts"]:
            source = Path("/work") / name
            if not source.is_file() or source.is_symlink() or not 0 < source.stat().st_size <= 8 * 1024**2:
                raise ValueError(f"Write the requested {name} in /work before submitting (max 8 MiB)")
            shutil.copyfile(source, Path("/out") / name)
        if bpy.context.object and bpy.context.object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        checkpoint()
        try:
            bpy.ops.file.pack_all()
            return {"inventory": finish_asset(dict(job, mode="submit"))}
        except Exception:
            bpy.ops.wm.open_mainfile(filepath=str(CHECKPOINT), load_ui=False, use_scripts=False)
            raise
    raise ValueError("Unknown studio command")


def serve():
    import bpy
    import bmesh
    import mathutils
    import numpy as np

    channel = os.fdopen(int(sys.argv[-1]), "wb")

    def send(value):
        channel.write(json.dumps(value, allow_nan=False).encode() + b"\n")
        channel.flush()

    try:
        socket.socket()
    except PermissionError:
        pass
    else:
        raise RuntimeError("Network policy unavailable")
    if Path("/home").exists() or any(k.startswith("OPENAI") for k in os.environ):
        raise RuntimeError("Unexpected host access")
    sys.path.insert(0, "/")
    job = json.loads(Path("/input/job.json").read_text())
    recovered = CHECKPOINT.exists()
    if recovered:
        bpy.ops.wm.open_mainfile(filepath=str(CHECKPOINT), load_ui=False, use_scripts=False)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    random.seed(job["seed"])
    np.random.seed(job["seed"] % 2**32)
    scope = {"__name__": "__main__", "bpy": bpy, "np": np, "Path": Path,
             "mathutils": mathutils, "bmesh": bmesh}
    send({"ready": True, "recovered": recovered})
    for line in sys.stdin.buffer:
        try:
            send(perform(json.loads(line), scope, job))
        except BaseException:
            send({"error": traceback.format_exc()[-3000:]})


if __name__ == "__main__":
    if "--" in sys.argv:
        serve()
    else:
        sys.exit(supervise())
