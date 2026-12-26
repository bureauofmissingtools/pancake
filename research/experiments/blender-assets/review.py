#!/usr/bin/env -S uv run --project bokehforge --frozen python
"""Run without arguments to draw, generate and render ten Stackroom Blender assets.

Use ASSET.blend --prompt TEXT for one existing asset, or inspect/submit/advance/reply/fail to grade.
All review renders use the studio camera with depth of field (DoF) off.
"""

import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
from fractions import Fraction
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp
from time import monotonic

import cv2
from filelock import FileLock, Timeout
from bokehforge.data._config import data_root
from bokehforge.review.cycles import blender
from bokehforge.review.splats import GENERATOR, Splats
from bokehforge.review.splat_models.endpoint import DEFAULT_BASE_URL, api_endpoint, client_environment
from bokehforge.review.splat_models.pipeline import BlenderPipeline, Control, run_child
from bokehforge.review.splat_models.runtime import ModelRuntime
from bokehforge.review.splat_models.prompt import prompt_request
import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation

# Share v17's cameras, inspection, locking and private selector store.
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from draw import draw as draw_prompts
import sheets

sys.path.insert(0, str(HERE.parent / "splat-generation"))
import review_batch as batch
from review_batch import review as shared

RUBRIC = "synth-blender-asset-realism-v4"
SAMPLES = {"overview": 16, "motion": 32, "probe": 64}
PROBES = ("base", "relit", "chart1", "chart2")
DEFAULT_RUN = HERE.parents[2] / "artifacts/blender-generalization"


CRITERIA = (*batch.CRITERIA, "photographic_plausibility", "material_identity")


def technical_score(points):
    """Judge the whole object and its materials separately from local defects."""
    if points.keys() != set(CRITERIA):
        raise ValueError(f"Expected all eight {RUBRIC} criteria")
    if any(type(value) is not int or value not in shared.ANCHORS for value in points.values()):
        raise ValueError(f"Choose a valid {RUBRIC} anchor for every criterion")
    weakest = min(points[key] for key in shared.REALISM)
    return Fraction(35 * points["photographic_plausibility"] + 25 * points["material_identity"]
                    + 20 * weakest + 10 * points["macro_detail"] + 10 * points["optical_behavior"], 100)


def grade_ceiling(points, full_inspection):
    # Matching the prompt can limit eligibility but cannot buy realism points.
    return min(shared.grade_ceiling(points, full_inspection), points["faithfulness"],
               points["photographic_plausibility"], points["material_identity"])


def blind_deduction(technical, probability, rank):
    """Chance or below is neutral. A unanimous first choice costs at most half."""
    return technical * Fraction(max(0, probability - 10), 180) / rank


SCORING = shared.Scoring(RUBRIC, CRITERIA, technical_score, grade_ceiling, blind_deduction,
                         min_notes=4, max_notes=7)


def surface_points(frame, depth, *, offset=2.5):
    """Unproject Blender's axial Z in the original scene coordinates."""
    y, x = np.nonzero(np.isfinite(depth) & (depth > 0))
    width, height = frame["size"]
    focal = height / (2 * np.tan(np.deg2rad(frame["fov"]) / 2))
    # Legacy native depth used [2::4, 2::4]. A quarter-size pixel centers at offset 2.
    rays = np.column_stack(((4 * x + offset - width / 2) / focal,
                            (height / 2 - 4 * y - offset) / focal, -np.ones(len(x))))
    rotation = Rotation.from_quat(frame["quaternion"])
    return (rays * depth[y, x, None]) @ rotation.as_matrix().T + frame["position"]


def receive(process):
    tail = deque(maxlen=12)
    for line in process.stdout:
        if line.startswith("REVIEW "):
            return json.loads(line[7:])
        tail.append(line)
    raise ValueError("Blender ended without a render response. " + "".join(tail).strip())


