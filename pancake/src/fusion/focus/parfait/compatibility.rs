//! Compare registered observations before changing the running image.
//! The resulting vote is shared by RGB composition and source attribution.

use cubecl::prelude::*;

use super::texture::tone;
use super::{contrast_gate, covered, signal};

/// Reject missing probes and estimate the largest change in the RGB
/// offset across the neighborhood. A true exposure offset survives a
/// common gradient, while different slopes or texture do not.
#[cube(expand_only)]
fn disagreement(
    frame: &Tensor<f32>,
    image: &Tensor<f32>,
    totals: &Tensor<f32>,
    coverage: &ComptimeOption<Box<[u32]>>,
    center: usize,
    site: usize,
) -> f32 {
    if !covered(coverage, site) || totals[site] == 0.0 {
        1.0_f32
    } else {
        let mut error = 0.0_f32;
        #[unroll]
        for channel in 0_usize..3 {
            let a = signal(frame, 3 * site + channel) - signal(frame, 3 * center + channel);
            let b = signal(image, 3 * site + channel) - signal(image, 3 * center + channel);
            let detail = 0.5 * f32::max(a.abs(), b.abs());
            error = f32::max(error, f32::max(detail, (a - b).abs()));
        }
        error
    }
}

/// Same-direction low-frequency contrast in both observations is evidence
/// that they show the same surface under a small exposure change. A ramp
/// present in only one observation provides no such support.
#[cube(expand_only)]
fn shared_slope(
    frame: &Tensor<f32>,
    image: &Tensor<f32>,
    center: usize,
    a: usize,
    b: usize,
) -> f32 {
    let u = tone(frame, a) - tone(frame, b);
    let v = tone(image, a) - tone(image, b);
    // A remote step can match the span while missing the midpoint.
    // Subtract its curvature so only two-sided slopes lend support.
    let da = tone(frame, a) + tone(frame, b) - 2.0 * tone(frame, center);
    let db = tone(image, a) + tone(image, b) - 2.0 * tone(image, center);
    f32::min(u * v, f32::min(u * u - da * da, v * v - db * db))
}

/// At the crest of a soft pattern its contrast can look like an exposure
/// change. An offset that reverses on both sides belongs to the pattern.
#[cube(expand_only)]
fn reversal(
    frame: &Tensor<f32>,
    image: &Tensor<f32>,
    totals: &Tensor<f32>,
    coverage: &ComptimeOption<Box<[u32]>>,
    pixel: usize,
    offset: f32,
    step: usize,
) -> f32 {
    let a = pixel - step;
    let b = pixel + step;
    if covered(coverage, a) && covered(coverage, b) && totals[a] > 0.0 && totals[b] > 0.0 {
        let left = tone(image, a) - tone(frame, a);
        let right = tone(image, b) - tone(frame, b);
        f32::min(offset * left, offset * right)
    } else {
        0.0_f32
    }
}

/// Estimate compatibility in flat fields without averaging across an edge.
#[cube(expand_only)]
fn backdrop(
    frame: &Tensor<f32>,
    image: &Tensor<f32>,
    totals: &Tensor<f32>,
    coverage: &ComptimeOption<Box<[u32]>>,
    pixel: usize,
    width: usize,
    height: usize,
    reliable: f32,
) -> f32 {
    let x = pixel % width;
    let y = pixel / width;
    let mut spread = 0.0_f32;
    let mut matched = 0.0_f32;
    for index in 0_usize..2 {
        let step = 1 + 15 * index;
        let left = pixel - usize::min(x, step);
        let right = pixel + usize::min(width - 1 - x, step);
        let top = pixel - width * usize::min(y, step);
        let bottom = pixel + width * usize::min(height - 1 - y, step);
        let a = disagreement(frame, image, totals, coverage, pixel, left);
        let b = disagreement(frame, image, totals, coverage, pixel, right);
        let c = disagreement(frame, image, totals, coverage, pixel, top);
        let d = disagreement(frame, image, totals, coverage, pixel, bottom);
        if index == 0 {
            // A small alternating texture can have a flat wide profile.
            spread = (a * a + b * b + c * c + d * d) * 0.25;
        } else {
            let slope = f32::max(
                shared_slope(frame, image, pixel, left, right),
                shared_slope(frame, image, pixel, top, bottom),
            );
            let gradient = contrast_gate(slope, 2.0_f32 / 255.0_f32, 6.0_f32 / 255.0_f32);
            let detail = 1.0 - contrast_gate(spread, 2.0_f32 / 255.0_f32, 3.8_f32 / 255.0_f32);
            let residual = (a * a + b * b + c * c + d * d) * 0.25;
            let agreement =
                1.0 - contrast_gate(residual, 4.0_f32 / 255.0_f32, 10.0_f32 / 255.0_f32);
            // A local exposure difference keeps its sign away from the
            // center. Isolated contrast changes must retain their focus vote.
            let offset = tone(frame, pixel) - tone(image, pixel);
            let vertical =
                (tone(frame, top) - tone(image, top)) + (tone(frame, bottom) - tone(image, bottom));
            let horizontal =
                (tone(frame, left) - tone(image, left)) + (tone(frame, right) - tone(image, right));
            let same = 0.5 * offset * vertical;
            let across = 0.5 * offset * horizontal;
            let persistent = contrast_gate(
                f32::min(same, across),
                2.0_f32 / 255.0_f32,
                5.0_f32 / 255.0_f32,
            );
            // A matching exposure shift on a steep flank can still change
            // the total enough to admit a later, unrelated observation.
            // Limit compensation to smooth fields in every direction.
            let worst = f32::max(f32::max(a, b), f32::max(c, d));
            let smooth =
                1.0 - contrast_gate(worst * worst, 6.0_f32 / 255.0_f32, 10.0_f32 / 255.0_f32);
            matched = smooth * detail * agreement * f32::max(gradient, reliable) * persistent;
            if matched > 0.0 {
                let mut reversed = 0.0_f32;
                if x >= 40 && x + 40 < width {
                    reversed = reversal(frame, image, totals, coverage, pixel, offset, 40);
                }
                if y >= 40 && y + 40 < height {
                    let check = reversal(frame, image, totals, coverage, pixel, offset, 40 * width);
                    reversed = f32::max(reversed, check);
                }
                matched *= 1.0 - contrast_gate(reversed, 1.0_f32 / 255.0_f32, 4.0_f32 / 255.0_f32);
            }
        }
    }
    matched
}

