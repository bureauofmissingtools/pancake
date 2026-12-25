//! Display samples shared by the desktop and browser workspaces.

#[cfg(not(target_family = "wasm"))]
use std::path::Path;

use crate::image_io::RgbImage;

mod resize;
mod source;
#[cfg(not(target_family = "wasm"))]
mod strips;
pub use source::Source;

/// The raster resolutions used for source and result inspection.
#[derive(Clone, Copy, Debug)]
pub enum Quality {
    /// Small raster for the filmstrip.
    Thumbnail,
    /// Detailed raster for the viewer.
    Viewer,
    /// A raster covering both physical viewport axes, bounded by the original.
    Viewport([u32; 2]),
    /// A fitted photograph, excluding any matte around it.
    Fit([u32; 2]),
}

/// An opaque RGBA display raster, independent of the full-precision export.
#[derive(Debug)]
pub struct Raster {
    /// Sampled display width and height.
    pub size: [usize; 2],
    /// Display code values in the renderer's RGB space.
    pub pixels: Vec<[u8; 4]>,
}

impl Raster {
    /// Read a file at viewer quality while retaining its original oriented dimensions.
    /// JPEG display can use the decoder's byte samples directly. Computation
    /// and export still use the original full-precision decoder.
    /// # Errors
    /// Returns a source decode, dimension, or display allocation error.
    #[cfg(not(target_family = "wasm"))]
    pub fn source(path: &Path, viewport: [u32; 2]) -> Result<(Self, [u32; 2]), String> {
        let source = Source::open(path)?;
        Ok((
            source.sample(Quality::Viewport(viewport))?,
            source.dimensions(),
        ))
    }

    /// Quantize a shared full-precision image using the same display sampler as originals.
    /// # Errors
    /// Returns a display transform, raster or allocation error.
    pub fn sample(image: &RgbImage, quality: Quality) -> Result<Self, String> {
        let native = native_dimensions(image)?;
        let pixels = Pixels {
            data: image.samples().as_chunks::<3>().0,
            stride: image.width(),
            origin: [0, 0],
            size: [image.width(), image.height()],
        };
        pixels.render(quality.target(native)?, image.icc_profile())
    }

    /// Transfer identical display samples to the browser as a lossless PNG.
    /// # Errors
    /// Returns invalid dimensions or a PNG encoding error.
    pub fn png(&self) -> Result<Vec<u8>, String> {
        let [width, height] = self.size;
        let mut bytes = Vec::new();
        let mut encoder = png::Encoder::new(
            &mut bytes,
            u32::try_from(width).map_err(|error| error.to_string())?,
            u32::try_from(height).map_err(|error| error.to_string())?,
        );
        encoder.set_color(png::ColorType::Rgba);
        let mut writer = encoder.write_header().map_err(|error| error.to_string())?;
        writer
            .write_image_data(self.pixels.as_flattened())
            .map_err(|error| error.to_string())?;
        writer.finish().map_err(|error| error.to_string())?;
        Ok(bytes)
    }
}

/// A checked display request, using either the tile grid or triangle filtering.
#[derive(Clone, Copy)]
enum Target {
    /// Integer sample stride for filmstrip tiles and legacy viewer requests.
    Stride(usize),
    /// Exact physical output dimensions.
    Filter([usize; 2]),
}

impl Quality {
    /// Resolve display dimensions once, before choosing a pixel representation.
    /// # Errors
    /// Returns an empty viewport or unrepresentable output.
    fn target(self, native: [u32; 2]) -> Result<Target, String> {
        let limit = match self {
            Self::Thumbnail => 160,
            Self::Viewer => 2048,
            Self::Viewport(view) => {
                return Ok(Target::Filter(dimensions(fit_viewport(native, view)?)?));
            }
            Self::Fit(view) => {
                let size = fit_size(native, view);
                if size.contains(&0) {
                    return Err("A fitted preview requires a nonempty viewport.".into());
                }
                return Ok(Target::Filter(dimensions(size)?));
            }
        };
        let [width, height] = dimensions(native)?;
        Ok(Target::Stride(width.max(height).div_ceil(limit).max(1)))
    }
}

