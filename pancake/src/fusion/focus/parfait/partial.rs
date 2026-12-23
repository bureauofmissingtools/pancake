//! Evidence for contours and repeated texture when even the best source is soft.

use cubecl::prelude::*;

use super::texture::tone;
use super::{background_variation, coarse_variation, contrast_gate, covered};

/// Signed strength of three successive changes in alternating directions.
/// A monotone edge, a single bright line or an isolated hot pixel cannot qualify.
#[cube(expand_only)]
fn oscillation(
    frame: &Tensor<f32>,
    coverage: &ComptimeOption<Box<[u32]>>,
    center: usize,
    offset: usize,
) -> f32 {
    let a = center - 3 * offset;
    let b = center - offset;
    let c = center + offset;
    let d = center + 3 * offset;
    if covered(coverage, a) && covered(coverage, b) && covered(coverage, c) && covered(coverage, d)
    {
        let left = tone(frame, b) - tone(frame, a);
        let middle = tone(frame, b) - tone(frame, c);
        let right = tone(frame, d) - tone(frame, c);
        // Discard a weak ripple paired with an unrelated, much larger
        // step. The three differences must agree in sign and be within
        // a factor of four in amplitude.
        let low = f32::min(middle, f32::min(left, right));
        let high = f32::max(middle, f32::max(left, right));
        if low > 0.25 * high {
            low
        } else if high < 0.25 * low {
            high
        } else {
            0.0_f32
        }
    } else {
        0.0_f32
    }
}

/// Require the same polarity on three separated profiles. Isolated
/// extrema and inconsistent texture across the three lines cannot qualify.
#[cube(expand_only)]
fn agreement(
    frame: &Tensor<f32>,
    coverage: &ComptimeOption<Box<[u32]>>,
    pixel: usize,
    step: usize,
    across: usize,
) -> f32 {
    let center = oscillation(frame, coverage, pixel, step);
    let mut strength = 0.0_f32;
    if center.abs() > 3.0_f32 / 255.0_f32 {
        let a = oscillation(frame, coverage, pixel - across, step);
        let b = oscillation(frame, coverage, pixel + across, step);
        strength = f32::min(a * b, f32::min(a * center, b * center));
    }
    strength
}

/// Interleave two series of probes starting at 3 and 4 pixels to
/// avoid missing patterns whose period coincides with the sample spacing.
/// Transverse gaps grow more slowly so angled ridges still agree.
#[cube(expand_only)]
fn soft_texture(
    frame: &Tensor<f32>,
    coverage: &ComptimeOption<Box<[u32]>>,
    pixel: usize,
    width: usize,
    height: usize,
) -> f32 {
    let x = pixel % width;
    let y = pixel / width;
    let mut best = 0.0_f32;
    for level in 0_usize..7 {
        let step = (3_usize + level % 2) << (level / 2);
        let gap = usize::min(3, step / 3);
        if x >= 3 * step && x + 3 * step < width && y >= gap && y + gap < height {
            best = f32::max(best, agreement(frame, coverage, pixel, step, gap * width));
        }
        if y >= 3 * step && y + 3 * step < height && x >= gap && x + gap < width {
            best = f32::max(best, agreement(frame, coverage, pixel, step * width, gap));
        }
    }
    let mut confidence = contrast_gate(best, 3.0_f32 / 255.0_f32, 24.0_f32 / 255.0_f32);
    if confidence > 0.0 {
        // Repeating silhouettes can produce the same brightness profile.
        // Downweight matches that also cross a sustained change of hue
        // before spreading support to the surrounding patch.
        let chroma = coarse_variation(frame, coverage, pixel, width, height, 64, true, false);
        confidence *= 1.0 - contrast_gate(chroma, 5.0_f32 / 255.0_f32, 12.0_f32 / 255.0_f32);
    }
    // Reserve [0, 1] for individual soft edges. Above that range, require
    // at least 1/256 full-strength support at each averaging pass.
    256.0 * confidence
}

/// Measure how much of the two-sided transition fits in the central quarter.
/// A linear ramp has energy ratio 1/16. Require surrounding contrast as well
/// so that noise on a nearly uniform patch cannot win by a large ratio.
#[cube(expand_only)]
pub(super) fn seed(
    frame: &Tensor<f32>,
    coverage: &ComptimeOption<Box<[u32]>>,
    pixel: usize,
    width: usize,
    height: usize,
    trusted: f32,
    wide: f32,
) -> f32 {
    if trusted > 0.01 {
        // Do not carry a soft edge across a resolved boundary.
        -1.0_f32
    } else {
        let (_, _, inner) = background_variation(frame, coverage, pixel, width, height, 4);
        let (_, _, outer) = background_variation(frame, coverage, pixel, width, height, 16);
        let ratio = inner / (wide + 0.025_f32 * 0.025_f32);
        let concentration = f32::clamp((ratio - 0.06) / 0.32, 0.0_f32, 1.0_f32);
        let square = concentration * concentration;
        let edge = square
            * square
            * concentration
            * contrast_gate(outer, 7.0_f32 / 255.0_f32, 24.0_f32 / 255.0_f32);
        f32::max(edge, soft_texture(frame, coverage, pixel, width, height))
    }
}

/// Preserve the strongest edge with a separable Gaussian taper (sigma 6).
/// Average the excess over a unit edge separately. A single stray pattern
/// match should not lend its full strength to a whole patch.
/// Negative sentinels stop each scan at a coverage hole or a sharp boundary.
/// Each run covers one row (stride 1) or the entire raster (stride width).
/// A maximum keeps a wide skirt from winning just because it has more pixels.
#[cube(launch, expand_only)]
pub(super) fn spread(input: &Tensor<f32>, output: &mut Tensor<f32>, run: usize, stride: usize) {
    let pixel = ABSOLUTE_POS;
    if pixel >= input.len() {
        terminate!();
    }
    let mut best = input[pixel];
    if best >= 0.0 {
        let mut sum = f32::max(best - 1.0, 0.0);
        best = f32::min(best, 1.0);
        let mut count = 1.0_f32;
        let start = pixel - pixel % run;
        let end = start + run;
        let mut before = true;
        let mut after = true;
        for offset in 1_usize..33 {
            let step = offset * stride;
            let distance = f32::cast_from(offset);
            let taper = if offset <= 18 {
                f32::exp(-distance * distance / 72.0)
            } else {
                0.0_f32
            };
            if before && pixel >= start + step {
                let value = input[pixel - step];
                before = value >= 0.0;
                best = f32::max(best, f32::min(value, 1.0) * taper);
                sum += f32::max(value - 1.0, 0.0);
                count += 1.0;
            }
            if after && pixel + step < end {
                let value = input[pixel + step];
                after = value >= 0.0;
                best = f32::max(best, f32::min(value, 1.0) * taper);
                sum += f32::max(value - 1.0, 0.0);
                count += 1.0;
            }
        }
        best = f32::max(best, sum / count);
    }
    output[pixel] = best;
}
