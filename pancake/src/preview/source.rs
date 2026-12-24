//! A single oriented decode serving every display request for one original.

#[cfg(not(target_family = "wasm"))]
use std::path::Path;

use super::{Pixels, Quality, Raster, Target, dimensions, native_dimensions};
use crate::image_io::{self, DisplayCodes, RgbImage};

/// Display-only originals, independent of computation and export.
#[derive(Debug)]
pub struct Source {
    /// Original oriented resolution.
    native: [u32; 2],
    /// Decoded data retained only for the duration of the requests.
    data: Data,
}

/// Retain eight-bit source codes even with an embedded profile.
#[derive(Debug)]
enum Data {
    /// Original eight-bit codes.
    Codes(DisplayCodes),
    /// Other formats including floating-point and sixteen-bit inputs.
    Full(Box<RgbImage>),
}

impl Source {
    /// Open an original with the standard decoder limits, orientation and color profile.
    /// # Errors
    /// Returns a file or image decoding failure.
    #[cfg(not(target_family = "wasm"))]
    pub fn open(path: &Path) -> Result<Self, String> {
        let codes = image_io::display_codes(path)
            .map_err(|error| format!("could not decode input {}: {error}", path.display()))?;
        Self::decode(codes, || image_io::decode(path))
    }

    /// Open only compact originals that fit an additional reader's scratch limits.
    /// Unsupported formats and oversized files stay on the normal queue.
    /// # Errors
    /// Returns a file error, a rejected pixel count or a decoding failure.
    #[cfg(not(target_family = "wasm"))]
    pub fn open_compact(
        path: &Path,
        max_bytes: u64,
        max_pixels: usize,
    ) -> Result<Option<Self>, String> {
        Ok(image_io::bounded_codes(path, max_bytes, max_pixels)?.map(Self::compact))
    }

    /// Keep the oriented dimensions with the original codes.
    fn compact(codes: DisplayCodes) -> Self {
        Self {
            native: [codes.rgb.width(), codes.rgb.height()],
            data: Data::Codes(codes),
        }
    }

    /// Decode an in-memory original with the same viewer rules as the desktop.
    /// # Errors
    /// Returns a byte, shape, or image decoding failure.
    pub fn from_bytes(name: &str, bytes: Vec<u8>) -> Result<Self, String> {
        let codes = image_io::display_codes_bytes(name, &bytes)
            .map_err(|error| format!("could not decode input {name}: {error}"))?;
        Self::decode(codes, || image_io::decode_bytes(name, bytes))
    }

    /// Invoke the full precision fallback only for formats without compact samples.
    /// # Errors
    /// Returns a decoding or image dimension failure.
    fn decode(
        codes: Option<DisplayCodes>,
        fallback: impl FnOnce() -> Result<RgbImage, String>,
    ) -> Result<Self, String> {
        if let Some(codes) = codes {
            return Ok(Self::compact(codes));
        }
        let frame = fallback()?;
        Ok(Self {
            native: native_dimensions(&frame)?,
            data: Data::Full(Box::new(frame)),
        })
    }

    /// Return the upright dimensions before any display sampling.
    #[must_use]
    pub const fn dimensions(&self) -> [u32; 2] {
        self.native
    }

    /// Build a tile or full photograph from the same immutable decode.
    /// # Errors
    /// Returns a color conversion, allocation or raster failure.
    pub fn sample(&self, quality: Quality) -> Result<Raster, String> {
        let [w, h] = self.native;
        self.render([0, 0, w, h], quality.target(self.native)?)
    }

    /// Filter a visible source rectangle to its physical extent, never enlarging it.
    /// # Errors
    /// Returns an invalid region, color conversion or allocation failure.
    pub fn region(
        &self,
        [x, y, w, h]: [u32; 4],
        [width, height]: [u32; 2],
    ) -> Result<Raster, String> {
        let [columns, rows] = self.native;
        if [w, h, width, height].contains(&0)
            || x.checked_add(w).is_none_or(|end| end > columns)
            || y.checked_add(h).is_none_or(|end| end > rows)
        {
            return Err("Source detail exceeds the photograph or has no pixels.".into());
        }
        self.render(
            [x, y, w, h],
            Target::Filter(dimensions([width.min(w), height.min(h)])?),
        )
    }

    /// Sample from checked native coordinates without copying the crop.
    /// # Errors
    /// Returns invalid display geometry, color or allocation errors.
    fn render(&self, [x, y, w, h]: [u32; 4], target: Target) -> Result<Raster, String> {
        let [stride, _] = dimensions(self.native)?;
        let origin = dimensions([x, y])?;
        let size = dimensions([w, h])?;
        match &self.data {
            Data::Codes(codes) => Pixels {
                data: codes.rgb.as_raw().as_chunks::<3>().0,
                stride,
                origin,
                size,
            }
            .render(target, codes.profile.as_deref()),
            Data::Full(frame) => Pixels {
                data: frame.samples().as_chunks::<3>().0,
                stride,
                origin,
                size,
            }
            .render(target, frame.icc_profile()),
        }
    }
}
