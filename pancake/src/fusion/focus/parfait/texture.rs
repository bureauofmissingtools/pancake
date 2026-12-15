//! Independent local support for detail competing with a nearby silhouette.

use cubecl::prelude::*;

use super::{contrast_gate, covered, signal};

/// Use the same bounded luma for every sample in an oscillation.
#[cube(expand_only)]
pub(super) fn tone(source: &Tensor<f32>, site: usize) -> f32 {
    let start = 3 * site;
    0.299 * signal(source, start)
        + 0.587 * signal(source, start + 1)
        + 0.114 * signal(source, start + 2)
}

/// Count only repeated reversals on both sides. A step, a single line,
/// a monotone defocus ramp and an incomplete stencil cannot qualify.
#[cube(expand_only)]
fn repetition(
    source: &Tensor<f32>,
    coverage: &ComptimeOption<Box<[u32]>>,
    pixel: usize,
    step: usize,
) -> f32 {
    let a = pixel - 2 * step;
    let b = pixel - step;
    let c = pixel + step;
    let d = pixel + 2 * step;
    if covered(coverage, a) && covered(coverage, b) && covered(coverage, c) && covered(coverage, d)
    {
        let center = tone(source, pixel);
        let left = tone(source, b);
        let right = tone(source, c);
        let near = (center - left) * (center - right);
        let far = f32::min(
            (tone(source, a) - left) * (center - left),
            (tone(source, d) - right) * (center - right),
        );
        let repeat_error = f32::max(
            (left - right).abs(),
            f32::max(
                (tone(source, a) - center).abs(),
                (tone(source, d) - center).abs(),
            ),
        );
        f32::min(near, far) - 36.0 * repeat_error * repeat_error
    } else {
        0.0_f32
    }
}

/// Increase the direct vote only on independently resolved texture. Do not
/// add to the context map, which would also carry this vote into the gap.
#[cube(expand_only)]
pub(super) fn support(
    source: &Tensor<f32>,
    coverage: &ComptimeOption<Box<[u32]>>,
    pixel: usize,
    width: usize,
    height: usize,
) -> f32 {
    let x = pixel % width;
    let y = pixel / width;
    let mut best = 0.0_f32;
    for step in 1_usize..4 {
        if x >= 2 * step && x + 2 * step < width {
            best = f32::max(best, repetition(source, coverage, pixel, step));
        }
        if y >= 2 * step && y + 2 * step < height {
            best = f32::max(best, repetition(source, coverage, pixel, step * width));
        }
    }
    contrast_gate(best, 12.0_f32 / 255.0_f32, 32.0_f32 / 255.0_f32)
}
