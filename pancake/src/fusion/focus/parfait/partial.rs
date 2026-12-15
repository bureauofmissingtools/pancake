//! Weak evidence for aligned contours when even the best source is soft.

use cubecl::prelude::*;

use super::{background_variation, contrast_gate};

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
        square
            * square
            * concentration
            * contrast_gate(outer, 7.0_f32 / 255.0_f32, 24.0_f32 / 255.0_f32)
    }
}

/// Extend the strongest nearby seed with a separable Gaussian taper (sigma 6).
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
        let start = pixel - pixel % run;
        let end = start + run;
        let mut before = true;
        let mut after = true;
        for offset in 1_usize..19 {
            let step = offset * stride;
            let distance = f32::cast_from(offset);
            let taper = f32::exp(-distance * distance / 72.0);
            if before && pixel >= start + step {
                let value = input[pixel - step];
                before = value >= 0.0;
                best = f32::max(best, value * taper);
            }
            if after && pixel + step < end {
                let value = input[pixel + step];
                after = value >= 0.0;
                best = f32::max(best, value * taper);
            }
        }
    }
    output[pixel] = best;
}
