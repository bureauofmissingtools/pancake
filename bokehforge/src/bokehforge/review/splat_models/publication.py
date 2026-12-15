"""Write metric camera metadata for new assets and resumed legacy exports."""

from math import cos, radians, sin, tan

import numpy as np
from scipy.spatial.transform import Rotation

if __package__:
    from .runtime import atomic_json, sha256
else:  # Standalone CUDA worker
    from runtime import atomic_json, sha256


def review_cameras(extent_m, span):
    height = float(0.52 * span[2])
    fov = radians(27)
    width, vertical = 1280, 1024
    focal = vertical / (2 * tan(fov / 2))
    cameras = []
    for label, field, angles in (
        (
            "overview",
            extent_m * 1.25,
            ((0, 41), (25, 32), (86, 18), (160, 32), (246, 45), (315, 73)),
        ),
        ("detail", extent_m * 0.83, ((14, 45), (92, 29))),
    ):
        distance = field / (2 * tan(fov / 2))
        for index, (yaw, pitch) in enumerate(angles, 1):
            yaw, pitch = radians(yaw), radians(pitch)
            back = np.array([-sin(yaw) * cos(pitch), cos(yaw) * cos(pitch), sin(pitch)])
            right = np.array([-cos(yaw), -sin(yaw), 0])
            quaternion = Rotation.from_matrix(
                np.column_stack((right, np.cross(back, right), back))
            )
            cameras.append(
                {
                    "position": (back * distance + [0, 0, height]).tolist(),
                    "quaternion_wxyz": quaternion.as_quat(scalar_first=True).tolist(),
                    "intrinsics_px": [focal, focal, width / 2, vertical / 2],
                    "label": f"{label}-{index}",
                }
            )
    return {"space": "source", "resolution": [1, vertical, width], "cameras": cameras}


def publish(folder, job, inference, span, calibration, settings):
    extent_m = job["extent_m"]
    capture = folder / "capture"
    capture.mkdir(exist_ok=True)
    atomic_json(
        capture / "capture.json",
        {"positions_to_metres": 1.0, "source_extent_m": extent_m},
    )
    atomic_json(folder / "trajectory.json", review_cameras(extent_m, span))
    atomic_json(
        folder / "generation.json",
        {
            **inference,
            "label": job.get("label") or " ".join(job["prompt"].split())[:140],
            "model": "Text-to-splat",
            "up": "z",
            "camera_mode": "scene",
            "extent_m": extent_m,
            "closest_vertical_field_m": 0.83 * extent_m,
            "focus_fractions": [0.10, 0.50, 0.92],
            "support": False,
            "orbit_center": [0.0, 0.0, float(0.52 * span[2])],
            "calibration_settings": settings,
            "calibration": calibration,
            "gaussians": calibration["kept_gaussians"],
            "sh_degree": calibration["sh_degree"],
            "ply_sha256": sha256(folder / "source.ply"),
        },
    )
