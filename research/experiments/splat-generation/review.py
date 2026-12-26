#!/usr/bin/env -S uv run --project bokehforge --frozen python
"""Build a Synth grading packet for one Gaussian PLY and its original generation prompt."""

import argparse
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from errno import EEXIST, ENOTEMPTY
from fcntl import LOCK_EX, flock
from fractions import Fraction
from hashlib import file_digest, sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from math import atan, cos, radians, sin, tan
import os
from pathlib import Path
from queue import Empty, Queue
from secrets import SystemRandom, token_urlsafe
from select import select
import shutil
from tempfile import TemporaryDirectory, mkdtemp
from threading import Thread
from time import time
from urllib.parse import parse_qs, urlsplit

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial.transform import Rotation

import inspection
import macro_views
from build_blind_pool import (
    LINEUP_SIDE, POOL_SIZE, POOL_VERSION, blind_root, ensure_pool, normalize_lineup_image,
)
from bokehforge.review import splat_render
from bokehforge.review.splat_library import (
    PLY_SCALARS, file_revision, load_asset, ply_header, read_object, write_render_ply,
)
from bokehforge.review.splat_runtime import ViewerRuntime, _chromium, _driver_env
from bokehforge.review.websocket import accept_websocket


ROOT = Path(__file__).resolve().parents[3]
STATIC = Path(splat_render.__file__).with_name("static")
RENDER_SIZE = (1280, 1024)
RUBRIC = "synth-asset-realism-v17"
# The spiral and normalization are unchanged since v14. Reuse its blind pixels.
BLIND_RENDER_VERSION = "synth-asset-realism-v14"
VIEW_COUNT = 64
VIDEO_FPS = 24
FRAMES_PER_VIEW = 6
VIDEO_FRAMES = (VIEW_COUNT - 1) * FRAMES_PER_VIEW + 1
TURNS = 7
# Approximately 118 degrees apart, above, near the equator and below.
NATIVE_VIEWS = ("005", "035", "055")
MACRO_FRAMES = len(macro_views.REGIONS) * len(macro_views.ANGLES)

LINEUP_IDS = "ABCDEFGHIJ"
TRIAL_SECONDS = 600
REALISM = ("construction", "geometry", "macro_detail", "optical_behavior", "consistency")
ANCHORS = (0, 10, 20, 35, 50, 65, 75, 85, 90, 95, 98, 100)


@contextmanager
def exclusive(path):
    """Block in the kernel until the other packet builder or grader releases the lock."""
    with path.open("a") as handle:
        flock(handle, LOCK_EX)
        yield


def descriptor_for(path):
    for parent in path.parents:
        entries = read_object(parent / "library.json").get("assets")
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if isinstance(entry, dict) and isinstance(entry.get("ply"), str):
                if (parent / entry["ply"]).resolve() == path:
                    return entry
    return {}


