"""Prepare immutable, range-addressable Spark assets on first use."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import os
from pathlib import Path
import re
from shutil import copyfile
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock

from filelock import FileLock, Timeout
import numpy as np

from .events import Events
from .splat_library import PLY_SCALARS, file_revision, ply_header, read_object, write_render_ply

LOG = logging.getLogger(__name__)
SPARK_REV = "ffe210dc0a45d0515a06c9235878108112827d61"  # @sparkjsdev/spark 2.4.0
CACHE_FORMAT = "rad-2.4.0-quick-v1"


def geometry(source, header, progress):
    """Match PlayCanvas GSplatData.calcAabb before LoD reduction or quantization."""
    if not header.vertex_first or any(kind not in PLY_SCALARS for _, kind in header.fields):
        raise ValueError("Spark needs a scalar, vertex-first Gaussian PLY.")
    dtype = np.dtype([(name, "<" + PLY_SCALARS[kind]) for name, kind in header.fields])
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    antialias = False
    with source.open("rb") as stream:
        for line in stream.read(header.offset).lower().splitlines():
            if line.startswith(b"comment "):
                tag = line[8:].strip()
                if tag.startswith(b"splatrendermode:"):
                    antialias = tag.partition(b":")[2].strip() == b"mip"
                elif tag.startswith(b"postshot.anti_aliasing="):
                    antialias = tag.endswith(b"=1")
        for start in range(0, header.count, 65536):
            count = min(65536, header.count - start)
            rows = np.fromfile(stream, dtype=dtype, count=count)
            if len(rows) != count:
                raise ValueError("Truncated Gaussian PLY.")
            radius = 2 * np.exp(np.maximum.reduce([rows[f"scale_{i}"] for i in range(3)]).astype(float))
            xyz = np.array([rows[name] for name in "xyz"])
            valid = np.isfinite(radius) & np.isfinite(xyz).all(axis=0)
            if valid.any():
                lo = np.minimum(lo, (xyz[:, valid] - radius[valid]).min(axis=1))
                hi = np.maximum(hi, (xyz[:, valid] + radius[valid]).max(axis=1))
            progress(round(15 * (start + count) / header.count), "Measuring Gaussian bounds…")
    if not np.isfinite(lo).all():
        raise ValueError("This PLY has no finite Gaussian bounds.")
    return {"bounds": [lo.tolist(), hi.tolist()], "antialias": antialias}


class SparkCache:
    def __init__(self, store):
        self.root = store / "spark" / CACHE_FORMAT
        self.lock = Lock()
        self.jobs = {}
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="stackroom-spark")
        self.process = None
        self.closed = False

    def file(self, source, version):
        # Derive the path from the registered source, never from a request path.
        current = file_revision(source.stat())
        if current != version:
            raise KeyError("The Gaussian asset changed. Refresh the library.")
        return self.root / current / "scene-lod.rad"

    @staticmethod
    def _cached(rad):
        info = read_object(rad.with_name("view.json"))
        try:
            if (info.get("bounds") and info.get("count")
                    and info.get("version") == file_revision(rad.stat())):
                return info
        except FileNotFoundError:
            pass
        return None

    def prepare(self, source, version):
        rad = self.file(source, version)
        with self.lock:
            if self.closed:
                raise ValueError("Stackroom is closing.")
            if version in self.jobs:
                return self.jobs[version]
            events = Events()
            # A warm view should never wait for an unrelated conversion.
            if info := self._cached(rad):
                events.publish("ready", lambda: info)
            else:
                events.publish("progress", lambda: {"percent": None, "message": "Waiting for Spark…"})
                self.jobs[version] = events
                self.executor.submit(self._prepare, source, version, events)
            return events

    def _prepare(self, source, version, events):
        def progress(percent, message):
            events.publish("progress", lambda: {"percent": percent, "message": message})

        try:
            self.root.mkdir(exist_ok=True, parents=True)
            folder = self.root / version
            # Do not let a new server overwrite a conversion still running in another workspace.
            with FileLock(self.root / f"{version}.lock", timeout=0):
                info = self._cached(self.file(source, version))
                if not info:
                    if folder.exists():
                        for name in ("view.json", "scene-lod.rad"):
                            (folder / name).unlink(missing_ok=True)
                        folder.rmdir()
                    with TemporaryDirectory(dir=self.root) as tmp:
                        output = Path(tmp) / "output"
                        output.mkdir()
                        info = self._build(source, Path(tmp), output, progress)
                        if file_revision(source.stat()) != version:
                            raise ValueError("The Gaussian asset changed. Refresh the library.")
                        (output / "view.json").write_text(json.dumps(info), encoding="utf8")
                        output.rename(folder)
            events.publish("ready", lambda: info)
        except Exception as exc:
            LOG.exception("Spark preparation failed for %s", source)
            message = str(exc) if isinstance(exc, ValueError) else "Spark preparation failed. See the server log."
            if isinstance(exc, Timeout):
                message = "Another Stackroom server is preparing Spark. Try again when it finishes."
            events.publish("error", lambda: {"message": message})
        finally:
            with self.lock:
                self.jobs.pop(version, None)

    def _run(self, command, cwd, on_line):
        with self.lock:
            if self.closed:
                raise ValueError("Stackroom is closing.")
            self.process = process = subprocess.Popen(
                command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace"
            )
        tail = deque(maxlen=12)
        try:
            with process:
                for line in process.stdout:
                    tail.append(line.rstrip())
                    on_line(line.strip())
            if process.returncode:
                LOG.error("Spark %s failed:\n%s", command[0].name, "\n".join(tail))
                raise ValueError(f"Spark {command[0].name} failed. Check the server log.")
        finally:
            with self.lock:
                self.process = None

    def _converter(self, progress):
        if configured := os.environ.get("STACKROOM_SPARK_BUILD_LOD"):
            return Path(configured).expanduser().resolve()
        home = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
        prefix = home / "bokehforge/stackroom" / f"spark-{SPARK_REV}"
        binary = prefix / "bin" / ("build-lod.exe" if os.name == "nt" else "build-lod")
        if not binary.is_file():
            progress(None, "Installing Spark’s converter with Cargo…")
            prefix.mkdir(parents=True, exist_ok=True)

            def installing(line):
                if line.startswith("Compiling "):
                    progress(None, f"Installing Spark · compiling {line.split()[1]}…")

            try:
                self._run([Path("cargo"), "install", "--locked", "--git", "https://github.com/sparkjsdev/spark",
                           "--rev", SPARK_REV, "--no-default-features", "--root", prefix, "build-lod"], prefix, installing)
            except FileNotFoundError as exc:
                raise ValueError("Install Rust and Cargo on the server or set STACKROOM_SPARK_BUILD_LOD.") from exc
        return binary

    def _build(self, source, tmp, output, progress):
        converter = self._converter(progress)
        header = ply_header(source)
        local = tmp / "scene.ply"
        progress(0, "Reading Gaussian splats…")
        if header.encoding == "binary_little_endian" and header.sh_degree != 4:
            try:
                local.symlink_to(source.resolve())
            except OSError:
                copyfile(source, local)
        else:
            with source.open("rb") as stream, local.open("wb") as target:
                write_render_ply(stream, target, header, spark=True)
            header = ply_header(local)
        info = geometry(local, header, progress)

        def stage(line):
            if line.startswith("Read:"):
                progress(22, "Building Spark levels of detail…")
            elif match := re.search(r"frontier: (\d+) / (\d+)", line):
                done, total = map(int, match.groups())
                progress(22 + round(35 * done / max(1, total)), "Building Spark levels of detail…")
            elif line.startswith("output batch chunk"):
                progress(60, "Organizing spatial chunks…")
            elif line.startswith("Encoding RAD"):
                progress(65, "Compressing Spark chunks…")

        self._run([converter, "--quick", "scene.ply"], tmp, stage)
        rad = tmp / "scene-lod.rad"
        # build-lod can return success without writing a file on a PLY decode error.
        if not rad.is_file():
            raise ValueError("Spark could not convert this PLY. Check the source or choose Server.")
        with rad.open("rb") as stream:
            if stream.read(4) != b"RAD0":
                raise ValueError("Invalid Spark file.")
            size = int.from_bytes(stream.read(4), "little")
            if not 0 < size <= 1024 * 1024 - 8:
                raise ValueError("The Spark index exceeds the viewer limit.")
            index = json.loads(stream.read(size))
            # The payload starts on an eight-byte boundary after the prefix and JSON.
            payload = (8 + size + 7) // 8 * 8
            if (not index.get("lodTree") or not index.get("chunks") or not index.get("count")
                    or payload + index["allChunkBytes"] != rad.stat().st_size):
                raise ValueError("Incomplete Spark file.")
        rad = rad.rename(output / rad.name)
        return {**info, "version": file_revision(rad.stat()), "count": index["count"]}

    def close(self):
        with self.lock:
            self.closed = True
            for events in self.jobs.values():
                events.close()
            if self.process:
                self.process.terminate()
        self.executor.shutdown(cancel_futures=True)
