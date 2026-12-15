#!/usr/bin/env -S uv run --project bokehforge --frozen python
"""Build a Cycles packet from ASSET.blend --prompt TEXT or grade a batch with prepare/inspect/submit/advance/reply/fail."""

import argparse
from collections import deque
from hashlib import file_digest
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp

import cv2
from bokehforge.review.cycles import blender
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial.transform import Rotation

# Share v17's cameras, inspection, locking, scorer and private selector store.
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "splat-generation"))
import review_batch as batch
from review_batch import review as shared

RUBRIC = "synth-blender-asset-realism-v1"
SAMPLES = {"overview": 16, "motion": 32, "probe": 64}
PROBES = ("base", "relit", "chart1", "chart2")


def surface_points(frame, depth):
    """Unproject Blender's axial Z in the original scene coordinates."""
    y, x = np.nonzero(np.isfinite(depth) & (depth > 0))
    width, height = frame["size"]
    focal = height / (2 * np.tan(np.deg2rad(frame["fov"]) / 2))
    # The worker samples [2::4, 2::4]. Add half a pixel to aim at pixel centers.
    rays = np.column_stack(((4 * x + 2.5 - width / 2) / focal,
                            (height / 2 - 4 * y - 2.5) / focal, -np.ones(len(x))))
    rotation = Rotation.from_quat(frame["quaternion"])
    return (rays * depth[y, x, None]) @ rotation.as_matrix().T + frame["position"]


def receive(process):
    tail = deque(maxlen=12)
    for line in process.stdout:
        if line.startswith("REVIEW "):
            return json.loads(line[7:])
        tail.append(line)
    raise ValueError("Blender ended without a render response. " + "".join(tail).strip())


def probe_sheet(directory, images):
    sheet = Image.new("RGB", (2 * 480, 2 * 412), "#202124")
    labels = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=17)
    for i, (mode, image) in enumerate(images.items()):
        x, y = i % 2 * 480, i // 2 * 412
        sheet.paste(image.resize((480, 384), Image.Resampling.LANCZOS), (x, y))
        labels.text((x + 5, y + 386), mode, font=font, fill="white")
        image.save(directory / f"{mode}.png")
    sheet.save(directory / "probes.png")


def capture(process, folder, scratch):
    setup = receive(process)
    radius = setup["radius"]
    orbit = shared.orbit_frames(np.array(setup["center"]), radius, {"up": "z", "mesh": True})
    frames = shared.numbered_views(orbit)
    count = 0

    def draw(frame, probe=None):
        nonlocal count
        stage = "probe" if probe else "overview" if count < len(orbit) else "motion"
        number, remainder = divmod(count, shared.FRAMES_PER_VIEW)
        depth = stage == "overview" and remainder == 0
        mode = probe or ("depth" if depth else "beauty")
        job = dict(frame=frame, mode=mode, samples=SAMPLES[stage])
        process.stdin.write(json.dumps(job, allow_nan=False) + "\n")
        process.stdin.flush()
        if not receive(process).get("done"):
            raise ValueError("Missing Cycles frame")
        if depth:
            (scratch / "depth.npy").rename(scratch / f"{number + 1:03d}.npy")
        count += 1
        if count % 24 == 1:
            print(f"Cycles {stage} frame {count}", file=sys.stderr, flush=True)
        path = scratch / "image.png"
        with Image.open(path) as rgba:
            if rgba.size != tuple(frame["size"]) or rgba.mode != "RGBA":
                raise ValueError("Unexpected Cycles image format")
            image = Image.new("RGB", rgba.size, shared.inspection.BACKGROUND)
            image.paste(rgba, mask=rgba.getchannel("A"))
        path.unlink()  # A failed render must never reuse the previous frame.
        return image

    def points(name, frame):
        return surface_points(frame, np.load(scratch / f"{name}.npy"))

    regions = shared.write_packet(folder, orbit, draw, points, radius)
    probe_sheet(folder, {mode: draw(frames["035"], mode) for mode in PROBES})
    for key, region in regions.items():
        center = region["frames"][len(region["frames"]) // 2]
        draw(center, "raw").save(folder / "macro" / key / "raw.png")
        probe_sheet(folder / "macro" / key, {mode: draw(center, mode) for mode in PROBES})
    return dict(status="rendered", rubric=RUBRIC, studio=setup, samples=SAMPLES,
                source_extent_m=max(setup["bounds"]) * setup["unit_m"] if setup["unit_m"] else None,
                frames=frames, native_views=shared.NATIVE_VIEWS, video_fps=shared.VIDEO_FPS,
                video_frames=len(orbit), frames_per_view=shared.FRAMES_PER_VIEW,
                macros=regions, macro_angles=shared.macro_views.ANGLES.tolist(), probes=PROBES)


def digest(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def render(path, output):
    if path.suffix.lower() != ".blend":
        raise ValueError("Expected a self-contained .blend asset")
    candidate = digest(path)
    with TemporaryDirectory(dir=output) as tmp:
        scratch = Path(tmp)
        folder = scratch / "001"
        folder.mkdir()
        args = [blender(), "--background", "--factory-startup",
                "--disable-autoexec", "--python-exit-code", "1", "--python", str(HERE / "render.py"),
                "--", str(path), str(scratch)]
        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, errors="replace") as process:
            try:
                result = capture(process, folder, scratch)
                log, _ = process.communicate()
                if process.returncode:
                    raise ValueError(f"Blender failed. {log[-1200:]}")
            except BaseException:
                process.kill()
                raise
        if digest(path) != candidate:
            raise ValueError("Source changed during review")
        folder.rename(output / "001")
    return dict(result, candidate=candidate)


def prepare_packet(source, prompt):
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Supply the original nonempty prompt")
    path = source.expanduser().resolve()
    output = Path(mkdtemp(prefix="blender-review.", dir="/tmp"))
    try:
        result = render(path, output)
    except (OSError, ValueError, RuntimeError, cv2.error) as error:
        result = dict(status="unrendered", reason=str(error))
    record = dict(result, rubric=RUBRIC, input=str(path), prompt=prompt, code="001", lineup=None)
    batch.publish(output / "manifest.json", [record])
    index = shared.packet_index(output, record)
    index["rubric"] = RUBRIC
    packet = index["packets"][0]
    if "error" not in packet:
        packet["optical_checks"] = {
            f"probe:{k}": [f"macro/{k}/{mode}.png" for mode in PROBES] for k in result["macros"]
        }
        packet["optical_checks"]["probe:035"] = [f"{mode}.png" for mode in PROBES]
        packet["detail_checks"] = {f"detail:{k}": f"macro/{k}/raw.png" for k in result["macros"]}
        packet["standard"].extend([packet["packet"], str(output / "001/probes.png")])
        packet["standard"].extend(str(output / "001/macro" / k / "probes.png") for k in result["macros"])
    return index


def main():
    if sys.argv[1:2] and sys.argv[1] in ("prepare", "inspect", "submit", "advance", "reply", "fail"):
        return batch.main(sys.modules[__name__])
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("blend", type=Path)
    parser.add_argument("--prompt", required=True, action="append")
    args = parser.parse_args()
    if len(args.prompt) != 1:
        parser.error("Supply exactly one --prompt")
    index = prepare_packet(args.blend, args.prompt[0])
    print(json.dumps(index))
    if "error" in index["packets"][0]:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from error