def fit_orbit(path, header):
    if any(kind not in PLY_SCALARS for _, kind in header.fields):
        raise ValueError("The renderer needs scalar Gaussian properties.")
    dtype = np.dtype([(name, "<" + PLY_SCALARS[kind]) for name, kind in header.fields])
    rows = np.memmap(path, dtype=dtype, offset=header.offset, shape=(header.count,), mode="r")
    # This sampling affects camera fitting only. The renderer receives every Gaussian.
    rows = rows[::max(1, header.count // 250_000)]
    xyz = np.column_stack([rows[key] for key in "xyz"])
    finite = np.isfinite(xyz).all(axis=1)
    points = xyz[finite & (rows["opacity"] >= -3.89)]
    if not len(points):
        points = xyz[finite]
    if not len(points):
        raise ValueError("The PLY has no finite Gaussian positions.")
    low, high = np.quantile(points, [0.005, 0.995], axis=0)
    center = (low + high) / 2
    radius = max(float(np.quantile(np.linalg.norm(points - center, axis=1), 0.995)), .00001)
    # Ignore distant floaters for targeting. The camera remains well outside this ball.
    return center, radius, points[np.linalg.norm(points - center, axis=1) <= 1.2 * radius]


def orbit_frames(center, radius, asset):
    """Sample a pole-to-pole spiral at equal arc lengths, with no spin about the sightline."""
    z_up = asset["up"] == "z"
    up = np.array([0, 0, 1] if z_up else [0, 1, 0])
    front = np.array([0, 1, 0] if z_up else [0, 0, 1])
    side = np.cross(up, front)
    distance = radius / sin(atan(.83 * tan(radians(15))))
    frames = []
    # Integrate ds² = dθ² + sin²(θ) dφ² with φ = 2 * TURNS * θ.
    polar = np.linspace(0, np.pi, 4097)
    lengths = np.hypot(np.diff(polar), 2 * TURNS * np.diff(np.cos(polar)))
    arc = np.r_[0, lengths.cumsum()]
    for theta in np.interp(np.linspace(0, arc[-1], VIDEO_FRAMES), arc, polar):
        yaw = 2 * TURNS * theta
        back = sin(theta) * (cos(yaw) * front + sin(yaw) * side) + cos(theta) * up
        right = cos(yaw) * side - sin(yaw) * front
        # Parallel transport cancels the rapid camera roll near both poles.
        roll = -2 * TURNS * sin(theta)
        right = cos(roll) * right + sin(roll) * np.cross(back, right)
        rotation = Rotation.from_matrix(np.column_stack([right, np.cross(back, right), back])).as_quat()
        frames.append(dict(position=list(center + distance * back), quaternion=list(rotation), fov=30,
                           size=list(RENDER_SIZE), width=RENDER_SIZE[0], height=RENDER_SIZE[1],
                           clip=[.005 * distance, 15 * distance], mesh=asset["mesh"]))
    return frames


def numbered_views(orbit):
    return {f"{i:03d}": view for i, view in enumerate(orbit[::FRAMES_PER_VIEW], 1)}


def next_message(messages, expected):
    for message in messages:
        if isinstance(message, bytes):
            if expected == "pixels":
                return message
            raise ValueError("Renderer sent pixels before it was ready.")
        if message["op"] == "error":
            raise ValueError(message["message"])
        if message["op"] == expected:
            return message
    raise ValueError("The renderer disconnected.")


class RenderHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def json(self, status, data):
        self.send_error(status, data["error"])

    def send_file(self, path, mime, revision=None):
        with path.open("rb") as file:
            stat = os.fstat(file.fileno())
            if revision is not None and file_revision(stat) != revision:
                self.send_error(409, "The splat changed during review.")
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(stat.st_size))
            self.end_headers()
            shutil.copyfileobj(file, self.wfile, length=1024 * 1024)

    def do_GET(self):
        url = urlsplit(self.path)
        static = {"/splat-render.html": "text/html", "/splat-render.js": "text/javascript"}
        if url.path in static:
            self.send_file(STATIC / url.path[1:], static[url.path])
            return
        job = self.server.job
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        if query.get("session") != job["token"]:
            self.send_error(404)
        elif url.path == "/api/splats/worker":
            origin = f"http://127.0.0.1:{self.server.server_port}"
            if self.headers.get("Origin") == origin:
                self.render(job)
            else:
                self.send_error(403)
        elif url.path == "/api/splats/file":
            part = query.get("part")
            revision = job["asset"].get(f"{part}_version")
            if query.get("id") == job["asset"]["id"] and part in job["files"] and query.get("v") == revision:
                self.send_file(job["files"][part], "application/octet-stream", revision)
            else:
                self.send_error(404)
        else:
            self.send_error(404)

    def render(self, job):
        ws = accept_websocket(self)
        if ws is None:
            return
        wire = splat_render.ViewSocket(self, ws)
        self.connection.settimeout(45)
        try:
            messages = wire.messages(binary=True)
            wire.send("open", asset=job["asset"])
            ready = next_message(messages, "ready")

            revision = 0

            def draw(view):
                nonlocal revision
                # Let the Gaussian depth sort settle after changing cameras.
                for _ in range(2):
                    # FullSplatRenderer caches by revision, including on the settle pass.
                    revision += 1
                    wire.send("draw", frame=dict(view, revision=revision))
                    pixels = next_message(messages, "pixels")
                if len(pixels) != RENDER_SIZE[0] * RENDER_SIZE[1] * 4:
                    raise ValueError("The renderer returned an incomplete frame.")
                return Image.frombytes("RGBA", RENDER_SIZE, pixels).convert("RGB")

            job["regions"] = write_packet(job["folder"], job["orbit"], draw, job["points"], job["radius"])
            job["result"].put(ready["adapter"])
        except Exception as error:
            job["result"].put(error)
        finally:
            wire.close()


def report_browser_exit(browser, result):
    status = browser.wait()
    result.put(ValueError(f"Stackroom's browser renderer exited with status {status}."))


def capture(job, runtime, profile):
    with ThreadingHTTPServer(("127.0.0.1", 0), RenderHandler) as server:
        server.job = job
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        browser = None
        exit_watcher = None
        try:
            url = f"http://127.0.0.1:{server.server_port}/splat-render.html#{job['token']}"
            browser = splat_render.start_browser(runtime, profile, url)
            exit_watcher = Thread(target=report_browser_exit, args=(browser, job["result"]), daemon=True)
            exit_watcher.start()
            try:
                result = job["result"].get(timeout=45 + 8 * (len(job["orbit"]) + MACRO_FRAMES))
            except Empty as error:
                raise ValueError("Stackroom's browser renderer did not finish.") from error
            if isinstance(result, Exception):
                raise ValueError(f"Stackroom's renderer failed: {result}") from result
            return result
        finally:
            splat_render.stop_process(browser, group=True)
            if exit_watcher is not None:
                exit_watcher.join()
            server.shutdown()
            thread.join()


def write_video(path, frames, draw, save):
    """Stream each sequence while saving lossless samples before compression."""
    video = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), VIDEO_FPS, RENDER_SIZE)
    try:
        if not video.isOpened():
            raise ValueError("Could not open the MP4 encoder.")
        for i, view in enumerate(frames):
            image = draw(view)
            video.write(cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR))
            save(i, image)
    finally:
        video.release()
    check = cv2.VideoCapture(str(path))
    try:
        if check.get(cv2.CAP_PROP_FRAME_COUNT) != len(frames):
            raise ValueError(f"The encoder returned an incomplete {path.name}.")
    finally:
        check.release()


