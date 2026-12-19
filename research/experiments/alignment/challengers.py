"""Development-only ablations for proposed registration changes."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import cv2
import numpy as np

from brackets import plan
from regression import geometry, normalize, observed, project, read_case


def matrix(params, shape):
    """Similarity around the pixel center with normalized rotation and scale."""
    a, b, dx, dy = params
    h, w = shape
    x, y = (w - 1) / 2, (h - 1) / 2
    return np.array(
        [
            [a, -b, dx + x - a * x + b * y],
            [b, a, dy + y - b * x - a * y],
            [0.0, 0.0, 1.0],
        ]
    )


def support(fixed, moving, transform):
    """Median tile correlation on a fixed subset, independent of landmark tracks."""
    h, w = fixed.shape
    a = fixed[: h // 6 * 6, : w // 6 * 6]
    b = cv2.warpPerspective(
        moving,
        transform,
        (w, h),
        flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
        borderValue=-1,
    )[: a.shape[0], : a.shape[1]]

    def cells(image):
        return (
            image.reshape(6, h // 6, 6, w // 6)
            .transpose(0, 2, 1, 3)
            .reshape(36, -1)[1::2]
        )

    x, y = cells(a), cells(b)
    good = np.all(y >= 0, axis=1) & (x.std(axis=1) > 0.012)
    if good.sum() < 6:
        return 0.0
    x = x[good] - x[good].mean(axis=1, keepdims=True)
    y = y[good] - y[good].mean(axis=1, keepdims=True)
    corr = (x * y).mean(axis=1) / (x.std(axis=1) * y.std(axis=1) + 1e-9)
    return float(max(0, np.median(corr)))


def fit(fixed, moving):
    """Robust four-parameter Gauss-Newton fit at four Gaussian pyramid levels."""
    if min(fixed.std(), moving.std()) < 0.005:
        return np.eye(3), 0.0
    pyramid = [(fixed, moving)]
    for _ in range(3):
        a, b = pyramid[-1]
        pyramid.append((cv2.pyrDown(a), cv2.pyrDown(b)))
    params = np.array([1.0, 0.0, 0.0, 0.0])
    for a, b in reversed(pyramid):
        params[2:] *= 2
        h, w = a.shape
        stride = max(1, w // 48)
        y, x = np.mgrid[2 : h - 2 : stride, 2 : w - 2 : stride].astype(np.float32)
        center = np.array([(w - 1) / 2, (h - 1) / 2])
        u, v = x - center[0], y - center[1]
        data = a[2 : h - 2 : stride, 2 : w - 2 : stride]
        gradient = cv2.merge(
            [
                b,
                cv2.Sobel(b, -1, 1, 0, scale=0.125),
                cv2.Sobel(b, -1, 0, 1, scale=0.125),
            ]
        )
        for _ in range(6):
            scale, angle, dx, dy = params
            sx = (x + (scale - 1) * u - angle * v + dx).astype(np.float32)
            sy = (y + angle * u + (scale - 1) * v + dy).astype(np.float32)
            keep = (sx > 1) & (sx < w - 2) & (sy > 1) & (sy < h - 2)
            if keep.sum() < 30:
                return np.eye(3), 0.0
            z, gx, gy = cv2.remap(gradient, sx, sy, cv2.INTER_LINEAR)[keep].T
            X, Y = u[keep], v[keep]
            residual = data[keep] - z
            residual -= np.median(residual)
            jac = np.stack([gx * X + gy * Y, gy * X - gx * Y, gx, gy], axis=1)
            weighted = jac.T / (1 + (residual / 0.055) ** 2)
            delta = np.linalg.solve(
                weighted @ jac + np.eye(4) * 1e-6, weighted @ residual
            )
            params += delta
            if np.linalg.norm(delta * (w, w, 1, 1)) < 0.02:
                break
        if not 0.8 < params[0] < 1.2 or abs(params[1]) > 0.2:
            return np.eye(3), 0.0
    transform = matrix(params, fixed.shape)
    return transform, support(fixed, moving, transform)


def graph(links, n, anchor, width):
    """Robust least squares over complex similarities from each image to the anchor."""
    rows = np.zeros((2 * len(links), 2 * n), complex)
    weights = []
    for k, ((i, j), (m, quality)) in enumerate(links.items()):
        rows[2 * k, 2 * i] = 1
        rows[2 * k, 2 * j] = -complex(*m[:2, 0])
        rows[2 * k + 1, 2 * i + 1] = 1
        rows[2 * k + 1, 2 * j + 1] = -1
        rows[2 * k + 1, 2 * j] = -complex(*m[:2, 2]) / width
        weights.extend([max(0.002, quality**6)] * 2)
    unknown = np.arange(2 * n) // 2 != anchor
    target = -rows[:, 2 * anchor]
    design = rows[:, unknown]
    values = np.zeros(2 * n, complex)
    values[2 * anchor] = 1
    weight = np.array(weights)
    for _ in range(4):
        weighted = design.conj().T * weight
        values[unknown] = np.linalg.solve(
            weighted @ design + 1e-12 * np.eye(design.shape[1]), weighted @ target
        )
        weight = weights / (1 + np.abs(rows @ values * width / 1.25) ** 2)
    maps = []
    for a, t in values.reshape(-1, 2):
        if abs(a) < 0.1:
            return [np.eye(3)] * n
        maps.append(
            np.linalg.inv(
                [
                    [a.real, -a.imag, t.real * width],
                    [a.imag, a.real, t.imag * width],
                    [0, 0, 1],
                ]
            )
        )
    return [m @ np.linalg.inv(maps[0]) for m in maps]


def trajectories(images, anchor, original):
    """Compare chronological fitting, outward fitting, evidence selection and a graph."""
    n = len(images)
    links = {}
    for lag in (1, 2, 4):
        for i in range(n - lag):
            links[i, i + lag] = fit(images[i], images[i + lag])
    forward = [np.eye(3)]
    for i in range(1, n):
        m, score = links[i - 1, i]
        forward.append(m @ forward[-1] if score > 0.65 else original[i])
    yield "chronological", forward

    outward = [np.eye(3)] * n
    choice = [np.eye(3)] * n
    for step in (-1, 1):
        for j in range(anchor + step, n if step > 0 else -1, step):
            i = j - step
            if (i, j) not in links:
                links[i, j] = fit(images[i], images[j])
            m, score = links[i, j]
            if (anchor, j) not in links:
                links[anchor, j] = fit(images[anchor], images[j])
            absolute, direct = links[anchor, j]
            fallback = original[j] @ np.linalg.inv(original[anchor])
            outward[j] = m @ outward[i] if score > 0.65 else fallback
            proposals = [fallback, absolute, m @ choice[i]]

            def evidence(matrix, i=i, j=j):
                local = matrix @ np.linalg.inv(choice[i])
                return support(images[i], images[j], local) + support(
                    images[anchor], images[j], matrix
                )

            choice[j] = (
                max(proposals, key=evidence) if max(score, direct) > 0.65 else fallback
            )
    for name, maps in [("outward", outward), ("evidence", choice)]:
        yield name, [m @ np.linalg.inv(maps[0]) for m in maps]
    yield "graph", graph(links, n, anchor, images[0].shape[1])


def compensate(images, maps, case):
    """Apply reciprocal DIS flow after camera alignment, measure subject and background."""
    mid = len(images) // 2
    truth = np.asarray(case["truth"])
    stations = np.asarray(case["stations"])
    h, w = images[0].shape
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    registered = [
        cv2.warpPerspective(
            im,
            m @ np.linalg.inv(maps[mid]),
            (w, h),
            flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
        )
        for im, m in zip(images, maps, strict=True)
    ]
    values = []
    background = []
    for i, frame in enumerate(registered):
        if i == mid:
            continue
        forward = flow.calc(registered[mid], frame, None)
        reverse = flow.calc(frame, registered[mid], None)
        # Neither the solver nor its acceptance test receives the landmarks.
        points = project(truth[mid], stations[mid][i : i + 1])
        control = points + [0, -38]
        points = np.vstack((points, control))
        expected = project(
            maps[mid] @ np.linalg.inv(maps[i]) @ truth[i],
            np.vstack((stations[i][i], project(np.linalg.inv(truth[mid]), control))),
        )

        def sample(field, xy):
            return cv2.remap(
                field, xy.astype(np.float32).reshape(1, -1, 2), None, cv2.INTER_LINEAR
            )[0]

        delta = sample(forward, points)
        good = np.linalg.norm(delta + sample(reverse, points + delta), axis=1) < 1
        residual = expected - points
        for k, output in enumerate((values, background)):
            output.append(
                [
                    float(np.linalg.norm(residual[k])),
                    float(np.linalg.norm(residual[k] - delta[k] * good[k])),
                ]
            )
    return {"stations": values, "controls": background}


def experiment(name, cache, baseline):
    cv2.setNumThreads(1)
    files, case, fingerprint = read_case(cache, name)
    report = json.loads((baseline / f"{name}.json").read_text())
    if fingerprint != report["fingerprint"]:
        raise ValueError(name)
    maps = normalize(report)
    anchor = next(
        i for i, f in enumerate(report["frames"]) if f["status"] == "reference"
    )
    images = [cv2.imread(str(f), cv2.IMREAD_GRAYSCALE) for f in files]
    h, w = images[0].shape
    small = [
        (
            cv2.resize(
                image, (256, round(h * 256 / w)), interpolation=cv2.INTER_AREA
            ).astype(np.float32)
            / 255
        )
        for image in images
    ]
    sx, sy = small[0].shape[1] / w, small[0].shape[0] / h
    down = np.array([[sx, 0, (sx - 1) * 0.5], [0, sy, (sy - 1) * 0.5], [0, 0, 1]])
    up = np.linalg.inv(down)
    prior = [down @ m @ up for m in maps]
    row = {"name": name, "group": case["group"], "methods": {}}
    if case.get("stations"):
        row.update(compensate(images, maps, case))
    for method, trial in [("original", prior), *trajectories(small, anchor, prior)]:
        full = [up @ m @ down for m in trial]
        if "truth" in case:
            metrics = geometry(case, [w, h], full, ["aligned"] * len(full))
        else:
            metrics = observed(case, full)
        row["methods"][method] = metrics
    print(name, flush=True)
    return row


def summarize(rows):
    for group in sorted({r["group"] for r in rows}):
        subset = [r for r in rows if r["group"] == group]
        for method in subset[0]["methods"]:
            for key in ("errors", "adjacent", "lag5"):
                values = [
                    x for row in subset for x in row["methods"][method].get(key, [])
                ]
                if values:
                    print(
                        group,
                        method,
                        key,
                        len(values),
                        np.percentile(values, [50, 95]).round(3),
                        sum(v > (2 if key == "errors" else 5) for v in values),
                    )
    for key in ("stations", "controls"):
        data = np.array([pair for row in rows for pair in row.get(key, [])])
        if len(data):
            print(key, np.percentile(data, [50, 95], axis=0), (data > 2).sum(axis=0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=["dev", "field"])
    parser.add_argument("cache", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    worker = partial(
        experiment, cache=args.cache / args.split, baseline=args.baseline / args.split
    )
    with ProcessPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(worker, [n for n, _, _ in plan(args.split)]))
    args.out.write_text(json.dumps(rows, allow_nan=False))
    summarize(rows)
