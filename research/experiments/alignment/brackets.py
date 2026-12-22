"""Rebuild the alignment regression corpus without distributing any pixels."""

import argparse
import hashlib
import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

import cv2
import numpy as np

import fused_quality
import measure
import optical

HERE = Path(__file__).resolve().parent
PINS = json.loads((HERE / "regression.json").read_text())
SPLITS = tuple(PINS["encoded_corpus_sha256"])
HOPPER = "https://pancake-demos.penukonda.me/pancake/v1/stacks/hopper/r-0c2c5c0e72d65a22/frames"
KINDS = (
    "static",
    "shake",
    "breathing",
    "affine",
    "keystone",
    "exposure",
    "noise",
    "repeated",
    "gap",
    "parallax",
    "wind",
    "antenna",
    "leg",
    "wing",
    "drift",
)


def digest(files):
    """Bind the order as well as every source byte, without publishing filenames."""
    combined = hashlib.sha256()
    for path in files:
        with path.open("rb") as stream:
            combined.update(hashlib.file_digest(stream, "sha256").digest())
    return [len(files), combined.hexdigest()]


def jpeg_files(directory):
    return sorted(
        p for p in directory.iterdir() if p.suffix.lower() in {".jpg", ".jpeg"}
    )


def tracks(a, b, *, corners=400, spacing=10, **options):
    """Collect reciprocal patch matches with no assumed camera geometry."""
    p = cv2.goodFeaturesToTrack(a, corners, 0.004, spacing, blockSize=5)
    if p is None:
        return np.empty((0, 4))
    params = {"winSize": (31, 31), "maxLevel": 4, **options}
    q, ok, _ = cv2.calcOpticalFlowPyrLK(a, b, p, None, **params)
    back, reverse, _ = cv2.calcOpticalFlowPyrLK(b, a, q, None, **params)
    keep = (ok & reverse).ravel().astype(bool) & (
        np.linalg.norm(p - back, axis=2).ravel() <= 0.75
    )
    xy = np.hstack((p[keep, 0], q[keep, 0]))
    xy = xy[np.all((xy >= 10) & (xy < np.tile(a.shape[::-1], 2) - 10), axis=1)]
    if not len(xy):
        return xy

    def patches(image, coords):
        data = np.asarray(
            [cv2.getRectSubPix(image, (19, 19), tuple(v)) for v in coords],
            dtype=np.float32,
        ).reshape(-1, 361)
        data -= data.mean(axis=1, keepdims=True)
        return data / np.maximum(1e-6, np.linalg.norm(data, axis=1, keepdims=True))

    return xy[(patches(a, xy[:, :2]) * patches(b, xy[:, 2:])).sum(axis=1) >= 0.88]


def video_frames(directory, annotations, name, zoom, checksum):
    """Sample the full fixed-zoom run, including both ends."""
    if not any(
        np.isfinite(list(v["intrinsics_gt"].values())).all()
        for v in annotations.values()
    ):
        if any(
            v["lens_metadata"]["focal_length_mm"] != zoom for v in annotations.values()
        ):
            raise ValueError(f"Variable zoom without calibration in {name}")
        # Only focal length is needed for tracking. Some clips lack calibrated intrinsics.
        indices = sorted(map(int, annotations))
        first, last = indices[0], indices[-1]
        if indices != list(range(first, last + 1)):
            raise ValueError(f"Non-contiguous annotations for {name}")
    else:
        first, *_, last = optical.frame_numbers(annotations, zoom)
    wanted = set(np.linspace(first, last, 20, dtype=int).tolist())
    path = optical.fetch(directory, f"videos/{name}.mp4", checksum)
    media = cv2.VideoCapture(str(path))
    try:
        for i in range(last + 1):
            if not media.grab():
                raise ValueError(f"Missing {path} frame {i}")
            if i in wanted:
                ok, image = media.retrieve()
                if not ok:
                    raise ValueError(f"Cannot decode {path} frame {i}")
                yield image
    finally:
        media.release()