def write_packet(folder, orbit, draw, points, radius):
    views = folder / "views"
    views.mkdir()

    def save_view(i, image):
        if i % FRAMES_PER_VIEW == 0:
            image.save(views / f"{i // FRAMES_PER_VIEW + 1:03d}.png", compress_level=1)

    write_video(folder / "overview.mp4", orbit, draw, save_view)
    frames = numbered_views(orbit)
    inspection.sphere(folder, frames)
    regions = macro_views.select_regions(folder, frames, points, radius)
    for key, region in regions.items():
        directory = folder / "macro" / key
        directory.mkdir(parents=True)
        arc = list(macro_views.arc_frames(frames[region["view"]], region))
        region["frames"] = arc
        strip = Image.new("RGB", (5 * RENDER_SIZE[0], RENDER_SIZE[1]))

        tiles = []

        def save_macro(i, image):
            tiles.append(inspection.tile(image))
            if macro_views.ANGLES[i] == 0:
                crop, region["detail_box"] = inspection.detail(image)
                crop.save(directory / "detail.png")
            if i in macro_views.STILLS:
                image.save(directory / f"{int(macro_views.ANGLES[i]):+03d}.png", compress_level=1)
                strip.paste(image, (macro_views.STILLS.index(i) * RENDER_SIZE[0], 0))

        write_video(directory / "motion.mp4", arc, draw, save_macro)
        region["diagnostics"] = inspection.motion_sheet(directory, key, tiles)
        strip.save(directory / "strip.png", compress_level=1)
    write_sheet(folder, frames, regions)
    return regions