def draw(process, scratch, frame, mode, samples, width=None):
    if width:
        height = width * 4 // 5
        frame = dict(frame, size=[width, height], width=width, height=height)
    job = dict(frame=frame, mode=mode, samples=samples)
    print(json.dumps(job, allow_nan=False), file=process.stdin, flush=True)
    if not receive(process).get("done"):
        raise ValueError("Missing Cycles frame")
    path = scratch / "image.png"
    with Image.open(path) as rgba:
        if rgba.size != tuple(frame["size"]) or rgba.mode != "RGBA":
            raise ValueError("Unexpected Cycles image format")
        image = Image.new("RGB", rgba.size, shared.inspection.BACKGROUND)
        image.paste(rgba, mask=rgba.getchannel("A"))
    path.unlink()
    return image


def capture(process, folder, scratch):
    setup = receive(process)
    radius = setup["radius"]
    orbit = shared.orbit_frames(np.array(setup["center"]), radius, {"up": "z", "mesh": True})
    frames = shared.numbered_views(orbit)
    scouts, depths, thumbs = {}, {}, []
    print("Rendering 64 overview poses", file=sys.stderr, flush=True)
    for name, pose in frames.items():
        image = draw(process, scratch, pose, "scout", 4, 320)
        scouts[name] = image
        depths[name] = np.load(scratch / "depth.npy")
        sheets.save(image, folder / "views" / f"{name}.png")
        mask = Image.fromarray(shared.inspection.foreground(np.asarray(image)))
        thumb = image.crop(mask.getbbox()) if mask.getbbox() else image.copy()
        thumb.thumbnail((126, 100), Image.Resampling.LANCZOS)
        tile = Image.new("RGB", (128, 102), shared.inspection.BACKGROUND)
        tile.paste(thumb, ((128-thumb.width)//2, (102-thumb.height)//2))
        thumbs.append((name, tile))
    sheets.save(sheets.grid(thumbs, 8, (128, 102)), folder / "sphere.png")
    regions = shared.macro_views.select_regions(
        folder, frames, lambda name, frame: surface_points(frame, depths[name], offset=2), radius)
    # Keep scout pixels separate from all native evidence, including blind comparisons.
    (folder / "views").rename(folder / "scouts")
    anchors, locations, details, arcs, comparisons = [], [], [], [], []
    for name in shared.NATIVE_VIEWS:
        image = draw(process, scratch, frames[name], "beauty", SAMPLES["overview"])
        sheets.save(image, folder / "views" / f"{name}.png")
        anchors.append((name, image))
    poses = {"035": frames["035"]}
    for key, region in regions.items():
        print(f"Inspecting macro {key}", file=sys.stderr, flush=True)
        view = region["view"]
        locations.append((f"{key}   {view}", sheets.locator(scouts[view], region, frames[view]["size"])))
        arc = region["frames"] = list(shared.macro_views.arc_frames(frames[view], region))
        poses[key] = arc[24]
        images = [draw(process, scratch, pose, "beauty", 4, 480) for pose in arc]
        diag = shared.inspection.transitions([shared.inspection.tile(im) for im in images])
        region["diagnostics"] = diag
        # Show every sweep regardless of threshold drift in the smaller renders.
        arcs.extend((f"{key} {i}", images[i]) for i in range(0, 49, 3))
        pairs = sorted({i+j for i in diag["transitions"] for j in (0, 1)})
        region["pairs"] = sheets.pages(folder, f"pairs-{key}", [(f"{key} {i}", images[i]) for i in pairs])
        directory = folder / "macro" / key
        native = draw(process, scratch, arc[24], "beauty", SAMPLES["motion"])
        sheets.save(native, directory / "+00.png")
        crop, region["detail_box"] = shared.inspection.detail(native)
        details.append((key, crop))
    sheets.save(sheets.stack(sheets.grid(anchors, 3, (400, 320)),
                             sheets.grid(locations, 4, (300, 240))), folder / "packet.png")
    sheets.save(sheets.grid(details, 2, (512, 448)), folder / "details.png")
    sheets.save(sheets.grid(arcs, 9, (144, 115)), folder / "sweeps.png")
    for name, pose in poses.items():
        for mode in PROBES:
            comparisons.append((f"{name} {mode}", draw(process, scratch, pose, mode, 16, 480)))
    sheets.save(sheets.grid(comparisons, 4, (240, 192)), folder / "optics.png")
    return dict(status="rendered", rubric=RUBRIC, studio=setup, samples=SAMPLES,
                source_extent_m=max(setup["bounds"]) * setup["unit_m"] if setup["unit_m"] else None,
                frames=frames, native_views=shared.NATIVE_VIEWS, macros=regions,
                macro_angles=shared.macro_views.ANGLES.tolist(), probes=PROBES,
                previews={"overview": [320, 256, 4], "motion": [480, 384, 4], "probe": [480, 384, 16]})


def digest(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


@contextmanager
def renderer(path, scratch):
    args = [blender(), "--background", "--factory-startup", "--disable-autoexec",
            "--python-exit-code", "1", "--python", str(HERE / "render.py"), "--", str(path), str(scratch)]
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, errors="replace") as process:
        try:
            yield process
            log, _ = process.communicate()
            if process.returncode:
                raise ValueError(f"Blender failed. {log[-1200:]}")
        except BaseException:
            process.kill()
            raise


def render(path, output):
    if path.suffix.lower() != ".blend":
        raise ValueError("Expected a self-contained .blend asset")
    candidate = digest(path)
    with TemporaryDirectory(dir=output) as tmp:
        scratch = Path(tmp)
        folder = scratch / "001"
        folder.mkdir()
        with renderer(path, scratch) as process:
            result = capture(process, folder, scratch)
        if digest(path) != candidate:
            raise ValueError("Source changed during review")
        folder.rename(output / "001")
    return dict(result, candidate=candidate, renderer=digest(HERE / "render.py"))


def motion_indices(region):
    pairs = region["diagnostics"]["transitions"]
    return sorted({*range(0, 49, 3), *pairs, *(i + 1 for i in pairs)})


def configure(packet, result):
    folder = Path(packet["packet"]).parent
    packet.pop("video", None)
    packet["standard"] = [str(folder / name) for name in (
        "sphere.png", "packet.png", "details.png", "sweeps.png", "optics.png")]
    packet["transition_check"] = "transition"
    checks = packet["checks"] = {k: [v] for k, v in batch.VIEWS.items()}
    for key, region in result["macros"].items():
        directory = f"macro/{key}"
        checks[f"detail:{key}"] = [f"{directory}/+00.png", f"{directory}/raw.png"]
        checks[f"transition:{key}"] = region["pairs"]
        checks[f"motion:{key}"] = [f"{directory}/motion-{n}.png"
                                    for n in range((len(motion_indices(region)) + 8) // 9)]
    packet["optical_checks"] = {}
    for key in ("035", *result["macros"]):
        prefix = "" if key == "035" else f"macro/{key}/"
        checks[f"probe:{key}"] = packet["optical_checks"][f"probe:{key}"] = [
            f"{prefix}{mode}.png" for mode in PROBES]
    included = packet["included_in_full"] = [
        "001", "064", *shared.NATIVE_VIEWS, *(key for key in checks if ":" in key)]
    checks["full"] = [*(f"overview-{i}.png" for i in range(4)),
                      *(f"macro/{k}/strip.png" for k in result["macros"]),
                      *(path for key in included for path in checks[key])]


def materialize(folder, wanted, destination):
    """Render a single bundle into staging. Never publish a partial render."""
    record, = batch.read(folder.parent / "manifest.json")
    source = Path(record["input"])
    if (record["rubric"] != RUBRIC or digest(source) != record["candidate"]
            or digest(HERE / "render.py") != record["renderer"]):
        raise ValueError("Review source or renderer changed")
    frames, regions = record["frames"], record["macros"]
    with TemporaryDirectory(dir=destination) as temp:
        scratch = Path(temp)
        with renderer(source, scratch) as process:
            if receive(process) != record["studio"]:
                raise ValueError("Review studio or Blender runtime changed")

            def native(pose, mode="beauty", stage="probe"):
                return draw(process, scratch, pose, mode, SAMPLES[stage])

            for key, name in batch.VIEWS.items():
                if name in wanted:
                    sheets.save(native(frames[key], stage="overview"), scratch / name)
            if any(name.startswith("overview-") for name in wanted):
                keys = [*list(frames)[::2], "064"]
                sheets.pages(scratch, "overview", [(k, native(frames[k], stage="overview")) for k in keys])
            poses = {"035": frames["035"]}
            for key, region in regions.items():
                prefix = f"macro/{key}/"
                arc = region["frames"]
                poses[key] = arc[24]
                if prefix + "raw.png" in wanted:
                    sheets.save(native(arc[24], "raw"), scratch / prefix / "raw.png")
                if any(name.startswith(prefix + "motion-") for name in wanted) or prefix + "strip.png" in wanted:
                    indices = motion_indices(region)
                    tiles = [(f"{key} {i}", native(arc[i], stage="motion")) for i in indices]
                    sheets.pages(scratch / prefix, "motion", tiles)
                    if prefix + "strip.png" in wanted:
                        stills = [tiles[indices.index(i)] for i in shared.macro_views.STILLS]
                        sheets.save(sheets.grid(stills, 5, shared.RENDER_SIZE), scratch / prefix / "strip.png")
            for key, pose in poses.items():
                for mode in PROBES:
                    name = ("" if key == "035" else f"macro/{key}/") + mode + ".png"
                    if name in wanted:
                        sheets.save(native(pose, mode), scratch / name)
        if digest(source) != record["candidate"] or any(not (scratch / p).is_file() for p in wanted):
            raise ValueError("Review source changed or evidence incomplete")
        for name in wanted:
            path = destination / name
            path.parent.mkdir(parents=True, exist_ok=True)
            (scratch / name).replace(path)


def ensure(packet, ids):
    folder = Path(packet["packet"]).parent
    wanted = {name for key in ids for name in packet["checks"][key] if not (folder / name).is_file()}
    if wanted:
        materialize(folder, wanted, folder)


def render_view(folder, key, private):
    """A selector draw must never reveal its chosen view in the technical directory."""
    name = batch.VIEWS[key]
    if (folder / name).is_file():
        return folder / name
    materialize(folder, {name}, private)
    return private / name


def prepare_packet(source, prompt, *, output=None):
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Supply the original nonempty prompt")
    path = source.expanduser().resolve()
    if output is None:
        output = Path(mkdtemp(prefix="blender-review.", dir="/tmp"))
    output.mkdir(parents=True, exist_ok=True)
    try:
        result = render(path, output)
    except (OSError, ValueError, RuntimeError, cv2.error) as error:
        result = dict(status="unrendered", reason=str(error))
    record = dict(result, rubric=RUBRIC, input=str(path), prompt=prompt, code="001", lineup=None)
    batch.publish(output / "manifest.json", [record])
    index = shared.packet_index(output, record)
    index["rubric"] = RUBRIC
    packet = index["packets"][0]
    packet["rubric"] = RUBRIC
    if "error" not in packet:
        configure(packet, result)
    return index


def generator_revision():
    """Include working-tree edits, even before the optimizer makes a commit."""
    root = GENERATOR.parent
    revision = sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            revision.update(path.relative_to(root).as_posix().encode() + b"\0")
            revision.update(bytes.fromhex(digest(path)))
    return revision.hexdigest()


def generate(folder, prompt, seed, *, pipeline=None, control=None):
    """Use the production stages without publishing this asset to the UI."""
    subject = prompt_request({"prompt": prompt, "seed": seed})
    job = dict(subject, asset_type="blender", openai_base_url=api_endpoint(DEFAULT_BASE_URL))
    request = Splats._prepare_request(job, folder)
    source = folder / "source.blend"
    if not source.is_file() or not (folder / "generation.json").is_file():
        store = data_root() / ".bokehforge/splats"
        command = [sys.executable, str(GENERATOR), "--store", str(store), "--generate", str(request)]
        env = client_environment(os.environ, job["openai_base_url"])
        with (folder / "generation.log").open("a", buffering=1) as log:
            def emit(line):
                log.write(line)
                if line.startswith("STACKROOM_STAGE ") and "Inferring 3D structure (" not in line:
                    print(folder.name, line.removeprefix("STACKROOM_STAGE ").rstrip(), file=sys.stderr, flush=True)

            if pipeline:
                pipeline.generate(command, request, control, emit, env)
            else:
                run_child(command, folder, env, Control(), emit)
    receipt = batch.read(folder / "generation.json")
    if (any(receipt.get(k) != job[k] for k in ("prompt", "seed", "extent_m"))
            or receipt.get("blend_sha256") != digest(source)):
        raise ValueError("The Blender receipt does not match the requested asset")
    (folder / "scaffold.npz").unlink(missing_ok=True)
    return source


def trial_case(folder, output, case, future):
    checkpoint = folder / "packet.json"
    if checkpoint.exists():
        packet = batch.read(checkpoint)
        if "error" not in packet and packet.get("rubric") != RUBRIC:
            raise ValueError("Mismatched review protocol. Start a new study with --run.")
        return packet
    prompt = case["prompt"]
    try:
        source = future.result()
        started = monotonic()
        print(f"{folder.name} Rendering Cycles review packet", file=sys.stderr, flush=True)
        if (output / "001").exists():
            (output / "001").rename(Path(mkdtemp(dir=output)) / "interrupted")
        packet, = prepare_packet(source, prompt, output=output)["packets"]
    except (OSError, ValueError, RuntimeError) as exc:
        packet = {"prompt": prompt, "error": str(exc)}
    if "error" in packet:
        print(packet["error"], file=sys.stderr, flush=True)
    if "error" not in packet:
        batch.publish(folder / "timing.json", {"packet_seconds": round(monotonic()-started, 3)})
    batch.publish(checkpoint, packet)
    return packet


def wait_packet(root, position):
    """A blocking kernel lock wakes readers on publication or producer exit."""
    gate = root / f"ready-{position}.lock"
    if gate.exists():
        with shared.exclusive(gate):
            pass


def next_inspection(root, position):
    """Only one position's evidence crosses the handoff boundary."""
    while True:
        wait_packet(root, position)
        with shared.exclusive(root / "batch.lock"):
            settings = batch.read(root / "batch.json")
            if settings["rubric"] != RUBRIC:
                raise ValueError("Mismatched review protocol")
            if position > len(settings["packets"]):
                if settings.get("preparing"):
                    raise ValueError("Preparation interrupted. Resume the producer.")
                return None
            packet = settings["packets"][position - 1]
            if "error" not in packet and not (root / f"locked-{position}.json").exists():
                result = batch.inspect(packet, settings["exhaustive"])
                ensure(packet, set(result["required"]))
                return dict(position=position, **result)
        position += 1


def prepare_cases(folder, directory, cases, revision):
    packets, handoff = [], []
    pipeline = BlenderPipeline(ModelRuntime(data_root() / ".bokehforge/splats"))
    controls = [Control() for _ in cases]
    review = directory / "review.json"
    with ExitStack() as resources:
        gates = []
        for i in range(1, len(cases) + 1):
            gate = resources.enter_context(ExitStack())
            gate.enter_context(shared.exclusive(directory / f"ready-{i}.lock"))
            gates.append(gate)
        resources.callback(pipeline.close)
        pool = resources.enter_context(ThreadPoolExecutor(pipeline.capacity))
        futures = {}

        def schedule(i):
            if i >= len(cases):
                return
            if generator_revision() != revision:
                raise ValueError("Generator changed mid-trial. Restore the original revision to resume.")
            job = folder / f"{i+1:03d}"
            job.mkdir(exist_ok=True)
            if not (job / "packet.json").exists():
                futures[i] = pool.submit(generate, job, cases[i]["prompt"], cases[i]["seed"],
                                         pipeline=pipeline, control=controls[i])

        try:
            for i in range(pipeline.capacity):
                schedule(i)
            for i, case in enumerate(cases):
                position = i + 1
                name = f"{position:03d}"
                packet = trial_case(folder / name, directory / f"asset-{name}", case, futures.pop(i, None))
                if generator_revision() != revision:
                    raise ValueError("Generator changed mid-trial. Restore the original revision to resume.")
                packets.append(packet)
                if "error" in packet:
                    batch.publish(directory / f"locked-{position}.json", {"error": packet["error"]})
                    packets[-1] = dict(prompt=case["prompt"], error="Incomplete")
                    handoff.append(dict(position=position, prompt=case["prompt"], error="Incomplete", grade=-1))
                else:
                    handoff.append(dict(position=position, packet=packet["packet"], **batch.inspect(packet, False)))
                batch.publish(directory / "batch.json", dict(rubric=RUBRIC, packets=packets,
                              preparing=position < len(cases), exhaustive=False, reuse_only=False))
                batch.publish(review, dict(directory=str(directory), count=len(cases), packets=handoff))
                gates[i].close()
                if i == 0:
                    print(f"STACKROOM_REVIEW_READY {review}", file=sys.stderr, flush=True)
                schedule(i + pipeline.capacity)
        except BaseException:
            for control in controls:
                control.cancel()
            raise
    return dict(directory=str(directory), review=str(review), count=len(packets),
                packets=[p.get("packet") for p in packets],
                incomplete=[p["position"] for p in handoff if "error" in p])


def run_trial(root):
    """Keep private receipts separate from the neutral directory sent to the grader."""
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    device = data_root() / ".bokehforge/splat-generation.lock"
    device.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(device, timeout=0), FileLock(root / "trial.lock", timeout=0):
        number = 1
        while (root / f"trial-{number:02d}/complete.json").exists():
            number += 1
        revision = generator_revision()
        folder = draw_prompts(root, number, revision)
        cases = batch.read(folder / "draw.json")["cases"]
        location = folder / "directory.json"
        if not location.exists():
            batch.publish(location, mkdtemp(prefix="batch-", dir=root))
        directory = Path(batch.read(location))
        config = directory / "batch.json"
        if config.exists() and batch.read(config)["rubric"] != RUBRIC:
            raise ValueError("Mismatched review protocol. Start a new study with --run.")
        started = monotonic()
        summary = prepare_cases(folder, directory, cases, revision)
        batch.publish(folder / "timing.json", {"invocation_seconds": round(monotonic()-started, 3),
                                               "rubric": RUBRIC})
        batch.publish(folder / "complete.json", summary)
        return summary


def main():
    if sys.argv[1:2] and sys.argv[1] in ("prepare", "inspect", "submit", "advance", "reply", "fail"):
        return batch.main(sys.modules[__name__])
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("blend", nargs="?", type=Path, help="Optional existing .blend to review instead")
    parser.add_argument("--prompt", action="append", help="Original prompt for an existing .blend")
    parser.add_argument("--run", type=Path, help="Experiment directory for automatic trials")
    args = parser.parse_args()
    if args.blend is None:
        if args.prompt:
            parser.error("--prompt requires an existing .blend")
        summary = run_trial(args.run or DEFAULT_RUN)
        print(json.dumps(summary))
        if summary["incomplete"]:
            raise SystemExit(1)
        return
    if args.run or not args.prompt or len(args.prompt) != 1:
        parser.error("For an existing .blend supply exactly one --prompt and omit --run")
    index = prepare_packet(args.blend, args.prompt[0])
    print(json.dumps(index))
    if "error" in index["packets"][0]:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, Timeout) as error:
        raise SystemExit(str(error)) from error