def real(folder, images):
    """Evaluate real captures on a common 960 px long edge."""
    files, pairs, recent = [], [], []
    for i, image in enumerate(images):
        h, w = image.shape[:2]
        size = tuple(round(v * 960 / max(w, h)) for v in (w, h))
        small = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
        path = folder / f"{i:04}.png"
        fused_quality.png(path, small)
        files.append(path)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        for lag in (1, 5):
            if i >= lag:
                matches = tracks(recent[-lag], gray)
                cells = np.floor(matches[:, :2] * (4, 4) / size)
                valid = len(matches) >= 24 and len(np.unique(cells, axis=0)) >= 4
                pairs.append([i - lag, i, matches.tolist() if valid else []])
        recent = recent[-4:] + [gray]
    return files, {"pairs": pairs}


def part(scene, kind, t, swing):
    """A flexible or hinged subject with a traveling band of sharp detail."""
    h, w = scene.shape
    u = np.linspace(0, 1, 121)
    arm = np.where(u < 0.5, u, 1 - u) if kind == "leg" else u**1.4
    x = w * (0.20 + 0.58 * u)
    y = h * (0.68 - 0.38 * u + swing * arm)
    if kind == "leg":
        y -= h * 0.4 * arm
    line = np.column_stack((x, y))
    overlay = np.zeros_like(scene)
    alpha = np.zeros_like(scene)
    for j, (px, py) in enumerate(np.rint(line).astype(int)):
        radius = 2 if kind in {"antenna", "leg"} else int(3 + 27 * np.sin(np.pi * u[j]))
        cv2.circle(alpha, (px, py), radius, 1.0, -1)
        cv2.circle(overlay, (px, py), radius, 0.12 + 0.77 * ((j // 3) % 2), -1)
    sharp = np.exp(-0.5 * ((np.arange(w) / w - 0.20 - 0.58 * t) / 0.085) ** 2)
    for field in (overlay, alpha):
        field[:] = sharp * field + (1 - sharp) * cv2.GaussianBlur(field, (0, 0), 3.1)
    scene[:] = scene * (1 - alpha) + overlay
    return line[::20].tolist()


def synthetic(folder, kind, seed, repeat):
    """Independent background landmarks, moving-part landmarks and focus donors."""
    rng = np.random.default_rng(seed)
    w = (384, 512, 640)[repeat % 3]
    h = w * 3 // 4
    n = (3, 5, 9, 13)[repeat % 4]
    if kind == "drift":
        n = (30, 60, 100)[repeat % 3]
    moving = kind in {"antenna", "leg", "wing", "wind"}
    if moving:
        n = 7
    base = np.zeros((h, w), np.float32)
    for step in (2, 6, 23, 54):
        base += cv2.resize(
            rng.normal(0, 0.081, (h // step, w // step)).astype(np.float32),
            (w, h),
            interpolation=cv2.INTER_CUBIC,
        )
    base = np.clip(base + 0.5, 0.03, 0.97)
    if kind == "repeated":
        base = (
            0.23 * base
            + 0.66 * np.tile(base[:48, :48], (h // 48 + 1, w // 48 + 1))[:h, :w]
        )
    if kind == "noise":
        base = 0.32 * base + 0.16
    depth = cv2.resize(rng.uniform(0, 1, (4, 5)), (w, h), interpolation=cv2.INTER_CUBIC)
    blur = cv2.GaussianBlur(base, (0, 0), 3.8)
    amplitude = rng.uniform(0.06, 0.31)
    files, truth, stations, blanks = [], [], [], []
    for i, t in enumerate(np.linspace(0, 1, n)):
        sharp = np.exp(-0.5 * ((depth - t) / 0.23) ** 2)
        scene = sharp * base + (1 - sharp) * blur
        if moving:
            swing = amplitude * np.sin((i + repeat) * 2.3)
            stations.append(part(scene, kind, t, swing))
        if kind == "parallax":
            scene[h // 4 : h // 2, w // 4 : 3 * w // 4] = np.roll(
                base, round(t * 30), 1
            )[h // 4 : h // 2, w // 4 : 3 * w // 4]
        magnitude = 14 if kind == "shake" else 4
        shift = rng.normal(0, magnitude, 2) + (
            t * (36 if kind == "drift" else 9),
            -4 * t,
        )
        transform = measure.pose(
            w,
            h,
            shift=shift,
            scale=1 + t * (0.085 if kind == "breathing" else 0.016),
            angle=rng.normal(0, 0.048 if kind == "shake" else 0.011),
            shear=0.038 * t if kind == "affine" else 0,
            aspect=1 - 0.03 * t if kind == "affine" else 1,
            perspective=(0.059 * t, -0.032 * t) if kind == "keystone" else (0, 0),
        )
        if i == 0 or kind == "static":
            transform = np.eye(3)
        image = cv2.warpPerspective(
            scene,
            transform,
            (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REFLECT_101,
        )
        if kind == "exposure":
            image *= rng.uniform(0.48, 1.45)
        if kind == "noise":
            image += rng.normal(0, 0.037, image.shape)
        if kind == "gap" and i == n // 2:
            image.fill(0.42)
            blanks.append(i)
        path = folder / f"{i:04}.png"
        fused_quality.png(path, np.uint8(np.clip(image * 255 + 0.5, 0, 255)))
        files.append(path)
        truth.append(transform.tolist())
    return files, {"truth": truth, "stations": stations, "blanks": blanks}


def long_motion(folder, kind, seed):
    """Move the sharp band across a flexible subject during a handheld sweep."""
    rng = np.random.default_rng(seed)
    w, h, n = 480, 360, 31
    texture = sum(
        cv2.resize(
            rng.normal(0, 0.07, (h // step, w // step)).astype(np.float32),
            (w, h),
            interpolation=cv2.INTER_CUBIC,
        )
        for step in (2, 8, 33, 51)
    )
    base = np.clip(texture + 0.53, 0.04, 0.96)
    blur = cv2.GaussianBlur(base, (0, 0), 5.0)
    depth = cv2.resize(rng.uniform(0, 1, (5, 6)), (w, h), interpolation=cv2.INTER_CUBIC)
    files, truth, stations = [], [], []
    for i, t in enumerate(np.linspace(0, 1, n)):
        sharp = np.exp(-0.5 * ((depth - t) / 0.10) ** 2)
        scene = (blur + sharp * (base - blur)).astype(np.float32)
        swing = (
            0.18 * np.cos(t * 17) if kind == "wind" else 0.12 * np.sin(t * 20 + seed)
        )
        stations.append(part(scene, kind, t, swing))
        pose = np.eye(3)
        if i:
            pose = measure.pose(
                w,
                h,
                shift=rng.normal(0, 5, 2) + [t * 37, -t * 21],
                scale=1 + t * 0.075,
                angle=rng.normal(0, 0.011),
            )
        image = cv2.warpPerspective(
            scene,
            pose,
            (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REFLECT_101,
        )
        path = folder / f"{i:04d}.png"
        fused_quality.png(path, (np.clip(image, 0, 1) * 255).round().astype(np.uint8))
        files.append(path)
        truth.append(pose.tolist())
    return files, {
        "truth": truth,
        "stations": stations,
        "donor_frames": list(range(0, n, 5)),
    }


def plan(split):
    """Expand every seed, including cases with missing detail."""
    if split == "field":
        for name, pin in json.loads((HERE / "field.json").read_text()).items():
            yield Path(name).name, "field", (name, pin)
        return
    spec = PINS[split]
    if split == "long-motion":
        for i in range(spec["replicates"] * len(spec["kinds"])):
            kind = spec["kinds"][i % len(spec["kinds"])]
            seed = spec["first_seed"] + i
            yield f"{kind}-{seed}", "synthetic", (kind, seed)
        return
    for j in range(spec.get("replicates", 0)):
        for k, kind in enumerate(KINDS):
            seed = spec["first_seed"] + 100 * j + k
            yield f"{kind}-{seed}", "synthetic", (kind, seed, j)
    if split == "dev":
        for seed, kind in measure.ROLLOUT_HOLDOUT:
            yield f"legacy-{seed}", "legacy", (seed, kind)
    for index, view in enumerate(spec["renders"]):
        yield f"d29-{index:02}", "render", (view, index)
    for name, pin in spec.get("videos", {}).items():
        yield name, "influx", (name, *pin)
    if "hopper" in spec:
        yield "hopper", "hopper", ("hopper", spec["hopper"])


def verify(cache, split):
    """Detect accidental seed, transformation, codec and membership changes."""
    pins = []
    for name, group, _ in plan(split):
        case = json.loads((cache / name / "case.json").read_text())
        if case["group"] != group:
            raise ValueError(f"Unexpected group for {name}")
        pins.append(case["pin"])
    checksum = hashlib.sha256(json.dumps(pins).encode()).hexdigest()
    if checksum != PINS["encoded_corpus_sha256"][split]:
        raise ValueError(
            f"Unexpected {split} inputs ({checksum}). Check the pinned environment."
        )


def prepare(args):
    raw = args.data / "raw" if args.data else None
    cache = args.cache / args.split
    if args.split not in {"field", "unseen", "long-motion"}:
        if PINS["influx_revision"] != optical.REVISION:
            raise ValueError("InFlux revision changed")
        # Download the single shared metadata file before starting any video workers.
        video_root = raw / "InFlux-Real" / optical.REVISION / "influx"
        meta = optical.fetch(
            video_root, optical.CALIBRATION, optical.CALIBRATION_SHA256
        )
        annotations = json.loads(meta.read_text())
    if args.split not in {"field", "long-motion"}:
        catalog = HERE.parents[2] / "bokehforge/src/bokehforge/data/sources.json"
        entry = next(
            d for d in json.loads(catalog.read_text())["datasets"] if d["id"] == "D29"
        )
        archive = raw / "D29/InfinigenDefocus.zip"
        item = next(f for f in entry["files"] if f["path"] == archive.name)
        archive.parent.mkdir(parents=True, exist_ok=True)
        if not archive.exists():
            temp = archive.with_suffix(".partial")
            subprocess.run(["curl", "-fsSL", item["url"], "-o", temp], check=True)
        else:
            temp = archive
        with temp.open("rb") as fp:
            if hashlib.file_digest(fp, "sha256").hexdigest() != item["sha256"]:
                raise ValueError("Unexpected D29 archive")
        if temp != archive:
            temp.rename(archive)

    def build(case):
        name, group, params = case
        folder = cache / name
        folder.mkdir(parents=True, exist_ok=True)
        if args.split == "long-motion":
            files, info = long_motion(folder, *params)
        elif group == "synthetic":
            files, info = synthetic(folder, *params)
        elif group == "legacy":
            files, truth, points, _ = measure.fixture(*params, folder, None)
            info = {
                "truth": np.array(truth).tolist(),
                "points": points.tolist(),
                "blanks": [1] if params[1] == "missing-detail" else [],
            }
        elif group == "render":
            view, index = params
            with ZipFile(archive) as z:
                _, ref, files, _, truth = fused_quality.read_fixture(
                    z, PurePosixPath(view), folder, index
                )
            fused_quality.png(folder / "reference.png", ref)
            info = {"truth": np.array(truth).tolist()}
        elif group == "influx":
            files, info = real(
                folder, video_frames(video_root, annotations[name], *params)
            )
        else:
            directory, pin = params
            if group == "hopper":
                source = raw / directory
                source.mkdir(parents=True, exist_ok=True)
                for i in range(1, pin[0] + 1):
                    path = source / f"{i:03}.jpg"
                    if not path.exists():
                        subprocess.run(
                            ["curl", "-fsSL", f"{HOPPER}/{path.name}", "-o", path],
                            check=True,
                        )
            else:
                source = args.photos / directory
            originals = jpeg_files(source)
            if digest(originals) != pin:
                raise ValueError(f"Source mismatch for {name}")
            files, info = real(folder, (cv2.imread(str(f)) for f in originals))
        info.update(
            group=group,
            files=[str(f.relative_to(folder)) for f in files],
            pin=digest(files),
        )
        (folder / "case.json").write_text(json.dumps(info, allow_nan=False))
        print(name, len(files), flush=True)

    with ThreadPoolExecutor(args.jobs) as pool:
        list(pool.map(build, plan(args.split)))
    verify(cache, args.split)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=SPLITS)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--photos", type=Path)
    parser.add_argument(
        "--data", type=Path, default=os.environ.get("BOKEHFORGE_DATA_ROOT")
    )
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if not args.data and args.split not in {"long-motion", "field"}:
        parser.error("Specify --data or BOKEHFORGE_DATA_ROOT.")
    if args.split == "field" and not args.photos:
        parser.error("Specify --photos for field.")
    cv2.setNumThreads(1)
    prepare(args)
