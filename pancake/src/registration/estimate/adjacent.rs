//! Reciprocal motion between consecutive focus planes.

use num_traits::ToPrimitive as _;

use super::{
    Affine, Coordinates, Extent, Model, Parameters, Thumbnail, change_extent, is_plausible,
    perspective, within_lattice,
};
use crate::registration::Transform;

impl Thumbnail {
    /// Estimate a bounded change in translation, roll and uniform magnification.
    /// Require independently initialized fits in both directions. A low residual
    /// near the optical axis alone says little about scale at the image edges.
    pub(crate) fn adjacent_motion(&self, source: &Self) -> Option<Transform> {
        if self.extent != source.extent
            || self.canvas != source.canvas
            || self.support.is_some()
            || source.support.is_some()
            || self.extent.width.min(self.extent.height) < 64
        {
            return None;
        }
        let mut levels = Vec::new();
        let (mut fixed, mut moving) = (self, source);
        while fixed.extent.width.min(fixed.extent.height) >= 40 {
            let pair = (half(fixed)?, half(moving)?);
            levels.push(pair);
            let (left, right) = levels.last()?;
            fixed = left;
            moving = right;
        }
        let mut forward = Affine::IDENTITY;
        let mut reverse = Affine::IDENTITY;
        let mut extent = fixed.extent;
        for (left, right) in levels
            .iter()
            .rev()
            .map(|(a, b)| (a, b))
            .chain([(self, source)])
        {
            let size = left.extent;
            forward = refine(
                left,
                right,
                change_extent(forward, extent, size).ok()?,
                size == self.extent,
            )?;
            reverse = refine(
                right,
                left,
                change_extent(reverse, extent, size).ok()?,
                size == self.extent,
            )?;
            extent = size;
        }
        let coords = Coordinates::new(extent);
        if !is_plausible(forward, coords)
            || !is_plausible(reverse, coords)
            || !within_lattice(reverse.compose(forward).ok()?, extent, 0.012 * coords.span)
            || !perspective::agrees_across_frame(self, source, forward)
            || !perspective::agrees_across_frame(source, self, reverse)
        {
            return None;
        }
        // Average in the same coordinate system. Focus changes can bias
        // the intensity gradient in one direction more than in the other.
        let mut rows = forward.matrix();
        for (row, back) in rows.iter_mut().zip(reverse.inverse().ok()?.matrix()) {
            for (entry, other) in row.iter_mut().zip(back) {
                *entry = entry.midpoint(other);
            }
        }
        let mean = Affine::from_matrix(rows).ok()?;
        Some(change_extent(mean, extent, self.canvas).ok()?.into())
    }
}

/// Halve the already low-pass filtered proxy by averaging each group of four.
/// Both sides of the pair have the same grid, including on odd-sized inputs.
fn half(image: &Thumbnail) -> Option<Thumbnail> {
    let width = usize::from(image.extent.width);
    let extent = Extent::new(width / 2, usize::from(image.extent.height) / 2).ok()?;
    let mut pixels = Vec::with_capacity(extent.area().ok()?);
    let mut rows = image.pixels.chunks_exact(width);
    while let (Some(upper), Some(lower)) = (rows.next(), rows.next()) {
        for ([a, b], [c, d]) in upper
            .as_chunks::<2>()
            .0
            .iter()
            .zip(lower.as_chunks::<2>().0)
        {
            pixels.push((a + b + c + d) * 0.25);
        }
    }
    Some(Thumbnail {
        extent,
        canvas: image.canvas,
        pixels,
        support: None,
    })
}

/// Use a robust simultaneous fit for motion and exposure offset. Keeping the
/// rotation and zoom coupled prevents shear accumulating across a focus sweep.
fn refine(fixed: &Thumbnail, moving: &Thumbnail, seed: Affine, finest: bool) -> Option<Affine> {
    let coords = Coordinates::new(fixed.extent);
    let Parameters([mut dx, mut dy, mut zoom, mut roll, _, _]) =
        coords.parameters(Model::Affine, seed);
    let mut bias = 0.0;
    let placement = |dx, dy, zoom, roll: f32| {
        coords
            .convert(Model::Affine, Parameters([dx, dy, zoom, roll, -roll, zoom]))
            .ok()
    };
    for _ in 0_u8..8 {
        let map = placement(dx, dy, zoom, roll)?;
        let update = step(fixed, moving, coords, map, bias, finest)?;
        let [tx, ty, scale, angle, offset, ..] = update.map(|v| v.to_f32().unwrap_or(f32::NAN));
        dx += tx;
        dy += ty;
        zoom += scale;
        roll += angle;
        bias += offset;
        if tx.hypot(ty) + scale.hypot(angle) < 0.01 {
            break;
        }
    }
    placement(dx, dy, zoom, roll)
}

