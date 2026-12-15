"""Host side of the persistent Blender renderer. Only registered assets reach this process."""

from collections import deque
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess

from PIL import Image

from .splat_library import file_revision


WORKER = Path(__file__).resolve().parents[1] / "data/_cycles_asset.py"
LOG = logging.getLogger(__name__)


def blender():
    if os.environ.get("BLENDER"):
        return os.environ["BLENDER"]
    executable = shutil.which("blender")
    snap = Path("/snap/blender/current/blender")
    if executable == "/snap/bin/blender" and snap.is_file():
        return str(snap)
    return executable or "blender"


def receive(process):
    tail = deque(maxlen=12)
    for line in process.stdout:
        if line.startswith("REVIEW "):
            return json.loads(line[7:])
        tail.append(line)
    if not process.stdin.closed:
        LOG.warning("Blender stopped: %s", "".join(tail).strip())
    raise ValueError("Blender stopped rendering. Check the server log and reopen the asset.")


class CyclesWorker:
    """One process per open viewport. A reply releases the next coalesced camera pose."""

    def __init__(self, source, version, directory):
        self.source = source
        self.version = version
        self.image = Path(directory) / "image.png"
        self.size = None
        try:
            self.process = subprocess.Popen(
                [blender(), "--background", "--factory-startup", "--disable-autoexec",
                 "--python-exit-code", "1", "--python", str(WORKER), "--", str(source), directory],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, errors="replace", start_new_session=os.name == "posix",
            )
        except FileNotFoundError as exc:
            raise ValueError("Install Blender on the Stackroom host or set BLENDER to its executable.") from exc

    def send(self, op, *, frame):
        self.size = frame["width"], frame["height"]
        self.process.stdin.write(json.dumps({**frame, "size": self.size}, allow_nan=False) + "\n")
        self.process.stdin.flush()

    def read(self):
        message = receive(self.process)
        if "error" in message:
            raise ValueError(f"Blender Cycles: {message['error']}")
        if "bounds" in message:
            if file_revision(self.source.stat()) != self.version:
                raise ValueError("The Blender asset changed while loading. Refresh the library.")
            return message
        if not message.get("done") or not self.size:
            raise ValueError("Unexpected Cycles response.")
        with Image.open(self.image) as rgba:
            if rgba.mode != "RGBA" or rgba.size != self.size:
                raise ValueError("Unexpected Cycles frame dimensions.")
            matte = Image.new("RGBA", self.size, (25, 25, 25, 255))
            matte.alpha_composite(rgba)
        self.image.unlink()
        return matte.tobytes()

    def close(self):
        self.process.stdin.close()
