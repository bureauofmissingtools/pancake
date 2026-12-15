"""An area emitter and negative fill with an analytic low-order SH projection."""

import numpy as np
from harmonics import DC, basis, unit


def sweep(coeff, norm, strength):
    """Transfer some fixed pigment contrast into an environment reflection.

    A zonal polynomial of the mirror-to-emitter cosine can be projected
    exactly via the spherical harmonic addition theorem. The third order
    lobe sharpens the leading edge, the opposing flag gives a moving trough.
    """
    lights = [
        ((-0.76, -0.46, 0.49), 1.0),
        ((0.33, 0.82, 0.31), 0.7),
        ((0.85, -0.49, 0.15), -0.67),
    ]
    for start in range(0, len(coeff), 32768):
        b = slice(start, start + 32768)
        c = coeff[b]
        n = unit(norm[b])
        rgb = (0.5 + DC * c[:, 0]).clip(0.01, 0.99)
        # Extract neutral luminous excess as a candidate for angular transport.
        white = np.maximum(rgb.min(1) - 0.46, 0)
        c[:, 0] -= (0.32 * strength / DC) * white[:, None]
        spec = (0.75 + 0.45 * rgb.max(1) + white) * strength
        for point, power in lights:
            axis = unit(np.array(point, "f"))
            dot = n @ axis
            direction = 2 * dot[:, None] * n - axis
            # P1, P2 and P3 with zero spherical mean. Camera to point
            # convention is the negative of the outgoing direction.
            y = basis(-direction).astype("f")
            for l, gain in ((1, 0.20), (2, 0.30), (3, 0.19)):
                if l * l >= c.shape[1]:
                    break
                k = slice(l * l, (l + 1) ** 2)
                term = power * gain * (4 * np.pi / (2 * l + 1)) * y[:, k]
                c[:, k] += term[:, :, None] * spec[:, None, None]


def dielectric(p, sh, a, s, q, n):
    """Let far-side inclusions contribute through a low-extinction outer wall."""
    sh[:, 0] += 0.125 / DC
    rgb = (0.5 + DC * sh[:, 0]).clip(0, 1)
    # Desaturate the bulk. Keep dense absorbers and dark inclusions.
    color = 0.82 * rgb + 0.18 * rgb.mean(1, keepdims=True)
    sh[:, 0] = (0.83 * color + 0.135 - 0.5) / DC
    sh[:, 1:] *= 0.92
    sweep(sh, n, 0.46)
    depth = -np.log1p(-a.clip(0, 0.99999))
    transmission = 0.66 * (1.3 - 0.67 * rgb.mean(1))
    opacity = -np.expm1(-depth * transmission)
    return p, sh, opacity, s, q


def separate(p, sh, area, metal):
    """Separate fixed glints from dark pigment using a local diffuse envelope."""
    from scipy.ndimage import gaussian_filter, map_coordinates

    factor = 0.83
    rgb = (0.5 + sh[:, 0] * DC).clip(0.001, 0.999)
    xyz = (p - p.min(0)) * (157 / np.ptp(p, axis=0).max()) + 3
    ij = tuple(xyz.round().astype(int).T)
    # Visibility selects which surface contributes to each neighborhood.
    wt = np.sqrt(area.clip(0.00001))

    def blur(values):
        grid = np.zeros((164,) * 3, "f")
        np.add.at(grid, ij, values)
        return map_coordinates(gaussian_filter(grid, 1.5), xyz.T, order=1)

    mass = blur(wt)
    envelope = np.column_stack([blur(wt * c) / mass.clip(1e-6) for c in rgb.T])
    bright = np.maximum(rgb.min(1) - envelope.min(1), 0)
    y = rgb.mean(1)
    spec = bright + np.maximum(y - 0.59, 0)
    tint = (rgb + 0.22) / (y[:, None] + 0.22) if metal else np.ones_like(rgb)
    sh[:, 0] = (
        (rgb - factor * spec[:, None] * tint + 0.10 * factor).clip(0.01, 0.98) - 0.5
    ) / DC
    sh[:, 1:] *= 1 + 0.4 * spec[:, None, None]

    # Compress stationary luminance without flattening the angular response.
    rgb = (0.5 + DC * sh[:, 0]).clip(0.01, 0.99)
    lum = rgb.mean(1, keepdims=True)
    ratio = (0.14 + rgb) / (0.14 + lum)
    level = np.median(lum[area > np.median(area)]) if np.ptp(area) else 0.45
    rgb += 0.45 * (level - lum) * ratio
    sh[:, 0] = (rgb.clip(0.01, 0.93) - 0.5) / DC
    sh[:, 1:] *= 1.18