def write_sheet(folder, frames, regions):
    """Locate the four macro inspections above the time-ordered thumbnail grid."""
    width, height = RENDER_SIZE
    columns = 8
    rows = VIEW_COUNT // columns
    gap, caption = 12, 36
    thumb_width = (2 * width - (columns - 2) * gap) // columns
    thumb_height = round(thumb_width * height / width)
    locator = (2 * thumb_width + gap, 2 * thumb_height)
    grid_top = locator[1] + caption + 2 * gap
    sheet = Image.new("RGB", (2 * width + 3 * gap, grid_top + rows * (thumb_height + caption + gap)), "#202124")
    labels = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=22)
    for i, (key, region) in enumerate(regions.items()):
        name, zoom = region["view"], region["magnification"]
        x = gap + i * (locator[0] + gap)
        with Image.open(folder / "views" / f"{name}.png") as image:
            sheet.paste(image.resize(locator, Image.Resampling.LANCZOS), (x, gap))
        u, v = np.array(region["pixel"]) * locator / RENDER_SIZE + [x, gap]
        w, h = np.array(locator) / (2 * zoom)
        labels.rectangle((u-w, v-h, u+w, v+h), outline="#ffce51", width=3)
        labels.text((x, gap + locator[1] + 6), f"{key}   /   {region['reason']}   /   {name}   /   {zoom}×",
                    font=font, fill="white")
    for i, name in enumerate(frames):
        x = gap + (i % columns) * (thumb_width + gap)
        y = grid_top + (i // columns) * (thumb_height + caption + gap)
        with Image.open(folder / "views" / f"{name}.png") as image:
            sheet.paste(image.resize((thumb_width, thumb_height), Image.Resampling.LANCZOS), (x, y))
        labels.text((x, y + thumb_height + 6), name, font=font, fill="white", anchor="lt")
        seconds = i * FRAMES_PER_VIEW / VIDEO_FPS
        labels.text((x + thumb_width, y + thumb_height + 6), f"{seconds:.2f} s",
                    font=font, fill="#c0c4ca", anchor="rt")
    sheet.save(folder / "packet.png", compress_level=1)


def renderer_revision(runtime):
    checksum = sha256()
    for path in (Path(__file__), Path(macro_views.__file__), Path(inspection.__file__),
                 ROOT / "bokehforge" / "uv.lock",
                 STATIC / "splat-render.html", STATIC / "splat-render.js"):
        checksum.update(path.read_bytes())
    chrome = Path(shutil.which(runtime.chrome, path=runtime.env.get("PATH")) or runtime.chrome)
    checksum.update(str(chrome).encode())
    if chrome.is_file():
        checksum.update(file_revision(chrome.stat()).encode())
    checksum.update(runtime.env.get("STACKROOM_CHROMIUM_FLAGS", "").encode())
    checksum.update(runtime.env.get("LD_LIBRARY_PATH", "").encode())
    return checksum.hexdigest()


def verify_sources(asset):
    if file_revision(asset.path.stat()) != asset.data["ply_version"]:
        raise ValueError("The input PLY changed during review.")
    if asset.mesh and file_revision(asset.mesh.stat()) != asset.data["mesh_version"]:
        raise ValueError("The backing mesh changed during review.")


def cache_packet(cache, folder, record):
    cache.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=cache.parent, prefix=".packet-") as temporary:
        staged = Path(temporary) / "evidence"
        shutil.copytree(folder, staged)
        (staged / "record.json").write_text(json.dumps(record, allow_nan=False) + "\n")
        try:
            staged.rename(cache)
        except OSError as error:
            if error.errno not in (EEXIST, ENOTEMPTY):
                raise


def render_asset(source, folder, runtime, packet_revision, cache_root):
    descriptor = descriptor_for(source)
    asset = load_asset(source, descriptor)
    data = asset.data.copy()
    capture_path = descriptor.get("capture") or source.parent / "capture" / "capture.json"
    calibration = read_object(Path(capture_path))
    scale = calibration.get("positions_to_metres")
    calibrated = type(scale) in (float, int) and 0 < scale < 1e20
    key = json.dumps([packet_revision, str(source), data], sort_keys=True)
    cache = cache_root / sha256(key.encode()).hexdigest()
    # The second builder checks the cache only after the first has published it.
    with exclusive(cache.with_suffix(".lock")):
        record = render_or_reuse(asset, data, source, folder, runtime, cache)
    return dict(record, calibrated_scale=calibrated,
                source_extent_m=calibration.get("source_extent_m") if calibrated else None)


def complete_macros(cache, record):
    regions = record.get("macros", {})
    names = ["motion.mp4", "strip.png", *(f"{int(macro_views.ANGLES[i]):+03d}.png" for i in macro_views.STILLS)]
    return (regions.keys() == macro_views.REGIONS.keys()
            and all(len(region.get("frames", ())) == len(macro_views.ANGLES)
                    and all((cache / "macro" / key / name).is_file() for name in names)
                    for key, region in regions.items()))