/// Display dimensions of the fitted photograph, rounded outward to physical pixels.
/// An empty photograph or pane has no visible area.
#[must_use]
pub fn fit_size([width, height]: [u32; 2], [columns, rows]: [u32; 2]) -> [u32; 2] {
    if [width, height, columns, rows].contains(&0) {
        return [0, 0];
    }
    let axis = |length: u32, bound: u32, other: u32, other_bound: u32| {
        let projection = u64::from(length)
            .saturating_mul(u64::from(other_bound))
            .div_ceil(u64::from(other));
        length
            .min(bound)
            .min(u32::try_from(projection).unwrap_or(u32::MAX))
    };
    [
        axis(width, columns, height, rows),
        axis(height, rows, width, columns),
    ]
}

/// Encoded channels enter the color transform in normalized floating point.
trait Channel: Copy + Sync + Into<f32> {
    /// Multiplier for values filtered directly in their source encoding.
    const SCALE: f32;

    /// Copy untagged bytes without a round trip through the float representation.
    fn direct(_pixel: [Self; 3]) -> Option<[u8; 4]> {
        None
    }

    /// Normalize one encoded channel without allocating a floating-point image.
    fn normalized(self) -> f32;
}

impl Channel for f32 {
    const SCALE: Self = 255.0;

    fn normalized(self) -> f32 {
        self
    }
}

#[cfg(not(target_family = "wasm"))]
impl Channel for u16 {
    const SCALE: f32 = 255.0;

    fn normalized(self) -> f32 {
        f32::from(self) / f32::from(Self::MAX)
    }
}

impl Channel for u8 {
    const SCALE: f32 = 1.0;

    fn direct([r, g, b]: [Self; 3]) -> Option<[u8; 4]> {
        Some([r, g, b, 255])
    }

    fn normalized(self) -> f32 {
        f32::from(self) / 255.0
    }
}

/// A rectangular view into the original oriented RGB plane.
#[derive(Clone, Copy)]
struct Pixels<'a, T> {
    /// Interleaved RGB triples in the original encoding.
    data: &'a [[T; 3]],
    /// Original width, including pixels outside the visible region.
    stride: usize,
    /// First visible source column and row.
    origin: [usize; 2],
    /// Width and height of the visible region.
    size: [usize; 2],
}

impl<T: Channel> Pixels<'_, T> {
    /// Borrow one checked row of the visible source.
    /// # Errors
    /// Returns invalid raster geometry.
    fn row(&self, index: usize) -> Result<&[[T; 3]], String> {
        let [x, y] = self.origin;
        let [width, _] = self.size;
        let start = y
            .saturating_add(index)
            .saturating_mul(self.stride)
            .saturating_add(x);
        self.data
            .get(start..start.saturating_add(width))
            .ok_or_else(|| "Invalid source preview row.".to_owned())
    }

    /// Filter or sample the requested region before quantizing to display code values.
    /// # Errors
    /// Returns invalid color, geometry or display buffer errors.
    fn render(self, target: Target, profile: Option<&[u8]>) -> Result<Raster, String> {
        let transform = crate::color::display_transform(profile)?;
        let display = transform.as_deref();
        let step = match target {
            Target::Stride(step) => step,
            Target::Filter(size) if size != self.size => {
                return resize::sample(self, size, display);
            }
            Target::Filter(_) => 1,
        };
        let [width, height] = self.size;
        let size = [width.div_ceil(step), height.div_ceil(step)];
        let [columns, rows] = size;
        let count = columns.checked_mul(rows).ok_or("Preview is too large.")?;
        let mut pixels = Vec::new();
        pixels
            .try_reserve_exact(count)
            .map_err(|error| error.to_string())?;
        for index in (0..height).step_by(step) {
            for &pixel in self.row(index)?.iter().step_by(step) {
                if display.is_none()
                    && let Some(direct) = T::direct(pixel)
                {
                    pixels.push(direct);
                    continue;
                }
                let [r, g, b] =
                    crate::color::display_sample(display, pixel.map(Channel::normalized))?;
                pixels.push([channel(r)?, channel(g)?, channel(b)?, 255]);
            }
        }
        Ok(Raster { size, pixels })
    }
}

