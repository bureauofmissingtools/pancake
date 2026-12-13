"""Transfer fine texture from the current synthetic photograph onto a persistent 3D field."""

import numpy as np
import torch
import torch.nn.functional as F
from harmonics import sampling_directions


def blur(x, width):
    # Separable box filter in linear pixel coordinates.
    v = F.avg_pool2d(x, (1, width), 1, (0, width // 2), count_include_pad=False)
    return F.avg_pool2d(v, (width, 1), 1, (width // 2, 0), count_include_pad=False)


def cameras(size, count):
    for back in sampling_directions(count):
        right = np.cross([0, 0, 1], back)
        right /= np.linalg.norm(right)
        view = np.eye(4)
        view[:3, :3] = [right, np.cross(right, back), -back]
        view[2, 3] = 1
        f, c = 2 * size, size / 2
        k = [[f, 0, c], [0, f, c], [0, 0, 1]]
        yield tuple(
            torch.as_tensor(a, device="cuda", dtype=torch.float32)[None]
            for a in (view, k)
        )