def render_or_reuse(asset, data, source, folder, runtime, cache):
    record = read_object(cache / "record.json")
    if (record.get("status") == "rendered" and (cache / "packet.png").is_file()
            and complete_macros(cache, record)
            and all((cache / name).is_file() for name in inspection.standard_files())
            and (cache / "overview.mp4").is_file() and len(record.get("frames", ())) == VIEW_COUNT
            and all((cache / "views" / f"{name}.png").is_file() for name in record["frames"])):
        shutil.copytree(cache, folder, dirs_exist_ok=True, ignore=shutil.ignore_patterns("record.json"))
        verify_sources(asset)
        return {**record, "evidence": "reused"}
    # Chromium helpers can finish writing the disposable profile after the last frame arrives.
    with TemporaryDirectory(prefix="splat-review-", ignore_cleanup_errors=True) as tmp:
        path = source
        header = ply_header(path)
        if not header.vertex_first:
            raise ValueError("The renderer needs the Gaussian vertices first in the PLY.")
        if header.encoding != "binary_little_endian":
            path = Path(tmp) / "normalized.ply"
            with source.open("rb") as original, path.open("wb") as converted:
                write_render_ply(original, converted, header)
            header = ply_header(path)
        files = {"ply": path}
        data["ply_version"] = file_revision(path.stat())
        if asset.mesh:
            files["mesh"] = asset.mesh
        center, radius, points = fit_orbit(path, header)
        orbit = orbit_frames(center, radius, data)
        job = dict(token=token_urlsafe(24), asset=data, files=files, orbit=orbit, folder=folder, result=Queue(),
                   points=points, radius=radius)
        adapter = capture(job, runtime, str(Path(tmp) / "browser"))
    # Renaming or copying the same PLY must not buy another selector trial.
    with source.open("rb") as stream:
        digest = file_digest(stream, "sha256")
    if asset.mesh:
        with asset.mesh.open("rb") as stream:
            digest.update(file_digest(stream, "sha256").digest())
    verify_sources(asset)
    record = {"rubric": RUBRIC, "status": "rendered", "evidence": "fresh", "view_scope": "spiral",
              "gaussians": data["gaussians"],
              "up": data["up"], "mesh": data["mesh"], "adapter": adapter,
              "source_revision": asset.data["ply_version"], "frames": numbered_views(orbit),
              "video_fps": VIDEO_FPS, "video_frames": len(orbit), "frames_per_view": FRAMES_PER_VIEW,
              "turns": TURNS, "native_views": NATIVE_VIEWS,
              "macros": job["regions"], "macro_angles": macro_views.ANGLES.tolist(),
              "closeup_views": [r["view"] for r in job["regions"].values()],
              "candidate": digest.hexdigest()}
    try:
        cache_packet(cache, folder, record)
    except OSError as error:
        record["cache_issue"] = str(error)
    return record


def trial_dir(candidate):
    if len(candidate) != 64 or any(c not in "0123456789abcdef" for c in candidate):
        raise ValueError("Invalid candidate digest")
    return blind_root() / "trials" / POOL_VERSION / candidate


def read_assignment(key):
    assignment = json.loads(key.read_text())
    if not isinstance(assignment, dict) or sorted(assignment) != list(LINEUP_IDS):
        raise ValueError("Invalid blind key")
    photos = [i for i in assignment.values() if i is not None]
    if (len(photos) != len(LINEUP_IDS) - 1 or any(type(i) is not int or not 0 <= i < POOL_SIZE for i in photos)
            or len(set(photos)) != len(photos)):
        raise ValueError("Expected one candidate and nine distinct photos")
    return assignment


def prepare_lineup(candidate, packet, cache_root, *, render_view=None):
    """Draw once per asset, independently of the prompt, filename and other metadata."""
    pool = ensure_pool()
    private = trial_dir(candidate)
    private.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = private / "key.json"
    view_file = private / "view.json"
    with exclusive(private / "trial.lock"):
        attempted = (private / "attempt.json").exists() or (private / "ranking.json").exists()
        rng = SystemRandom()
        if not key.exists():
            if attempted:
                raise ValueError("Missing key for an existing blind trial. Do not redraw.")
            choices = rng.sample(range(POOL_SIZE), len(LINEUP_IDS) - 1) + [None]
            rng.shuffle(choices)
            pending = private / "pending.json"
            pending.write_text(json.dumps(dict(zip(LINEUP_IDS, choices, strict=True))) + "\n")
            pending.replace(key)
        assignment = read_assignment(key)
        # The cached candidate is never part of the unblinded technical packet.
        cache = cache_root / "blind" / POOL_VERSION
        cache.mkdir(parents=True, exist_ok=True)
        if attempted and not view_file.exists():
            # A pre-v14 trial used a different trajectory. Never reconstruct it with
            # new pixels or spend another trial if the old temporary cache expired.
            synthetic = cache / f"{candidate}.png"
            if not synthetic.is_file():
                return None
        else:
            if not view_file.exists():
                pending = private / "pending.json"
                pending.write_text(json.dumps(rng.randint(1, VIEW_COUNT)))
                pending.replace(view_file)
            view = json.loads(view_file.read_text())
            if type(view) is not int or not 1 <= view <= VIEW_COUNT:
                raise ValueError("Invalid saved blind view. Do not redraw.")
            synthetic = cache / f"{candidate}-{BLIND_RENDER_VERSION}-{view:03d}.png"
            if not synthetic.exists():
                with TemporaryDirectory(dir=cache) as temp:
                    path = Path(temp) / "candidate.png"
                    source = packet / "views" / f"{view:03d}.png"
                    if render_view:
                        source = render_view(packet, f"{view:03d}", Path(temp))
                    normalize_lineup_image(source).save(path)
                    path.replace(synthetic)
    # Only anonymous, independent image copies go in the selector directory.
    destination = Path(mkdtemp(prefix="images-", dir="/tmp"))
    try:
        for label in LINEUP_IDS:
            row = assignment[label]
            source = synthetic if row is None else pool / f"{row:03d}.png"
            path = destination / f"{label}.png"
            with Image.open(source) as image:
                if image.mode != "RGB" or image.size != (LINEUP_SIDE, LINEUP_SIDE):
                    raise ValueError("Unexpected lineup image format")
                # A fresh buffer drops metadata. Stored PNG blocks give all files the same size.
                pixels = Image.frombytes("RGB", image.size, image.tobytes())
                pixels.save(path, compress_level=0)
            path.chmod(0o400)
            os.utime(path, (0, 0))
        return destination
    except BaseException:
        shutil.rmtree(destination)
        raise