/// A displaced contour can coincide with the backdrop at one pixel.
/// Test the center and the limits of the same footprint that supplied
/// the texture vote. Ignore sites with no previous observation.
#[cube(expand_only)]
pub(super) fn same_surface(
    frame: &Tensor<f32>,
    image: &Tensor<f32>,
    totals: &Tensor<f32>,
    coverage: &ComptimeOption<Box<[u32]>>,
    pixel: usize,
    width: usize,
    height: usize,
) -> f32 {
    let x = pixel % width;
    let y = pixel / width;
    let mut delta = endpoints(frame, image, pixel);
    for axis in 0_usize..2 {
        let stride = if axis == 0 { 1_usize } else { width };
        let pos = if axis == 0 { x } else { y };
        let length = if axis == 0 { width } else { height };
        let before = pixel - stride * usize::min(pos, 32);
        let after = pixel + stride * usize::min(length - 1 - pos, 32);
        if covered(coverage, before) && totals[before] > 0.0 {
            delta = f32::max(delta, endpoints(frame, image, before));
        }
        if covered(coverage, after) && totals[after] > 0.0 {
            delta = f32::max(delta, endpoints(frame, image, after));
        }
    }
    1.0 - contrast_gate(delta * delta, 20.0_f32 / 255.0_f32, 40.0_f32 / 255.0_f32)
}

/// Require matching colors on both sides before considering motion.
/// The entire profile must be covered by both observations.
#[cube(expand_only)]
fn endpoints(frame: &Tensor<f32>, image: &Tensor<f32>, site: usize) -> f32 {
    let mut error = 0.0_f32;
    #[unroll]
    for channel in 0_usize..3 {
        let address = 3 * site + channel;
        error = f32::max(
            error,
            (signal(frame, address) - signal(image, address)).abs(),
        );
    }
    error
}

/// A broad defocus skirt can have a steep flank. Require a compact
/// transition around the strongest derivative, away from the probe ends.
#[cube(expand_only)]
fn compact(source: &Tensor<f32>, start: usize, stride: usize, peak: usize, span: f32) -> bool {
    if peak >= 3 && peak <= 16 {
        let before = tone(source, start + (peak - 3) * stride);
        let after = tone(source, start + (peak + 2) * stride);
        (after - before).abs() >= 0.90 * span
    } else {
        false
    }
}

