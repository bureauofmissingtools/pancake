"""Build a read-only review of the four local hopper sweeps from finished CLI jobs."""

import argparse
import json
import subprocess
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

SWEEPS = {
    4: (108420, 108480),
    5: (107680, 107709),
    6: (107813, 107842),
    8: (107933, 107962),
}
FALLBACK = {"provisional", "uncertain"}


def render(cli, samples, directory, reference, numbers):
    """Render the named JPEGs in capture order, keeping existing experiments intact."""
    directory.mkdir(parents=True, exist_ok=False)
    for number in numbers:
        start, end = SWEEPS[number]
        name = f"hopper-{number}"
        paths = [samples / name / f"_B{i}.jpg" for i in range(start, end + 1)]
        with (directory / f"{name}.json").open("x") as output:
            subprocess.run(
                [
                    cli,
                    "--gpu",
                    "--alignment-ref",
                    reference,
                    "--keep-order",
                    "--input",
                    *paths,
                    "--output",
                    directory / f"{name}.png",
                    "--bit-depth",
                    "8",
                    "--source-attribution-output",
                    directory / f"{name}-sources.png",
                    "--json",
                    "--registration-report",
                ],
                stdout=output,
                check=True,
            )


def sampled_sources(bgr, crop, metrics):
    """Reproduce quality.rs tally_shares on the crop-sized RGB16 attribution export."""
    _, _, width, height = crop
    if bgr is None or bgr.dtype != np.uint16 or bgr.shape != (height, width, 3):
        raise ValueError("Expected a crop-sized 16-bit attribution PNG")
    dx, dy = (width + 127) // 128, (height + 127) // 128
    grid = bgr[::dy, ::dx]
    indices = np.where(grid[:, :, 0] == 65535, grid[:, :, 2].astype(int), -1)
    valid = indices[indices >= 0]
    if not valid.size or valid.max() >= len(metrics):
        raise ValueError("Missing attribution or invalid source index")
    shares = np.bincount(valid, minlength=len(metrics)) / valid.size
    if not np.allclose(
        shares, [m["dominant_share"] for m in metrics], atol=1e-7, rtol=0
    ):
        raise ValueError("Sample grid disagrees with the finished stack")
    return {"dx": dx, "dy": dy, "rows": indices.tolist()}


def area_evidence(areas, crop, photo, sources, frames):
    """Compare the suggested source and actual blend over each clipped box."""
    left, top, width, height = crop
    if photo is None or photo.shape != (height, width):
        raise ValueError("Expected a crop-sized grayscale read of the rendered stack")
    for a in areas:
        u, v, w, h = a["bounds"]
        x, y = u - left, v - top
        if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > width or y + h > height:
            raise ValueError("Region lies outside the retained crop")
        patch = photo[y : y + h, x : x + w]
        data = sources[y : y + h, x : x + w]
        valid = data[:, :, 2][data[:, :, 0] == 65535]
        if not valid.size or valid.max() >= len(frames):
            raise ValueError("No usable area attribution")
        shares = np.bincount(valid, minlength=len(frames)) / valid.size
        evidence = dict(
            a,
            dark=float(np.mean(patch <= 20)),
            leader=int(shares.argmax()),
            leaderShare=shares.max(),
            fallbackShare=sum(
                s
                for f, s in zip(frames, shares, strict=True)
                if f["status"] in FALLBACK
            ),
        )
        if "globalFrame" in a:
            evidence["globalHere"] = shares[a["globalFrame"]]
        if "donor" in a:
            evidence["donorShare"] = shares[a["donor"]]
        yield evidence


def read(directory, number):
    """Keep source ordinals bound to the original job, including when filtering."""
    name = f"hopper-{number}"
    job = json.loads((directory / f"{name}.json").read_text())
    review = job["registration"]
    quality = review["quality"]
    paths = list(map(Path, job["inputs"]))
    start, end = SWEEPS[number]
    if [p.name for p in paths] != [f"_B{i}.jpg" for i in range(start, end + 1)]:
        raise ValueError(f"Unexpected input order for {name}")
    frames = [
        dict(fit, **metric, name=p.name, url=p.resolve().as_uri())
        for p, fit, metric in zip(
            paths, review["frames"], quality["frames"], strict=True
        )
    ]
    sources = cv2.imread(str(directory / f"{name}-sources.png"), cv2.IMREAD_UNCHANGED)
    grid = sampled_sources(sources, job["crop"], quality["frames"])
    print(name, job["crop"], Counter((f["status"], f.get("issue")) for f in frames))
    for status in sorted(FALLBACK):
        rows = [f for f in frames if f["status"] == status]
        print(status, len(rows), f"{sum(f['dominant_share'] for f in rows):.2%}")
    photo = cv2.imread(str(directory / f"{name}.png"), cv2.IMREAD_GRAYSCALE)
    areas = list(area_evidence(quality["regions"], job["crop"], photo, sources, frames))
    # A hand-picked comparison, kept separate from the detector's findings.
    face = None
    if number == 5:
        largest = max(range(len(frames)), key=lambda i: frames[i]["dominant_share"])
        (face,) = area_evidence(
            [
                {
                    "bounds": [1300, 650, 480, 640],
                    "issue": "manual_face_sample",
                    "globalFrame": largest,
                }
            ],
            job["crop"],
            photo,
            sources,
            frames,
        )
        print("Manual face sample", face)
    print("Areas", areas)
    return {
        "name": name,
        "crop": job["crop"],
        "frames": frames,
        "areas": areas,
        "face": face,
        "grid": grid,
        "reference": job["settings"]["alignment_reference"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--cli", type=Path)
    parser.add_argument("--samples", type=Path)
    parser.add_argument(
        "--previous", action="store_true", help="Compare hopper-8 with Previous"
    )
    args = parser.parse_args()
    if bool(args.cli) != bool(args.samples):
        parser.error(
            "Supply both --cli and --samples to render, or neither to reuse outputs"
        )
    if args.cli:
        render(
            args.cli.resolve(), args.samples.resolve(), args.directory, "auto", SWEEPS
        )
    data = [read(args.directory, number) for number in SWEEPS]
    if args.previous:
        if args.cli:
            render(
                args.cli.resolve(),
                args.samples.resolve(),
                args.directory / "previous",
                "previous",
                [8],
            )
        comparison = read(args.directory / "previous", 8)
        if comparison["reference"] != "previous":
            parser.error("Expected Previous as the reference for the comparison")
        comparison["name"] = "previous/hopper-8"
        data.append(comparison)
    template = Path(__file__).with_name("review.html").read_text()
    payload = json.dumps(data, separators=(",", ":")).replace("<", r"\u003c")
    (args.directory / "index.html").write_text(template.replace("/*REPORTS*/", payload))


if __name__ == "__main__":
    main()
