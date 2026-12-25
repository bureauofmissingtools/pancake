//! Selective transfer of resolved features in registered, linear-light images.

use super::{Pixel, luminance, mix, transfer_detail};
use crate::retouch::Mode;

/// Signed center contrast and energy of the same paired taps in both images.
#[derive(Default)]
struct Contrast {
    /// Mean center minus neighbor luminance in the current result.
    base: f32,
    /// Mean center minus neighbor luminance in the source.
    source: f32,
    /// Mean square contrast in the result.
    base_power: f32,
    /// Mean square contrast in the source.
    source_power: f32,
    /// Mean product, used to reject opposing or displaced edges.
    agreement: f32,
    /// Largest absolute source difference, for isolated-pixel rejection.
    peak: f32,
}

/// Opposite pairs of [stack, source] luminances, one pair per direction.
/// Missing coverage on either side excludes the pair to avoid false edges.
type Ring = [Option<[[f32; 2]; 2]>; 4];

/// Share registered samples between focus detection and detail transfer.
/// # Errors
/// Propagates source read and profile conversion errors.
fn ring(
    step: f32,
    read: &mut impl FnMut([f32; 2]) -> Result<Option<[f32; 2]>, String>,
) -> Result<Ring, String> {
    let mut pairs = [None; 4];
    let directions = [[step, 0.0], [0.0, step], [step, step], [step, -step]];
    for (pair, [x, y]) in pairs.iter_mut().zip(directions) {
        *pair = read([x, y])?.zip(read([-x, -y])?).map(Into::into);
    }
    Ok(pairs)
}

/// Compare only complete pairs to avoid interpreting a slope as a feature.
fn contrast(center: [f32; 2], pairs: &Ring) -> Contrast {
    let mut out = Contrast::default();
    let mut count = 0.0_f32;
    for &[a, b] in pairs.iter().flatten() {
        for [base, source] in [a, b] {
            let u = center[0] - base;
            let v = center[1] - source;
            out.base += u;
            out.source += v;
            out.base_power = u.mul_add(u, out.base_power);
            out.source_power = v.mul_add(v, out.source_power);
            out.agreement = u.mul_add(v, out.agreement);
            out.peak = out.peak.max(v.abs());
            count += 1.0;
        }
    }
    if count > 0.0 {
        out.base /= count;
        out.source /= count;
        out.base_power /= count;
        out.source_power /= count;
        out.agreement /= count;
    }
    out
}

impl Contrast {
    /// Admit only a stronger feature with matching polarity. Weak or uncertain
    /// improvements fade in rather than producing a hard boundary in the mask.
    fn confidence(&self, center: [f32; 2], noise: f32) -> f32 {
        // A brighter exposure scales differences without resolving more detail.
        // Compare contrast relative to the brighter of center and surround too.
        let level =
            |value: f32, difference: f32| value.abs().max((value - difference).abs()).max(noise);
        let base_level = level(center[0], self.base);
        let source_level = level(center[1], self.source);
        let gain = self.source.abs() - self.base.abs();
        if gain <= noise
            || self.source.abs() * base_level <= 1.02 * self.base.abs() * source_level
            || self.source_power <= self.base_power
            || self.base * self.source < 0.0
        {
            return 0.0;
        }
        if self.base_power > noise * noise
            && self.agreement < 0.5 * (self.base_power * self.source_power).sqrt()
        {
            return 0.0;
        }
        let amount = ((gain - noise) / 0.4_f32.mul_add(self.source.abs(), noise)).clamp(0.0, 1.0);
        amount * amount * 2.0_f32.mul_add(-amount, 3.0)
    }
}