/// Preserve aspect ratio while covering both display axes without enlarging the source.
/// # Errors
/// Returns image or display dimensions that cannot be represented.
pub fn viewport_size(image: &RgbImage, viewport: [u32; 2]) -> Result<[u32; 2], String> {
    fit_viewport(native_dimensions(image)?, viewport)
}

/// Read the original dimensions using the viewer's numeric representation.
/// # Errors
/// Returns an unrepresentable axis.
fn native_dimensions(image: &RgbImage) -> Result<[u32; 2], String> {
    Ok([
        u32::try_from(image.width()).map_err(|error| error.to_string())?,
        u32::try_from(image.height()).map_err(|error| error.to_string())?,
    ])
}

/// Convert display dimensions into checked buffer dimensions.
/// # Errors
/// Returns an unrepresentable axis.
fn dimensions([width, height]: [u32; 2]) -> Result<[usize; 2], String> {
    Ok([
        usize::try_from(width).map_err(|error| error.to_string())?,
        usize::try_from(height).map_err(|error| error.to_string())?,
    ])
}

/// Resize either decoded representation to cover both physical viewport axes.
/// # Errors
/// Returns an unrepresentable aspect-preserving dimension.
fn fit_viewport(
    [width, height]: [u32; 2],
    [view_width, view_height]: [u32; 2],
) -> Result<[u32; 2], String> {
    let min_width = view_width.clamp(1, width);
    let min_height = view_height.clamp(1, height);
    let aspect = |axis: u32, required: u32, other: u32| {
        u32::try_from(
            u64::from(axis)
                .saturating_mul(u64::from(required))
                .div_ceil(u64::from(other)),
        )
        .map_err(|error| error.to_string())
    };
    Ok([
        min_width.max(aspect(width, min_height, height)?),
        min_height.max(aspect(height, min_width, width)?),
    ])
}

/// Convert a sample using the desktop preview's rounding rule.
/// # Errors
/// Returns an invalid display sample.
#[expect(
    clippy::as_conversions,
    reason = "The finite result has been clamped to byte channels"
)]
#[expect(
    clippy::cast_possible_truncation,
    reason = "The result has already been rounded"
)]
#[expect(
    clippy::cast_sign_loss,
    reason = "The result has been clamped to a nonnegative range"
)]
fn channel(sample: f32) -> Result<u8, String> {
    let sample = sample.clamp(0.0, 1.0).mul_add(255.0, 0.5).floor();
    if !sample.is_finite() {
        return Err("Preview received a nonfinite color component.".into());
    }
    Ok(sample as u8)
}

#[cfg(test)]
mod tests {
    use image::{ImageBuffer, Rgb, imageops::FilterType};

    use super::{Quality, Raster, RgbImage, viewport_size};

    /// Tagged float previews retain distinct dark tones below one source byte.
    /// # Errors
    /// Returns an invalid color profile, raster, or display code.
    #[test]
    fn tagged_preview_converts_before_rounding() -> Result<(), String> {
        let mut image = RgbImage::new(6, 2, [0.001, 0.002, 0.003].repeat(12))?;
        let profile = crate::color::linear_srgb()
            .encode()
            .map_err(|error| error.to_string())?;
        image.set_icc_profile(Some(profile));
        for quality in [
            Quality::Thumbnail,
            Quality::Viewer,
            Quality::Viewport([6, 2]),
            Quality::Viewport([3, 1]),
        ] {
            let raster = Raster::sample(&image, quality)?;
            if raster.pixels.iter().any(|pixel| {
                pixel
                    .iter()
                    .zip([3_u8, 7, 10, 255])
                    .any(|(&code, expected)| code.abs_diff(expected) > 1)
            }) {
                return Err(format!(
                    "The dark tones were quantized before conversion at {quality:?}."
                ));
            }
        }
        Ok(())
    }

