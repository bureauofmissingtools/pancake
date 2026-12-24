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

/// Compare opposite taps together. A slope must not turn into an edge when a
/// tap would lie beyond the crop or the source's registered coverage.
/// # Errors
/// Propagates source read and profile conversion errors.
fn contrast(
    center: [f32; 2],
    step: f32,
    read: &mut impl FnMut([f32; 2]) -> Result<Option<[f32; 2]>, String>,
) -> Result<Contrast, String> {
    let mut out = Contrast::default();
    let mut count = 0.0_f32;
    for [x, y] in [[step, 0.0], [0.0, step], [step, step], [step, -step]] {
        let (Some(a), Some(b)) = (read([x, y])?, read([-x, -y])?) else {
            continue;
        };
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
    Ok(out)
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
            || self.source_power > 0.88 * self.peak * self.peak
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
    let fine = contrast(center, 1.0, &mut read)?;
    let confidence = fine.confidence(center, noise);
    if confidence <= 0.0 {
        return Ok(current);
    }
    let wide = contrast(center, f32::from(radius.max(2)), &mut read)?;
    if wide.base.abs() > noise
        && (wide.base * wide.source < 0.0 || wide.base.abs() > wide.source.abs() + noise)
    {
        return Ok(current);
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
    Ok(mix(current, recovered, confidence))
}