/// Judge the edge as a whole, so the center of a narrow feature and its
/// dark margins can follow the source even where center contrast cancels.
fn edge_weight(center: [f32; 2], noise: f32, inner: &Ring, outer: &Ring) -> f32 {
    let mut peak = [0.0_f32; 2];
    let mut level = center.map(f32::abs);
    let mut power = [0.0_f32; 2];
    let mut agreement = 0.0;
    let mut span = 0.0_f32;
    for (near, far) in inner.iter().zip(outer) {
        let (&Some([inner_left, inner_right]), &Some([outer_left, outer_right])) = (near, far)
        else {
            continue;
        };
        let mut low = center[1];
        let mut high = center[1];
        for (left, right) in [
            (outer_left, inner_left),
            (inner_left, center),
            (center, inner_right),
            (inner_right, outer_right),
        ] {
            low = low.min(left[1]).min(right[1]);
            high = high.max(left[1]).max(right[1]);
            let u = left[0] - right[0];
            let v = left[1] - right[1];
            peak[0] = peak[0].max(u.abs());
            peak[1] = peak[1].max(v.abs());
            level[0] = level[0].max(left[0].abs()).max(right[0].abs());
            level[1] = level[1].max(left[1].abs()).max(right[1].abs());
            power[0] = u.mul_add(u, power[0]);
            power[1] = v.mul_add(v, power[1]);
            agreement = u.mul_add(v, agreement);
        }
        span = span.max(high - low);
    }
    // A shifted edge has poor gradient agreement. A pure exposure increase
    // raises peak and level together. Neither is evidence of better focus.
    if peak[1] <= peak[0] + noise
        || peak[1] * level[0].max(noise) <= 1.02 * peak[0] * level[1]
        || (power[0] > noise * noise && agreement < 0.65 * (power[0] * power[1]).sqrt())
    {
        return 0.0;
    }
    // A focused boundary concentrates most of its contrast in a single
    // step. Fade out distributed changes such as a defocused foreground.
    let sharpness = ((peak[1] / span - 0.6) / 0.2).clamp(0.0, 1.0);
    let gain = ((peak[1] - peak[0] - noise) / 0.15_f32.mul_add(peak[1], noise)).clamp(0.0, 1.0);
    sharpness * gain
}

/// Use one-pixel evidence to protect existing detail, and wider support for
/// local shading and registration. The usual Texture limits still bound RGB
/// and brightness, including on repeated passes.
/// # Errors
/// Propagates source read and profile conversion errors.
pub(super) fn selective(
    current: Pixel,
    donor: Pixel,
    radius: u16,
    mut read: impl FnMut([f32; 2]) -> Result<Option<[f32; 2]>, String>,
) -> Result<Pixel, String> {
    let center = [luminance(current), luminance(donor)];
    let noise = 0.01_f32.mul_add(center[0].abs().max(center[1].abs()), 0.0005);
    let inner = ring(1.0, &mut read)?;
    let fine = contrast(center, &inner);
    // Exclude isolated hot pixels before extending support to either side.
    if fine.source_power > 0.88 * fine.peak * fine.peak {
        return Ok(current);
    }
    let outer = ring(2.0, &mut read)?;
    // A flat center belongs to a thin ridge only if opposite taps bound it
    // on both sides. A single nearby boundary could be a blurred foreground.
    if fine.peak <= noise
        && !outer.iter().flatten().any(|[left, right]| {
            let a = center[1] - left[1];
            let b = center[1] - right[1];
            a * b > 0.0 && a.abs().min(b.abs()) > noise
        })
    {
        return Ok(current);
    }
    let edge = if radius > 1 {
        edge_weight(center, noise, &inner, &outer)
    } else {
        0.0
    };
    if edge >= 1.0 {
        return Ok(donor);
    }
    let focused = mix(current, donor, edge);
    let confidence = fine.confidence(center, noise);
    if confidence <= 0.0 {
        return Ok(focused);
    }
    let wide = if radius > 2 {
        contrast(center, &ring(f32::from(radius), &mut read)?)
    } else {
        contrast(center, &outer)
    };
    if wide.base.abs() > noise
        && (wide.base * wide.source < 0.0 || wide.base.abs() > wide.source.abs() + noise)
    {
        return Ok(focused);
    }
    let change = fine.source - fine.base;
    let broad = wide.source - wide.base;
    // A periodic pattern can have zero contrast at exactly the wider spacing.
    let shift = if radius > 1 && broad * change > 0.0 {
        change.midpoint(broad)
    } else {
        change
    };
    let shading = center[1] - center[0] - shift;
    let recovered = transfer_detail(current, donor, [shading; 3], Mode::Detail);
    Ok(mix(mix(current, recovered, confidence), donor, edge))
}