    /// Native filtering retains the reference triangle weights, including odd and narrow axes.
    /// # Errors
    /// Returns a fixture, sample shape, or display pixel mismatch.
    #[test]
    fn viewport_filter_matches_triangle_reference() -> Result<(), String> {
        let tones = [
            0.0_f32, 0.17, 1.0, 0.04, 0.97, 0.42, 0.7, 0.38, 0.5, 0.57, 0.21,
        ];
        for [width, height] in [[53_u32, 73], [11, 5], [1, 45], [63, 1]] {
            let width_usize = usize::try_from(width).map_err(|error| error.to_string())?;
            let height_usize = usize::try_from(height).map_err(|error| error.to_string())?;
            let count = width_usize.saturating_mul(height_usize).saturating_mul(3);
            let image = RgbImage::new(
                width_usize,
                height_usize,
                tones.into_iter().cycle().take(count).collect(),
            )?;
            let input = ImageBuffer::<Rgb<f32>, _>::from_raw(width, height, image.samples())
                .ok_or("Invalid reference raster.")?;
            for extent in [[1, 1], [11, 13], [32, 23], [1200, 1000]] {
                let [columns, rows] = viewport_size(&image, extent)?;
                let reference =
                    image::imageops::resize(&input, columns, rows, FilterType::Triangle);
                let reference_image = RgbImage::new(
                    usize::try_from(columns).map_err(|error| error.to_string())?,
                    usize::try_from(rows).map_err(|error| error.to_string())?,
                    reference.into_raw(),
                )?;
                let reference = Raster::sample(&reference_image, Quality::Viewer)?;
                let actual = Raster::sample(&image, Quality::Viewport(extent))?;
                if actual.size != reference.size
                    || actual
                        .pixels
                        .iter()
                        .zip(&reference.pixels)
                        .any(|(actual, expected)| {
                            actual
                                .iter()
                                .zip(expected)
                                .any(|(&a, &b)| a.abs_diff(b) > 1)
                        })
                {
                    return Err(format!(
                        "Triangle samples differ for {width}×{height} at {extent:?}."
                    ));
                }
            }
        }
        Ok(())
    }

    /// A wide source keeps the same pixels and dimensions after PNG transport.
    /// # Errors
    /// Returns a raster allocation, codec, or sample parity failure.
    #[test]
    fn preview_transport_preserves_native_samples() -> Result<(), String> {
        let width = 2050;
        let rgba = [[1.0, 0.0, 0.0], [0.0, 0.0, 1.0]];
        let image = RgbImage::new(
            width,
            2,
            rgba.into_iter().cycle().take(4100).flatten().collect(),
        )?;
        let raster = Raster::sample(&image, Quality::Viewer)?;
        if raster.size != [1025, 1] {
            return Err("Preview did not use an integer source stride.".into());
        }
        if raster.pixels.iter().any(|pixel| *pixel != [255, 0, 0, 255]) {
            return Err("Preview did not preserve the sampled columns.".into());
        }
        let png = raster.png()?;
        let decoded = crate::image_io::decode_bytes("preview.png", png)?;
        if [decoded.width(), decoded.height()] != raster.size {
            return Err("Preview transport changed the display dimensions.".into());
        }
        if decoded
            .samples()
            .as_chunks::<3>()
            .0
            .iter()
            .any(|&[r, g, b]| r <= 0.99 || g >= 0.01 || b >= 0.01)
        {
            return Err("Preview transport changed the display colors.".into());
        }
        Ok(())
    }
}

#[cfg(all(test, not(target_family = "wasm")))]
mod source_tests;
