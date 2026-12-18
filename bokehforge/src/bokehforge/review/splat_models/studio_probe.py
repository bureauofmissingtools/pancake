"""Verify isolation before any network requests or generated program runs."""

from pathlib import Path
import os
import socket

import bmesh
import bpy
import numpy

if bpy.app.version < (5, 0, 0):
    raise RuntimeError("Use Blender 5 or newer for native generation")
if Path("/home").exists() or any(k.startswith("OPENAI") for k in os.environ):
    raise RuntimeError("Unexpected sandbox environment")
try:
    socket.socket()
except PermissionError:
    pass
else:
    raise RuntimeError("Sandbox network controls unavailable")