def validate_ranking(ranking):
    if not isinstance(ranking, list) or len(ranking) != len(LINEUP_IDS):
        raise ValueError("Expected exactly ten ranked pairs")
    for pair in ranking:
        if (not isinstance(pair, list) or len(pair) != 2 or not isinstance(pair[0], str)
                or type(pair[1]) is not int or not 0 <= pair[1] <= 100):
            raise ValueError("Expected [ID, integer percentage] pairs")
    if sorted(label for label, _ in ranking) != list(LINEUP_IDS):
        raise ValueError("Expected each ID exactly once")
    points = [p for _, p in ranking]
    if points != sorted(points, reverse=True) or sum(points) != 100:
        raise ValueError("Percentages must descend and sum to 100")
    return ranking


def trial_for_packet(packet):
    """Only the grader resolves a technical sheet to its private trial and anonymous directory."""
    sheet = Path(packet).resolve()
    records = json.loads((sheet.parent.parent / "manifest.json").read_text())
    for record in records:
        if record["code"] == sheet.parent.name and sheet.name == "packet.png" and "lineup" in record:
            if not record.get("prompt"):
                raise ValueError("An original prompt is required for grading")
            return trial_dir(record["candidate"]), Path(record["lineup"]) if record["lineup"] else None
    raise ValueError("No matching blind trial in manifest")


def check_lineup(lineup):
    expected = {lineup / f"{label}.png" for label in LINEUP_IDS}
    if (lineup.parent != Path("/tmp") or not lineup.name.startswith("images-")
            or lineup.is_symlink() or set(lineup.iterdir()) != expected
            or not all(p.is_file() and not p.is_symlink() for p in expected)):
        raise ValueError("Expected a standalone anonymous lineup")


def reserve_blind_trial(packet, *, can_spawn=True):
    """Only None authorizes dispatch. Concurrent graders wait for the owner's single reply."""
    private, lineup = trial_for_packet(packet)
    private.mkdir(mode=0o700, parents=True, exist_ok=True)
    result = private / "ranking.json"
    attempt = private / "attempt.json"
    with exclusive(private / "trial.lock"):
        if result.exists():
            return validate_ranking(json.loads(result.read_text()))
        if not attempt.exists():
            if not can_spawn or lineup is None:
                raise ValueError("No saved trial and selector unavailable")
            check_lineup(lineup)
            if not (private / "key.json").is_file():
                raise ValueError("Missing trial key")
            with attempt.open("x") as stream:
                json.dump(dict(state="reserved", owner=str(lineup), expires=time() + TRIAL_SECONDS), stream)
            return None
        current = json.loads(attempt.read_text())
        remaining = current.get("expires", 0) - time()
        if current.get("state") != "reserved" or remaining <= 0:
            raise ValueError("Trial already attempted. Do not resubmit.")
        # Register under the same lock used for publication so no wakeup can be missed.
        pipe = private / ("wait-" + token_urlsafe(16))
        os.mkfifo(pipe, 0o600)
        fd = os.open(pipe, os.O_RDWR | os.O_NONBLOCK)
    try:
        select([fd], [], [], remaining)
    finally:
        pipe.unlink(missing_ok=True)
        os.close(fd)
    with exclusive(private / "trial.lock"):
        if result.exists():
            return validate_ranking(json.loads(result.read_text()))
    raise ValueError("Blind trial failed or timed out. Do not resubmit.")


