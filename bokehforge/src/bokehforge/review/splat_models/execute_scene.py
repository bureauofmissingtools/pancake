"""Untrusted phase. Always invoked inside the OS sandbox."""

import json
from pathlib import Path
import random
import shutil

import bpy
import numpy as np

folder = Path("/input")
job = json.loads((folder / "program.json").read_text())
if (folder / "draft.blend").exists():
    bpy.ops.wm.open_mainfile(filepath="/input/draft.blend", load_ui=False, use_scripts=False)
else:
    bpy.ops.wm.read_factory_settings(use_empty=True)
random.seed(job["seed"])
np.random.seed(job["seed"] % (2**32))
exec(compile(job["code"], "artist.py", "exec"), {"__name__": "__main__"})
if bpy.context.object and bpy.context.object.mode != "OBJECT":
    bpy.ops.object.mode_set(mode="OBJECT")
bpy.context.scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath="/tmp/state.blend", compress=True, check_existing=False)
shutil.copyfile("/tmp/state.blend", "/output/raw.blend")