/// Compare single, monotone, high-contrast transitions. Multiple ridges,
/// different plateaus, or a diffuse observation leave the original vote intact.
/// Equal sharpness keeps the established contour throughout the overlap.
#[cube(expand_only)]
fn contour(
    frame: &Tensor<f32>,
    image: &Tensor<f32>,
    totals: &Tensor<f32>,
    coverage: &ComptimeOption<Box<[u32]>>,
    pixel: usize,
    stride: usize,
    weight: f32,
) -> f32 {
    let start = pixel - 9 * stride;
    let end = pixel + 9 * stride;
    let valid = covered(coverage, start)
        && covered(coverage, end)
        && totals[start] > 0.0
        && totals[end] > 0.0;
    let mut result = weight;
    if valid && endpoints(frame, image, start) <= 0.025 && endpoints(frame, image, end) <= 0.025 {
        let mut a = tone(frame, start);
        let mut b = tone(image, start);
        let span_a = (tone(frame, end) - a).abs();
        let span_b = (tone(image, end) - b).abs();
        if f32::min(span_a, span_b) >= 0.20 {
            let mut complete = true.runtime();
            let mut travel_a = 0.0_f32;
            let mut travel_b = 0.0_f32;
            let mut peak_a = 0.0_f32;
            let mut peak_b = 0.0_f32;
            let mut site_a = 0_usize;
            let mut site_b = 0_usize;
            for step in 1_usize..19 {
                let site = start + stride * step;
                if !covered(coverage, site) || totals[site] == 0.0 {
                    complete = false;
                }
                let next_a = tone(frame, site);
                let next_b = tone(image, site);
                let da = (next_a - a).abs();
                let db = (next_b - b).abs();
                travel_a += da;
                travel_b += db;
                if da > peak_a {
                    peak_a = da;
                    site_a = step;
                }
                if db > peak_b {
                    peak_b = db;
                    site_b = step;
                }
                a = next_a;
                b = next_b;
            }
            let displacement = usize::max(site_a, site_b) - usize::min(site_a, site_b);
            let single = travel_a <= 1.05 * span_a && travel_b <= 1.05 * span_b;
            let sharp = peak_a >= 0.30 * span_a && peak_b >= 0.30 * span_b;
            if complete
                && single
                && sharp
                && displacement >= 2
                && displacement <= 5
                && compact(frame, start, stride, site_a, span_a)
                && compact(image, start, stride, site_b, span_b)
            {
                result = if peak_a > 1.10 * peak_b {
                    // Limit the advantage to ten stops, and only supply
                    // enough to leave at most 1/256 of the old contour
                    // when the incoming observation already dominates.
                    f32::max(weight, f32::min(weight * 1024.0, totals[pixel] * 255.0))
                } else {
                    0.0_f32
                };
            }
        }
    }
    result
}

/// Interpolate the contribution, not the raw weight. Mixing the raw
/// weights would leave the largest contextual votes in charge of the tone.
#[cube(launch, expand_only)]
pub(super) fn reconcile(
    frame: &Tensor<f32>,
    image: &Tensor<f32>,
    totals: &Tensor<f32>,
    weights: &mut Tensor<f32>,
    coverage: ComptimeOption<Box<[u32]>>,
    width: usize,
    height: usize,
    count: u32,
) {
    let pixel = ABSOLUTE_POS;
    if pixel >= weights.len() {
        terminate!();
    }
    let previous = totals[pixel];
    let weight = weights[pixel];
    if previous == 0.0 || weight == 0.0 {
        terminate!();
    }
    let delta = endpoints(frame, image, pixel);
    if delta > 0.0 {
        let x = pixel % width;
        let y = pixel / width;
        let mut candidate = weight;
        if x >= 9 && x + 9 < width {
            candidate = contour(frame, image, totals, &coverage, pixel, 1, weight);
        }
        if candidate == weight && y >= 9 && y + 9 < height {
            candidate = contour(frame, image, totals, &coverage, pixel, width, weight);
        }
        if candidate != weight {
            weights[pixel] = candidate;
            terminate!();
        }
    }
    let floor = 5.0_f32 / 255.0_f32;
    let sixth = floor * floor * floor * floor * floor * floor;
    // Require support from both observations. Otherwise a stack of
    // weak defocus ramps could undo the preference for a clear surface.
    let relative = f32::min(weight, previous / f32::cast_from(count)) / (sixth * sixth);
    let reliable = f32::clamp((relative - 0.25) / 0.5, 0.0_f32, 1.0_f32);
    if relative > 0.003 && delta > 0.0 && delta < 18.0_f32 / 255.0_f32 {
        let confidence = backdrop(
            frame, image, totals, &coverage, pixel, width, height, reliable,
        );
        let range = 1.0 - contrast_gate(delta * delta, 10.0_f32 / 255.0_f32, 18.0_f32 / 255.0_f32);
        // A few code values in a shadow can be the entire subject.
        let level = f32::min(tone(frame, pixel).abs(), tone(image, pixel).abs());
        let visible = contrast_gate(level * level, 24.0_f32 / 255.0_f32, 56.0_f32 / 255.0_f32);
        let blend = 0.8 * confidence * range * visible;
        if blend > 0.0 {
            let fraction = weight / (previous + weight);
            let equal = 1.0 / (1.0 + f32::cast_from(count));
            let target = fraction + blend * (equal - fraction);
            let adjusted = previous * target / f32::max(f32::EPSILON, 1.0 - target);
            let average = previous / f32::cast_from(count);
            weights[pixel] = f32::clamp(
                adjusted,
                f32::min(weight, average),
                f32::max(weight, average),
            );
        }
    }
}