def notify_graders(private):
    for pipe in private.glob("wait-*"):
        try:
            if not pipe.is_fifo():
                continue
            fd = os.open(pipe, os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            try:
                os.write(fd, b"1")
            finally:
                os.close(fd)
        except OSError:
            # A waiting grader may have exited or timed out.
            continue


def save_blind_ranking(packet, reply):
    """Close the reservation even for a failed dispatch (None) or malformed reply."""
    private, lineup = trial_for_packet(packet)
    with exclusive(private / "trial.lock"):
        attempt = private / "attempt.json"
        current = json.loads(attempt.read_text())
        if current.get("state") != "reserved" or current.get("owner") != str(lineup):
            raise ValueError("This packet does not own an open trial")
        try:
            attempt.write_text(json.dumps({"state": "closed"}) + "\n")
            if reply is None or time() >= current["expires"]:
                raise ValueError("Blind trial failed or timed out. Do not resubmit.")
            ranking = validate_ranking(json.loads(reply))
            with (private / "ranking.json").open("x") as stream:
                json.dump(ranking, stream)
            return ranking
        finally:
            notify_graders(private)


def technical_score(points):
    """Keep prompt fidelity separate from the weakest physical criterion."""
    if points.keys() != {"faithfulness", *REALISM}:
        raise ValueError("Expected faithfulness and all five realism criteria")
    if any(type(v) is not int or v not in ANCHORS for v in points.values()):
        raise ValueError(f"Choose a valid {RUBRIC} anchor for every criterion")
    scores = [points[k] for k in REALISM]
    other = sum(points[k] for k in ("construction", "geometry", "consistency"))
    return (Fraction(points["faithfulness"], 4) + Fraction(min(scores), 2)
            + Fraction(points["macro_detail"] + points["optical_behavior"], 10)
            + Fraction(other, 60))


def grade_ceiling(points, full_inspection):
    """Apply the most restrictive eligibility rule, separately from the blind deduction."""
    weakest = min(points[k] for k in REALISM)
    ceiling = 100 if full_inspection else 94
    if points["faithfulness"] == 0:
        ceiling = min(ceiling, 50)
    if min(points.values()) < 100:
        ceiling = min(ceiling, 99)
    for anchor, limit in ((10, 20), (20, 35), (35, 50), (50, 74), (65, 75), (85, 89), (90, 94)):
        if weakest <= anchor:
            return min(ceiling, limit)
    return ceiling


def blind_deduction(technical, probability, rank):
    quality = min(1, max(0, Fraction(technical - 50, 50)))
    return quality * Fraction(20 * max(0, probability - 10), 90) / rank


def rounded_grade(technical, deduction, ceiling):
    return int(min(ceiling, max(0, technical - deduction)) + Fraction(1, 2))


@dataclass(frozen=True)
class Scoring:
    """Keep the same rules throughout evidence escalation, locking and blind scoring."""

    rubric: str
    criteria: tuple[str, ...]
    technical_score: Callable[[dict], Fraction]
    grade_ceiling: Callable[[dict, bool], int]
    blind_deduction: Callable[[Fraction, int, Fraction], Fraction]
    min_notes: int = 0
    max_notes: int = 5


SCORING = Scoring(RUBRIC, ("faithfulness", *REALISM), technical_score, grade_ceiling, blind_deduction)


def grade_bounds(points, *, full_inspection=False, scoring=SCORING):
    """Exact attainable final integers for maximum and zero blind penalty."""
    technical = scoring.technical_score(points)
    ceiling = scoring.grade_ceiling(points, full_inspection)
    return (rounded_grade(technical, scoring.blind_deduction(technical, 100, 1), ceiling),
            rounded_grade(technical, 0, ceiling))


def validate_assessment(points, defects, full_inspection, *, scoring=SCORING):
    scoring.technical_score(points)
    if type(full_inspection) is not bool:
        raise ValueError("Specify whether the full inspection was completed")
    if (not isinstance(defects, (tuple, list)) or not scoring.min_notes <= len(defects) <= scoring.max_notes
            or not all(isinstance(d, str) and d.strip() for d in defects)):
        raise ValueError(f"Expected {scoring.min_notes} to {scoring.max_notes} short observations")


def final_grade(packet, points, defects=(), *, full_inspection=False, exhaustive=False, scoring=SCORING):
    """An invariant grade needs neither a lineup nor access to a private trial."""
    validate_assessment(points, defects, full_inspection, scoring=scoring)
    technical = scoring.technical_score(points)
    ceiling = scoring.grade_ceiling(points, full_inspection)
    low, high = grade_bounds(points, full_inspection=full_inspection, scoring=scoring)
    record = dict(points=dict(points), defects=list(defects), full_inspection=full_inspection,
                  technical=float(technical), ceiling=ceiling, bounds=[low, high])
    if low == high and not exhaustive:
        return dict(record, blind="invariant", ranking=None, probability=None, rank=None,
                    deduction=None, final=low)
    private, _ = trial_for_packet(packet)
    with exclusive(private / "trial.lock"):
        ranking = validate_ranking(json.loads((private / "ranking.json").read_text()))
        key = read_assignment(private / "key.json")
    label = next(k for k, v in key.items() if v is None)
    p = dict(ranking)[label]
    positions = [i for i, (_, value) in enumerate(ranking, 1) if value == p]
    rank = Fraction(sum(positions), len(positions))
    deduction = scoring.blind_deduction(technical, p, rank)
    return dict(record, blind="validated", ranking=ranking, probability=p, rank=float(rank),
                deduction=float(deduction), final=rounded_grade(technical, deduction, ceiling))


def packet_index(output, entry):
    packet = {"code": entry["code"], "prompt": entry["prompt"]}
    if entry["status"] != "rendered":
        packet["error"] = entry["reason"]
    else:
        folder = output / entry["code"]
        packet.update(packet=str(folder / "packet.png"), video=str(folder / "overview.mp4"),
                      views=len(entry["frames"]), macro=str(folder / "macro"))
        packet["standard"] = [str(folder / name) for name in (
            "sphere.png", *(f"views/{name}.png" for name in entry["native_views"]),
            *inspection.standard_files()[1:])]
        packet["diagnostics"] = {k: r["diagnostics"] for k, r in entry["macros"].items()}
        for field in ("view_scope", "mesh", "video_fps", "frames_per_view", "closeup_views",
                      "native_views", "calibrated_scale", "source_extent_m", "lineup", "blind_error"):
            if field in entry:
                packet[field] = entry[field]
    # Keep the existing index and manifest shapes for consumers of saved packets.
    return {"rubric": RUBRIC, "directory": str(output), "packets": [packet]}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("ply", type=Path, metavar="PLY")
    parser.add_argument("--prompt", required=True, action="append", metavar="TEXT",
                        help="Original generation prompt before expansion.")
    # Older rendering flags still produce the same complete packet.
    parser.add_argument("--all-saved-views", "--grade-packets", "--grade-video",
                        action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if len(args.prompt) != 1 or not args.prompt[0].strip():
        parser.error("Supply exactly one nonempty --prompt")
    return args.ply, args.prompt[0]


def packet_cache():
    cache_root = Path("/tmp") / f"splat-packet-cache-{os.getuid()}"
    cache_root.mkdir(mode=0o700, exist_ok=True)
    stat = cache_root.lstat()
    if cache_root.is_symlink() or stat.st_uid != os.getuid() or stat.st_mode & 0o077:
        raise ValueError("Expected a private splat packet cache.")
    return cache_root


def prepare_packet(source, prompt):
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("An original prompt is required")
    path = source.expanduser().resolve()
    output = Path(mkdtemp(prefix="splat-review.", dir="/tmp"))
    cache_root = packet_cache()
    env = os.environ.copy()
    cache = Path(env.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "bokehforge/stackroom"
    _driver_env(cache, env)
    folder = output / "001"
    try:
        runtime = ViewerRuntime(_chromium(print), "", env)
        packet_revision = renderer_revision(runtime)
        # Publish only complete packets, including on renderer or encoder failure.
        with TemporaryDirectory(dir=output) as staging:
            result = render_asset(path, Path(staging), runtime, packet_revision, cache_root)
            Path(staging).rename(folder)
    except (OSError, ValueError) as error:
        result = {"status": "unrendered", "reason": str(error)}
    # Defer pool setup, random assignment and segmentation until the batch is locked.
    result["lineup"] = None
    # The supplied prompt belongs to this invocation, even on a cache hit.
    record = {**result, "input": str(path), "code": folder.name, "prompt": prompt}
    (output / "manifest.json").write_text(json.dumps([record], indent=2, allow_nan=False) + "\n")
    return packet_index(output, record)


def main():
    print(json.dumps(prepare_packet(*parse_args())))


if __name__ == "__main__":
    main()