/// Accumulate the five normal equations on a bounded grid. Downweight large
/// residuals from moving foreground details and changes in the focus plane.
fn step(
    fixed: &Thumbnail,
    moving: &Thumbnail,
    coords: Coordinates,
    map: Affine,
    bias: f32,
    finest: bool,
) -> Option<[f64; 8]> {
    let size = fixed.extent;
    let stride = usize::from((size.width.max(size.height) / 160).max(1));
    let mut matrix = [[0.0_f64; 9]; 8];
    let mut count = 0_usize;
    for y in (2..size.height.checked_sub(2)?)
        .step_by(stride)
        .map(f32::from)
    {
        for x in (2..size.width.checked_sub(2)?)
            .step_by(stride)
            .map(f32::from)
        {
            let [u, v] = map.point(x, y);
            let Some((sample, [gx, gy])) = gradient(moving, u, v) else {
                continue;
            };
            let error = fixed.sample(x, y)? - sample - bias;
            let horizontal = (x - coords.x) / coords.span;
            let vertical = (y - coords.y) / coords.span;
            let expansion = gx.mul_add(horizontal, gy * vertical);
            let rotation = gx.mul_add(vertical, -gy * horizontal);
            let row = [gx, gy, expansion, rotation, 1.0].map(f64::from);
            // At the finest level, favor sharp edges over the broad defocused
            // image and tolerate the contrast change from a shift in focus.
            let (signal, cutoff) = if finest {
                (gx.hypot(gy) + 0.001, 0.2)
            } else {
                (1.0, 0.055)
            };
            let residual = f64::from(error / cutoff);
            let weight = f64::from(signal) / residual.mul_add(residual, 1.0);
            for (line, factor) in matrix.iter_mut().zip(row) {
                for (entry, column) in line.iter_mut().zip(row) {
                    *entry = (weight * factor).mul_add(column, *entry);
                }
                *line.last_mut()? = (weight * factor).mul_add(f64::from(error), *line.last()?);
            }
            count = count.saturating_add(1);
        }
    }
    if count < 64 {
        return None;
    }
    perspective::solve_matrix(matrix, 5)
}

/// Centered spatial derivatives evaluated at the current subpixel location.
fn gradient(image: &Thumbnail, x: f32, y: f32) -> Option<(f32, [f32; 2])> {
    let dx = (image.sample(x + 1.0, y)? - image.sample(x - 1.0, y)?) * 0.5;
    let dy = (image.sample(x, y + 1.0)? - image.sample(x, y - 1.0)?) * 0.5;
    Some((image.sample(x, y)?, [dx, dy]))
}

#[cfg(test)]
mod tests {
    //! Exercise the fit without depending on an image codec or a particular device.

    use super::Thumbnail;

    /// Recover rotation and focus breathing even as a small foreground detail moves.
    /// # Errors
    /// Returns invalid test geometry or a missed camera displacement.
    #[test]
    fn adjacent_motion_preserves_the_shared_background() -> Result<(), String> {
        use crate::registration::Affine;
        let motion = Affine::from_matrix([[1.009, -0.028, 13.1], [0.028, 1.009, -11.8]])?;
        let inverse = motion.inverse()?;
        let texture = |x: f32, y: f32| {
            let wide = 0.14_f32.mul_add(y.mul_add(0.06, x * 0.091).sin(), 0.49);
            let rows = 0.12_f32.mul_add(x.mul_add(-0.03, y * 0.113).cos(), wide);
            let grain = 0.11_f32.mul_add(y.mul_add(0.17, x * 0.23).cos(), rows);
            0.09_f32.mul_add(x.mul_add(-0.28, y * 0.21).sin(), grain)
        };
        let size = [257, 193];
        let fixed = Thumbnail::from_test_luma(size, |x, y| texture(f32::from(x), f32::from(y)))?;
        let moving = Thumbnail::from_test_luma(size, |x, y| {
            let [u, v] = inverse.point(f32::from(x), f32::from(y));
            if (85..114).contains(&x) && (46..108).contains(&y) {
                0.92
            } else {
                texture(u, v) + 0.015
            }
        })?;
        let fit = fixed.adjacent_motion(&moving).ok_or("No adjacent fit.")?;
        for [x, y] in [[0.0, 0.0], [240.0, 20.0], [200.0, 180.0]] {
            let [a, b] = motion.point(x, y);
            let [u, v] = fit.point(x, y).ok_or("Missing point.")?;
            if (a - u).hypot(b - v) > 0.35 {
                return Err(format!("Wrong camera motion: {fit:?}"));
            }
        }
        Ok(())
    }

    /// Repetition along a single axis and a blank exposure cannot establish a camera map.
    /// # Errors
    /// Returns invalid test images or an unobservable fit.
    #[test]
    fn adjacent_motion_requires_observable_structure() -> Result<(), String> {
        let size = [224, 192];
        let blank = Thumbnail::from_test_luma(size, |_, _| 0.3)?;
        let bars = |shift: f32| {
            Thumbnail::from_test_luma(size, |x, _| {
                0.17_f32.mul_add((0.31 * (f32::from(x) - shift)).cos(), 0.5)
            })
        };
        let fixed = bars(0.0)?;
        if fixed.adjacent_motion(&blank).is_some() || fixed.adjacent_motion(&bars(3.0)?).is_some() {
            return Err("An unconstrained axis was accepted.".to_owned());
        }
        Ok(())
    }
}
