//! Reference color compositor and cropped preview sampling.

mod detail;

use crate::preview::Raster;
use std::collections::VecDeque;
use std::sync::{Arc, Mutex};

use moxcms::TransformF32Executor;
use num_traits::ToPrimitive as _;

use super::{
    Asset, Document, Donor, Encoding, Mode, Repair, Settings, Tone, axes, intersection, mask, real,
};
use crate::color::{converter, linear_srgb, resolve};
use crate::image_io::RgbImage;
use crate::registration::Bounds;

/// Color in either the asset encoding or the renderer's declared linear RGB.
type Pixel = [f32; 3];

/// Requested display or diagnostic on the same canvas as the edit.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum View {
    /// Composite all committed repairs.
    Result,
    /// Show the automatic stack before the repairs.
    Original,
    /// Show one registered donor, transparent where its coverage is absent.
    Donor(Donor),
    /// Compare the result with an aligned donor.
    Difference(Donor),
    /// Inspect a donor with the current local repair offset.
    Aligned {
        /// The immutable source whose position is being refined.
        donor: Donor,
        /// The exact sampling settings of the prospective patch.
        settings: Settings,
        /// Show the difference against the edited result.
        difference: bool,
    },
    /// Show a binary mask of the donor's actual coverage.
    Coverage(Donor),
    /// Show an aligned donor on the left side of a vertical wipe.
    Wipe(Donor, usize),
    /// Inspect local texture strength of a donor.
    Sharpness(Donor),
    /// Estimated relative focus depth of the automatic stack.
    AutomaticDepth,
}

/// One correctly placed raster returned to the client.
#[derive(Debug)]
pub struct Region {
    /// Its first-frame placement and dimensions.
    pub bounds: Bounds,
    /// Full-precision RGB in the output encoding.
    pub image: RgbImage,
}

/// Bounded color decoder and encoder for one asset.
enum Color {
    /// Default piecewise sRGB transfer, extended outside SDR.
    Srgb,
    /// Identity transfer for scene-linear input.
    Linear,
    /// Profile-aware conversion to and from linear sRGB.
    Icc {
        /// Source RGB to linear sRGB.
        decode: Arc<TransformF32Executor>,
        /// Linear sRGB to the source RGB encoding.
        encode: Arc<TransformF32Executor>,
    },
}

impl Color {
    /// Build transform state once per participating asset, not per pixel.
    ///
    /// # Errors
    /// Rejects malformed, unsupported, or oversized profile data.
    fn new(asset: &Asset) -> Result<Self, String> {
        let Some(embedded) = asset.data.profile() else {
            return Ok(match asset.encoding {
                Encoding::Linear => Self::Linear,
                Encoding::Encoded => Self::Srgb,
            });
        };
        let profile = resolve(Some(embedded), false)?;
        let linear = linear_srgb();
        let decode = converter(&profile, &linear)?;
        let encode = converter(&linear, &profile)?;
        Ok(Self::Icc { decode, encode })
    }

    /// Convert an asset pixel to linear RGB.
    ///
    /// # Errors
    /// Returns a profile transform error.
    fn linear(&self, rgb: Pixel) -> Result<Pixel, String> {
        match self {
            Self::Srgb => Ok(rgb.map(decode_srgb)),
            Self::Linear => Ok(rgb),
            Self::Icc { decode, .. } => transform(decode.as_ref(), rgb),
        }
    }

    /// Convert a linear pixel back to its document encoding.
    ///
    /// # Errors
    /// Returns a profile transform error.
    fn encode(&self, rgb: Pixel) -> Result<Pixel, String> {
        match self {
            Self::Srgb => Ok(rgb.map(encode_srgb)),
            Self::Linear => Ok(rgb),
            Self::Icc { encode, .. } => transform(encode.as_ref(), rgb),
        }
    }
}

/// Use a checked profile conversion for the full RGB sample.
///
/// # Errors
/// Returns an ICC transform error.
fn transform(converter: &TransformF32Executor, rgb: Pixel) -> Result<Pixel, String> {
    let mut output = [0.0; 3];
    converter
        .transform(&rgb, &mut output)
        .map_err(|error| error.to_string())?;
    Ok(output)
}

/// Decode a tagged or assumed sRGB sample while allowing negative float values.
fn decode_srgb(value: f32) -> f32 {
    if value <= 0.04045 {
        value / 12.92
    } else {
        ((value + 0.055) / 1.055).powf(2.4)
    }
}

/// Encode a linear sRGB sample without flattening extended values.
fn encode_srgb(value: f32) -> f32 {
    if value <= 0.003_130_8 {
        value * 12.92
    } else {
        value.powf(1.0 / 2.4).mul_add(1.055, -0.055)
    }
}

/// One contiguous work tile with a true reference-space origin.
struct Tile {
    /// Reference rectangle represented by the temporary raster.
    bounds: Bounds,
    /// RGB samples in the original document encoding.
    pixels: Vec<Pixel>,
}

impl Tile {
    /// Borrow a raster sample in checked coordinate space.
    fn at(&self, x: usize, y: usize) -> Option<Pixel> {
        index(self.bounds, x, y)
            .and_then(|offset| self.pixels.get(offset))
            .copied()
    }

    /// Apply a fully validated set of changes to distinct positions.
    ///
    /// # Errors
    /// Rejects inconsistent pixel addresses.
    fn change(&mut self, changes: Vec<(usize, Pixel)>) -> Result<(), String> {
        for (offset, pixel) in changes {
            *self
                .pixels
                .get_mut(offset)
                .ok_or("Retouch tile address is invalid.")? = pixel;
        }
        Ok(())
    }
}

impl Document {
    /// Composite a full-resolution image of the currently selected revision.
    ///
    /// # Errors
    /// Returns malformed source data, profile, or allocation errors.
    pub fn render(&self) -> Result<RgbImage, String> {
        self.render_region(self.crop, View::Result)
            .map(|region| region.image)
    }

    /// Composite or inspect a region in first-frame coordinates.
    ///
    /// # Errors
    /// Rejects invalid or uncovered bounds, unavailable donors or unsupported profiles.
    pub fn render_region(&self, bounds: Bounds, view: View) -> Result<Region, String> {
        self.render_with_progress(bounds, view, |_, _| true)
    }

    /// Render in cancellable bands without changing sample or color conversion order.
    /// # Errors
    /// Returns a rendering failure or cancellation before the next band.
    pub(super) fn render_with_progress(
        &self,
        bounds: Bounds,
        view: View,
        mut progress: impl FnMut(u32, u32) -> bool,
    ) -> Result<Region, String> {
        if intersection(self.crop, bounds) != Some(bounds) {
            return Err("The requested region lies outside the retained stack.".into());
        }
        if view == View::AutomaticDepth {
            let depth = self.depth_raster(bounds, [bounds.width(), bounds.height()])?;
            let samples = depth
                .pixels
                .into_iter()
                .flat_map(|[r, g, b, _]| [r, g, b].map(|v| f32::from(v) / 255.0))
                .collect();
            return Ok(Region {
                bounds,
                image: RgbImage::new(bounds.width(), bounds.height(), samples)?,
            });
        }
        let mut bands = Bands::new(self, bounds, view)?;
        while let Some((done, total)) = bands.advance()? {
            if !progress(done, total) {
                return Err("Export cancelled.".into());
            }
        }
        bands.finish()
    }

    /// Fetch an exact aligned pixel for the eyedropper and donor scoring.
    ///
    /// # Errors
    /// Rejects a missing donor.
    pub fn donor_sample(&self, donor: Donor, [x, y]: [f32; 2]) -> Result<Option<Pixel>, String> {
        donor_color(self.asset(donor)?, [x, y])
    }

    /// Return the last visible repair at a point, with its recorded donor and coverage.
    #[must_use]
    pub fn repair_at(&self, x: usize, y: usize) -> Option<(&str, Donor, u16)> {
        self.repairs().into_iter().rev().find_map(|repair| {
            let coverage =
                mask::coverage(mask::alpha(repair.mask.at(x, y)) * mask::alpha(repair.strength));
            let asset = self.assets.get(repair.donor)?;
            let point = source_point(repair.settings, [real(x).ok()?, real(y).ok()?]);
            (coverage > 0
                && (matches!(repair.mode, Mode::Tone | Mode::Restore)
                    || donor_color(asset, point).ok().flatten().is_some()))
            .then_some((repair.name.as_str(), repair.donor, coverage))
        })
    }
}

/// A single frozen compositor shared by synchronous and cooperative export hosts.
pub(super) struct Bands<'a> {
    /// Immutable document that owns the source pixels.
    document: &'a Document,
    /// Color transforms and donor dependencies for the entire render.
    prepared: Preparation<'a>,
    /// Requested crop on the reference canvas.
    bounds: Bounds,
    /// Rows already composited in output order.
    rows: usize,
    /// Full precision storage consumed by the final encoder.
    samples: Vec<f32>,
}

impl<'a> Bands<'a> {
    /// Reserve output once and prepare the participating repairs.
    /// # Errors
    /// Returns insufficient space or unavailable source transforms.
    pub(super) fn new(document: &'a Document, bounds: Bounds, view: View) -> Result<Self, String> {
        let mut samples = Vec::new();
        let count = bounds
            .width()
            .saturating_mul(bounds.height())
            .saturating_mul(3);
        samples
            .try_reserve_exact(count)
            .map_err(|error| error.to_string())?;
        Ok(Self {
            document,
            prepared: Preparation::new(document, view)?,
            bounds,
            rows: 0,
            samples,
        })
    }

    /// Append one strip and report progress if more pixels remain.
    /// # Errors
    /// Returns a source, geometry or conversion failure.
    pub(super) fn advance(&mut self) -> Result<Option<(u32, u32)>, String> {
        let height = self.bounds.height().saturating_sub(self.rows).min(128);
        let band = Bounds::new(
            self.bounds.x(),
            self.bounds.y().saturating_add(self.rows),
            self.bounds.width(),
            height,
        )?;
        let tile = self.prepared.region(self.document, band)?;
        self.samples.extend(tile.pixels.into_iter().flatten());
        self.rows = self.rows.saturating_add(height);
        Ok((self.rows < self.bounds.height()).then_some((
            self.rows.to_u32().unwrap_or_default(),
            self.bounds.height().to_u32().unwrap_or_default(),
        )))
    }

    /// Restore the exact profile and metadata of the base image.
    /// # Errors
    /// Returns incomplete samples or an unavailable base.
    pub(super) fn finish(self) -> Result<Region, String> {
        let bounds = self.bounds;
        let mut image = RgbImage::new(bounds.width(), bounds.height(), self.samples)?;
        let base = self.document.base()?;
        image.set_icc_profile(base.icc_profile().map(<[u8]>::to_vec));
        image.metadata = base.metadata.clone();
        Ok(Region { bounds, image })
    }
}

/// Precompute profiles and support once per viewport or export.
struct Preparation<'a> {
    /// Display or edit view selected by the presenter.
    view: View,
    /// Output encoding used by the automatic stack and edited result.
    output: Color,
    /// Layers participating in this render, in order.
    repairs: Vec<PreparedRepair<'a>>,
    /// Donor needed by a comparison or diagnostic view.
    diagnostic: Option<(&'a Asset, Color)>,
}

impl<'a> Preparation<'a> {
    /// Resolve the render's repair sources and conversions before allocating pixels.
    ///
    /// # Errors
    /// Rejects malformed, unsupported, or oversized profile data.
    fn new(document: &'a Document, view: View) -> Result<Self, String> {
        let base = document.asset(0)?;
        let output = Color::new(base)?;
        let mut repairs = Vec::new();

        for repair in document.repairs() {
            let present = matches!(
                view,
                View::Result
                    | View::Difference(_)
                    | View::Wipe(_, _)
                    | View::Aligned {
                        difference: true,
                        ..
                    }
            );
            if present && repair.strength > 0 {
                let donor =
                    document.asset(if matches!(repair.mode, Mode::Restore | Mode::Tone) {
                        0
                    } else {
                        repair.donor
                    })?;
                let same_encoding =
                    donor.encoding == base.encoding && donor.data.profile() == base.data.profile();
                repairs.push(PreparedRepair {
                    repair,
                    support: repair.mask.active_bounds(),
                    donor,
                    same_encoding,
                    color: if same_encoding {
                        None
                    } else {
                        Some(Color::new(donor)?)
                    },
                });
            }
        }
        let diagnostic = match view {
            View::Donor(id)
            | View::Difference(id)
            | View::Coverage(id)
            | View::Wipe(id, _)
            | View::Sharpness(id)
            | View::Aligned { donor: id, .. } => {
                let asset = document.asset(id)?;
                Some((asset, Color::new(asset)?))
            }
            _ => None,
        };
        Ok(Self {
            view,
            output,
            repairs,
            diagnostic,
        })
    }

    /// Process one band with the dependencies required at its tile edges.
    ///
    /// # Errors
    /// Returns out-of-range tile geometry, allocation, or conversion errors.
    fn region(&self, document: &Document, region: Bounds) -> Result<Tile, String> {
        // Walk dependencies backwards. Only a later read can extend an earlier repair's support.
        let mut expanded = region;
        for item in self.repairs.iter().rev() {
            let distance = radius(item.repair);
            if distance > 0
                && item
                    .support
                    .is_some_and(|b| intersection(b, expanded).is_some())
            {
                expanded = expand(expanded, document.crop, distance)?;
            }
        }
        let base = document.asset(0)?;
        let (xs, ys) = axes(expanded);
        let mut pixels = Vec::new();
        pixels
            .try_reserve_exact(expanded.width().saturating_mul(expanded.height()))
            .map_err(|error| error.to_string())?;
        for y in ys {
            for x in xs.clone() {
                pixels.push(exact(base, document.crop, x, y)?);
            }
        }
        let mut tile = Tile {
            bounds: expanded,
            pixels,
        };
        for repair in &self.repairs {
            repair.apply(&self.output, &mut tile)?;
        }
        let mut pixels = Vec::new();
        pixels
            .try_reserve_exact(region.width().saturating_mul(region.height()))
            .map_err(|error| error.to_string())?;
        let (xs, ys) = axes(region);
        for y in ys {
            for x in xs.clone() {
                let current = tile.at(x, y).ok_or("Retouch output is missing a pixel.")?;
                pixels.push(self.display(current, x, y)?);
            }
        }
        Ok(Tile {
            bounds: region,
            pixels,
        })
    }

    /// Compose optional diagnostic display against the same retained crop.
    ///
    /// # Errors
    /// Returns an invalid repair, pixel coordinate, or profile transform.
    fn display(&self, current: Pixel, x: usize, y: usize) -> Result<Pixel, String> {
        let Some((asset, color)) = &self.diagnostic else {
            return Ok(current);
        };
        let point = [real(x)?, real(y)?];
        let point = if let View::Aligned { settings, .. } = self.view {
            source_point(settings, point)
        } else {
            point
        };
        let donor = donor_color(asset, point)?;
        if matches!(self.view, View::Coverage(_)) {
            return Ok([if donor.is_some() { 1.0 } else { 0.0 }; 3]);
        }
        if matches!(self.view, View::Wipe(_, divider) if x >= divider) {
            return Ok(current);
        }
        let Some(donor) = donor else {
            return Ok([0.0; 3]);
        };
        if matches!(self.view, View::Sharpness(_)) {
            let mean = donor_mean(asset, color, point, 2.0)?.unwrap_or(donor);
            return Ok([(luminance(color.linear(donor)?) - luminance(mean))
                .abs()
                .sqrt(); 3]);
        }
        let donor = self.output.encode(color.linear(donor)?)?;
        if matches!(
            self.view,
            View::Difference(_)
                | View::Aligned {
                    difference: true,
                    ..
                }
        ) {
            Ok([
                difference(current[0], donor[0]),
                difference(current[1], donor[1]),
                difference(current[2], donor[2]),
            ])
        } else {
            Ok(donor)
        }
    }
}

/// Prepare the source and destination transform for one editable repair.
struct PreparedRepair<'a> {
    /// Description and sparse coverage.
    repair: &'a Repair,
    /// Compute sparse support only once per draw.
    support: Option<Bounds>,
    /// Immutable aligned source.
    donor: &'a Asset,
    /// Whether opaque donor samples can be transferred exactly.
    same_encoding: bool,
    /// Conversion when the donor color space differs from the output.
    color: Option<Color>,
}

impl PreparedRepair<'_> {
    /// Resolve every covered pixel against the unchanged prefix of this repair.
    ///
    /// # Errors
    /// Returns geometry, sample, or profile errors.
    fn apply(&self, output: &Color, tile: &mut Tile) -> Result<(), String> {
        let Some(bounds) = self
            .support
            .and_then(|rect| intersection(tile.bounds, rect))
        else {
            return Ok(());
        };
        let (xs, ys) = axes(bounds);
        let mut changes = Vec::new();
        for y in ys {
            for x in xs.clone() {
                let coverage =
                    mask::alpha(self.repair.mask.at(x, y)) * mask::alpha(self.repair.strength);
                if coverage == 0.0 {
                    continue;
                }
                let position = index(tile.bounds, x, y).ok_or("Invalid repair position.")?;
                let original = tile.at(x, y).ok_or("Invalid repair pixel.")?;
                let point = [real(x)?, real(y)?];
                if let Some(rgb) = self.pixel(output, Some(tile), point, original, coverage)? {
                    changes.push((position, rgb));
                }
            }
        }
        tile.change(changes)
    }

    /// Compute a replacement pixel, or abstain for uncovered or protected data.
    ///
    /// # Errors
    /// Returns errors in the working-space color conversion.
    fn pixel(
        &self,
        output: &Color,
        tile: Option<&Tile>,
        point: [f32; 2],
        rgb: Pixel,
        coverage: f32,
    ) -> Result<Option<Pixel>, String> {
        let settings = self.repair.settings;
        let color_weight = protection(settings, rgb);
        if color_weight == 0.0 {
            return Ok(None);
        }
        let weight = coverage * color_weight;
        let mode = self.repair.mode;
        let source = if mode == Mode::Restore {
            point
        } else {
            source_point(settings, point)
        };
        let raw = if mode == Mode::Tone {
            Some(rgb)
        } else {
            donor_color(self.donor, source)?
        };
        let Some(raw) = raw else {
            return Ok(None);
        };
        // Matching source pixels need no transfer, including an ICC round trip.
        if self.same_encoding
            && raw.map(f32::to_bits) == rgb.map(f32::to_bits)
            && settings.tone == Tone::default()
        {
            return Ok(None);
        }
        if weight >= 1.0
            && self.same_encoding
            && settings.tone == Tone::default()
            && matches!(mode, Mode::Pixels | Mode::Clone | Mode::Restore)
        {
            return Ok(Some(raw));
        }
        let donor_color = self.color.as_ref().unwrap_or(output);
        let current = output.linear(rgb)?;
        let donor = donor_color.linear(raw)?;
        let mut replacement = match mode {
            Mode::Tone => current,
            Mode::Lighten if luminance(donor) <= luminance(current) => return Ok(None),
            Mode::Darken if luminance(donor) >= luminance(current) => return Ok(None),
            Mode::SelectiveDetail => {
                let tile = tile.ok_or("Missing detail neighborhood.")?;
                detail::selective(current, donor, settings.radius, |[dx, dy]| {
                    let tap = [point[0] + dx, point[1] + dy];
                    Ok(self
                        .paired_sample(tile, output, donor_color, tap)?
                        .map(|pair| pair.map(luminance)))
                })?
            }
            Mode::Detail | Mode::Seamless | Mode::Heal => {
                let Some(shading) = self.shading_difference(
                    tile.ok_or("Missing repair neighborhood.")?,
                    output,
                    donor_color,
                    point,
                )?
                else {
                    return Ok(None);
                };
                transfer_detail(current, donor, shading, mode)
            }
            Mode::Luminance => with_brightness(current, luminance(donor)),
            Mode::Color => with_brightness(donor, luminance(current)),
            _ => donor,
        };
        if settings.tone != Tone::default() && mode != Mode::Restore {
            replacement = tone(replacement, settings.tone);
        }
        if replacement.map(f32::to_bits) == current.map(f32::to_bits) {
            return Ok(None);
        }
        output.encode(mix(current, replacement, weight)).map(Some)
    }

    /// Read corresponding registered neighbors from the same pre-stroke
    /// composite and source. Missing or clipped samples supply no evidence.
    /// # Errors
    /// Returns a failed sample read or color conversion.
    fn paired_sample(
        &self,
        tile: &Tile,
        output: &Color,
        color: &Color,
        [x, y]: [f32; 2],
    ) -> Result<Option<[Pixel; 2]>, String> {
        let Some(target) = x
            .to_usize()
            .zip(y.to_usize())
            .and_then(|(x, y)| tile.at(x, y))
        else {
            return Ok(None);
        };
        let Some(source) = donor_color(self.donor, source_point(self.repair.settings, [x, y]))?
        else {
            return Ok(None);
        };
        if saturated(output, target) || saturated(color, source) {
            return Ok(None);
        }
        Ok(Some([output.linear(target)?, color.linear(source)?]))
    }

    /// Mean source minus input over the same covered, unsaturated taps. Sampling
    /// the two neighborhoods independently biases the match near crop edges.
    ///
    /// # Errors
    /// Returns a donor read or color conversion failure.
    fn shading_difference(
        &self,
        tile: &Tile,
        output: &Color,
        color: &Color,
        point: [f32; 2],
    ) -> Result<Option<Pixel>, String> {
        let settings = self.repair.settings;
        neighborhood_mean(point, f32::from(settings.radius), |[x, y]| {
            let Some([[tr, tg, tb], [r, g, b]]) =
                self.paired_sample(tile, output, color, [x, y])?
            else {
                return Ok(None);
            };
            Ok(Some([r - tr, g - tg, b - tb]))
        })
    }
}

/// Bounds expanded by the accumulated support, always clipped to the retained base.
///
/// # Errors
/// Rejects invalid or unaddressable expanded bounds.
fn expand(region: Bounds, clip: Bounds, radius: usize) -> Result<Bounds, String> {
    let (xs, ys) = axes(region);
    let (cx, cy) = axes(clip);
    let left = xs.start.saturating_sub(radius).max(cx.start);
    let top = ys.start.saturating_sub(radius).max(cy.start);
    let right = xs.end.saturating_add(radius).min(cx.end);
    let bottom = ys.end.saturating_add(radius).min(cy.end);
    Bounds::new(
        left,
        top,
        right.saturating_sub(left),
        bottom.saturating_sub(top),
    )
}

/// Neighborhood support for modes that read adjacent repair-input samples.
fn radius(repair: &Repair) -> usize {
    match repair.mode {
        Mode::SelectiveDetail => usize::from(repair.settings.radius.max(2)),
        Mode::Detail | Mode::Heal | Mode::Seamless => usize::from(repair.settings.radius),
        _ => 0,
    }
}

/// Return a row-major address within a retained rectangle.
fn index(bounds: Bounds, x: usize, y: usize) -> Option<usize> {
    let x = x.checked_sub(bounds.x())?;
    let y = y.checked_sub(bounds.y())?;
    if x >= bounds.width() || y >= bounds.height() {
        return None;
    }
    y.checked_mul(bounds.width())?.checked_add(x)
}

/// Read the base without resampling or doing an ICC round trip.
///
/// # Errors
/// Returns an inconsistent base sample offset.
fn exact(asset: &Asset, bounds: Bounds, x: usize, y: usize) -> Result<Pixel, String> {
    asset
        .data
        .pixel(index(bounds, x, y).ok_or("The original stack is missing a sample.")?)
}

/// Sample geometric donor coverage with no edge extension.
///
/// # Errors
/// Returns a failed storage read for a geometrically valid sample.
fn donor_color(asset: &Asset, point: [f32; 2]) -> Result<Option<Pixel>, String> {
    sample_donor(asset, point, |index| asset.data.pixel(index))
}

/// Apply the recorded registration using the caller's storage cache.
/// # Errors
/// Returns invalid addresses or a failed donor read.
fn sample_donor(
    asset: &Asset,
    point: [f32; 2],
    mut read: impl FnMut(usize) -> Result<Pixel, String>,
) -> Result<Option<Pixel>, String> {
    let [width, height] = asset.data.size();
    let mut fetch = |column: usize, row: usize| {
        let index = row
            .checked_mul(width)
            .and_then(|index| index.checked_add(column))
            .ok_or("Donor sample coordinates exceed address space.")?;
        read(index)
    };
    if asset.sampling == crate::registration::Resampling::Cubic {
        return crate::registration::sample_cubic(asset.map, point, [width, height], fetch);
    }
    let Some([x, y]) = asset.map.point(point[0], point[1]) else {
        return Ok(None);
    };
    let (Some((left, rx)), Some((top, ry))) = (taps(x, width), taps(y, height)) else {
        return Ok(None);
    };
    let upper_left = fetch(left, top)?;
    if rx == 0.0 && ry == 0.0 {
        return Ok(Some(upper_left));
    }
    let right = left.saturating_add(1).min(width.saturating_sub(1));
    let bottom = top.saturating_add(1).min(height.saturating_sub(1));
    let upper_right = fetch(right, top)?;
    let lower_left = fetch(left, bottom)?;
    let lower_right = fetch(right, bottom)?;
    Ok(Some(mix(
        mix(upper_left, upper_right, rx),
        mix(lower_left, lower_right, rx),
        ry,
    )))
}

/// Validate a fractional position and return the lower tap and blend fraction.
fn taps(position: f32, size: usize) -> Option<(usize, f32)> {
    let last = real(size.saturating_sub(1)).ok()?;
    if !(0.0..=last).contains(&position) {
        return None;
    }
    Some((position.floor().to_usize()?, position.fract()))
}

/// Offset or repeat the sampling coordinates without moving the destination mask.
fn source_point(settings: Settings, [x, y]: [f32; 2]) -> [f32; 2] {
    let [dx, dy] = settings.offset.map(mask::fixed);
    let shifted = [x + dx, y + dy];
    if let Some([left, top, width, height]) = settings.repeat
        && let [Ok(left), Ok(top), Ok(width), Ok(height)] = [left, top, width, height].map(real)
    {
        [
            reflect(shifted[0], left, width),
            reflect(shifted[1], top, height),
        ]
    } else {
        shifted
    }
}

/// Mirror a repeating swatch to keep boundary samples continuous.
fn reflect(value: f32, origin: f32, extent: f32) -> f32 {
    let span = (extent - 1.0).max(1.0);
    let phase = (value - origin).rem_euclid(span * 2.0);
    origin + (span - (phase - span).abs()).min(extent - 1.0)
}

/// Use a smooth threshold around a protection sample in document RGB.
fn protection(settings: Settings, rgb: Pixel) -> f32 {
    let Some(anchor) = settings.anchor_color else {
        return 1.0;
    };
    let delta = rgb
        .into_iter()
        .zip(anchor.map(mask::alpha))
        .map(|(actual, anchor)| (actual - anchor).abs())
        .fold(0.0_f32, f32::max);
    let limit = mask::alpha(settings.tolerance);
    let value = ((limit - delta) / limit.max(0.001)).clamp(0.0, 1.0);
    value * value * 2.0_f32.mul_add(-value, 3.0)
}

/// Luminance in the common linear RGB space.
fn luminance([r, g, b]: Pixel) -> f32 {
    r.mul_add(0.2126, g.mul_add(0.7152, b * 0.0722))
}

/// Shift brightness without clipping individual channels. Reduce chroma only
/// as much as needed to fit, retaining extended-range values already present.
fn with_brightness(pixel: Pixel, target: f32) -> Pixel {
    let light = luminance(pixel);
    let min = pixel.into_iter().fold(f32::INFINITY, f32::min);
    let max = pixel.into_iter().fold(f32::NEG_INFINITY, f32::max);
    let mut scale = 1.0_f32;
    if light > min {
        scale = scale.min((target - min.min(0.0)) / (light - min));
    }
    if max > light {
        scale = scale.min((max.max(1.0) - target) / (max - light));
    }
    let floor = min.min(0.0).min(target);
    let ceiling = max.max(1.0).max(target);
    pixel.map(|value| {
        (value - light)
            .mul_add(scale.max(0.0), target)
            .clamp(floor, ceiling)
    })
}

/// Bounded neighborhood probe for texture transfer and local shading.
fn neighbors([x, y]: [f32; 2], step: f32) -> [[f32; 2]; 9] {
    [
        [x, y],
        [x - step, y],
        [x + step, y],
        [x, y - step],
        [x, y + step],
        [x - step, y - step],
        [x + step, y - step],
        [x - step, y + step],
        [x + step, y + step],
    ]
}

/// Average covered donor samples in the common working space.
///
/// # Errors
/// Returns a color conversion failure.
fn donor_mean(
    asset: &Asset,
    color: &Color,
    point: [f32; 2],
    step: f32,
) -> Result<Option<Pixel>, String> {
    neighborhood_mean(point, step, |tap| {
        donor_color(asset, tap)?
            .filter(|&rgb| !saturated(color, rgb))
            .map(|rgb| color.linear(rgb))
            .transpose()
    })
}

/// Exclude clipped highlights from local shading estimates for encoded images.
fn saturated(color: &Color, rgb: Pixel) -> bool {
    !matches!(color, Color::Linear) && rgb.iter().any(|&value| value >= 0.998)
}

/// Average matching linear samples without allocating per pixel. A single
/// sample cannot establish local shading, so leave the pixel alone in that case.
///
/// # Errors
/// Propagates missing storage or invalid profile conversions.
fn neighborhood_mean(
    point: [f32; 2],
    step: f32,
    mut read: impl FnMut([f32; 2]) -> Result<Option<Pixel>, String>,
) -> Result<Option<Pixel>, String> {
    let mut totals = [0.0; 3];
    let mut count = 0.0;
    for tap in neighbors(point, step) {
        if let Some(sample) = read(tap)? {
            for (sum, value) in totals.iter_mut().zip(sample) {
                *sum += value;
            }
            count += 1.0;
        }
    }
    Ok((count >= 2.0).then(|| totals.map(|total| total / count)))
}

/// Replace existing detail with source detail, never add the two. Limit the
/// correction at edges where the estimated shading crosses a subject boundary.
fn transfer_detail(current: Pixel, donor: Pixel, shading: Pixel, mode: Mode) -> Pixel {
    let base = luminance(current);
    let source = luminance(donor);
    let low = base.min(source);
    let high = base.max(source);
    let shift = (source - luminance(shading)).clamp(low, high) - base;
    let channel = |a: f32, b: f32, difference: f32| {
        let value = if mode == Mode::Detail {
            a + shift
        } else {
            b - difference
        };
        value.clamp(a.min(b), a.max(b))
    };
    let result = [
        channel(current[0], donor[0], shading[0]),
        channel(current[1], donor[1], shading[1]),
        channel(current[2], donor[2], shading[2]),
    ];
    // Opposing channel changes can create a false brightness edge even when
    // each channel is bounded. Limit the correction along the same RGB line.
    let light = luminance(result);
    if light < low || light > high {
        return mix(
            current,
            result,
            ((source - base) / (light - base)).clamp(0.0, 1.0),
        );
    }
    result
}

/// Apply the editor's masked numeric tone controls.
fn tone(pixel: Pixel, settings: Tone) -> Pixel {
    let exposure = (f32::from(settings.exposure) / 100.0).exp2();
    let contrast = 1.0 + f32::from(settings.contrast) / 1000.0;
    let warmth = f32::from(settings.warmth) / 1_000.0;
    let tint = f32::from(settings.tint) / 1_000.0;
    let saturation = 1.0 + f32::from(settings.saturation) / 1_000.0;
    let bias = [warmth, tint, -warmth];
    let input = pixel.map(|value| value * exposure);
    let brightness = luminance(input);
    let pivot = brightness.clamp(0.0, 1.0);
    let shadows = (1.0 - pivot) * f32::from(settings.shadows) / 1_000.0;
    let highlights = pivot * f32::from(settings.highlights) / 1_000.0;
    let [r, g, b] = input;
    let channel = |value: f32, color: f32| {
        let saturated = (value - brightness).mul_add(saturation, brightness);
        let contrasted = (saturated - 0.18).mul_add(contrast, 0.18);
        (contrasted * (shadows + highlights).exp2()) * color.exp2()
    };
    [
        channel(r, bias[0]),
        channel(g, bias[1]),
        channel(b, bias[2]),
    ]
}

/// Feather between two RGB triplets in their declared space.
fn mix(a: Pixel, b: Pixel, alpha: f32) -> Pixel {
    [
        blend(a[0], b[0], alpha),
        blend(a[1], b[1], alpha),
        blend(a[2], b[2], alpha),
    ]
}

/// Preserve exact endpoints and avoid overflow for opposite-sign float samples.
fn blend(a: f32, b: f32, alpha: f32) -> f32 {
    if alpha == 0.0 {
        a
    } else if alpha >= 1.0 {
        b
    } else {
        (1.0 - alpha).mul_add(a, alpha * b)
    }
}

/// Absolute change visualized against black.
fn difference(a: f32, b: f32) -> f32 {
    (a - b).abs().clamp(0.0, 1.0)
}

impl Document {
    /// Sample the automatic depth grid for a correctly aligned image view.
    ///
    /// # Errors
    /// Returns missing depth or an invalid view region.
    fn depth_raster(&self, bounds: Bounds, size: [usize; 2]) -> Result<Raster, String> {
        let depth = self
            .depth
            .as_ref()
            .ok_or("No automatic depth estimate is available.")?;
        Ok(Raster {
            size,
            pixels: depth.preview_at(bounds, size)?,
        })
    }

    /// Sample the viewport while resolving only visible repair regions.
    ///
    /// # Errors
    /// Returns a geometry, conversion, or display allocation failure.
    pub(super) fn display_raster(
        &self,
        bounds: Bounds,
        view: View,
        viewport: [u32; 2],
        gain: f32,
    ) -> Result<Raster, String> {
        self.display_cached(bounds, view, viewport, gain, &DisplayCache::default())
    }

    /// Reuse the previous display grid, invalidating the union of removed and appended masks.
    /// # Errors
    /// Returns invalid raster geometry, conversion errors or an unavailable cache.
    pub(super) fn display_cached(
        &self,
        bounds: Bounds,
        view: View,
        viewport: [u32; 2],
        gain: f32,
        cache: &DisplayCache,
    ) -> Result<Raster, String> {
        if intersection(self.crop, bounds) != Some(bounds) {
            return Err("The preview extends outside the retained stack.".into());
        }
        let [columns, rows] =
            viewport.map(|axis| usize::try_from(axis).unwrap_or(1).clamp(1, 8192));
        let step = bounds
            .width()
            .div_ceil(columns)
            .max(bounds.height().div_ceil(rows))
            .max(1);
        let width = bounds.width().div_ceil(step);
        let height = bounds.height().div_ceil(step);
        if view == View::AutomaticDepth {
            return self.depth_raster(bounds, [width, height]);
        }
        let key = (bounds, step, view, gain.to_bits());
        let mut previous = cache.0.lock().map_err(|_| "Display cache unavailable.")?;
        if let Some(index) = previous.iter().position(|entry| entry.key == key)
            && index != 0
            && let Some(hit) = previous.remove(index)
        {
            previous.push_front(hit);
        }
        let matching = previous.front().filter(|entry| entry.key == key);
        let path = if view == View::Result {
            self.repair_path().into_iter().cloned().collect()
        } else {
            Vec::new()
        };
        let damage = if let Some(last) = matching {
            if view == View::Result {
                last.damage(&path)
            } else if matches!(
                view,
                View::Original
                    | View::Aligned {
                        difference: false,
                        ..
                    }
            ) {
                return Ok(Raster {
                    size: [width, height],
                    pixels: last.pixels.clone(),
                });
            } else {
                vec![bounds]
            }
        } else {
            vec![bounds]
        };
        let mut pixels = matching.map_or_else(
            || vec![[0; 4]; width.saturating_mul(height)],
            |entry| entry.pixels.clone(),
        );
        drop(previous);
        if damage.is_empty() {
            return Ok(Raster {
                size: [width, height],
                pixels,
            });
        }
        self.fill_grid(key, [width, height], &damage, &mut pixels)?;
        cache.remember(key, path, &pixels)?;
        Ok(Raster {
            size: [width, height],
            pixels,
        })
    }
}

impl Document {
    /// Refresh damaged tiles at the actual display sampling interval.
    /// # Errors
    /// Returns an unavailable page, invalid pixel address or conversion failure.
    fn fill_grid(
        &self,
        (bounds, step, view, gain): (Bounds, usize, View, u32),
        [width, height]: [usize; 2],
        damage: &[Bounds],
        pixels: &mut [[u8; 4]],
    ) -> Result<(), String> {
        let gain = f32::from_bits(gain);
        let prepared = Preparation::new(self, view)?;
        let base = self.asset(0)?;
        let display = if matches!(
            view,
            View::Result
                | View::Original
                | View::Donor(_)
                | View::Wipe(_, _)
                | View::Aligned {
                    difference: false,
                    ..
                }
        ) {
            crate::color::display_transform(base.data.profile())?
        } else {
            None
        };
        if let View::Aligned {
            settings,
            difference: false,
            ..
        } = view
            && let Some((asset, color)) = &prepared.diagnostic
        {
            return prepared.aligned_grid(
                (asset, color),
                (bounds, step, settings, gain),
                [width, height],
                display.as_deref(),
                pixels,
            );
        }
        // Stream consecutive rows from broad paged donors. Sparse edits use small tiles.
        let stripe = if prepared.diagnostic.is_some()
            || prepared.repairs.iter().any(|r| {
                r.support == Some(self.crop) && radius(r.repair) == 0 && r.repair.mode != Mode::Tone
            }) {
            1
        } else {
            64
        };
        let mut active = Vec::new();
        for y in (0..height).step_by(stripe) {
            for x in (0..width).step_by(64) {
                let px = bounds.x().saturating_add(x.saturating_mul(step));
                let py = bounds.y().saturating_add(y.saturating_mul(step));
                let view_width = width.saturating_sub(x).min(64);
                let view_height = height.saturating_sub(y).min(stripe);
                let span = |length: usize| {
                    length
                        .saturating_sub(1)
                        .saturating_mul(step)
                        .saturating_add(1)
                };
                let region = Bounds::new(px, py, span(view_width), span(view_height))?;
                if !damage
                    .iter()
                    .any(|&rect| intersection(rect, region).is_some())
                {
                    continue;
                }
                active.clear();
                active.extend(prepared.repairs.iter().filter(|item| {
                    item.support
                        .is_some_and(|rect| intersection(rect, region).is_some())
                }));
                let exact_tile = active
                    .iter()
                    .any(|item| radius(item.repair) > 0)
                    .then(|| prepared.region(self, region))
                    .transpose()?;
                for row in 0..view_height {
                    for column in 0..view_width {
                        let cx = px.saturating_add(column.saturating_mul(step));
                        let cy = py.saturating_add(row.saturating_mul(step));
                        let color = if let Some(tile) = &exact_tile {
                            tile.at(cx, cy)
                                .ok_or("The preview tile has a missing sample.")?
                        } else {
                            prepared.point(base, self.crop, &active, cx, cy)?
                        };
                        let index = y
                            .saturating_add(row)
                            .saturating_mul(width)
                            .saturating_add(x.saturating_add(column));
                        let target = pixels.get_mut(index).ok_or("Invalid preview pixel.")?;
                        *target = display_pixel(display.as_deref(), color, gain)?;
                    }
                }
            }
        }
        Ok(())
    }
}

/// Convert one preview sample after applying the viewer's exposure.
/// # Errors
/// Returns an invalid display profile conversion.
fn display_pixel(
    display: Option<&TransformF32Executor>,
    color: Pixel,
    gain: f32,
) -> Result<[u8; 4], String> {
    let color = crate::color::display_sample(display, color.map(|value| value * gain))?;
    let [red, green, blue] = color.map(|value| {
        (value.clamp(0.0, 1.0) * 255.0)
            .round()
            .to_u8()
            .unwrap_or_default()
    });
    Ok([red, green, blue, 255])
}

impl Preparation<'_> {
    /// Render immutable source bands independently, without reading the base.
    /// # Errors
    /// Returns invalid coordinates, failed reads or color conversion errors.
    fn aligned_grid(
        &self,
        (asset, color): (&Asset, &Color),
        (bounds, step, settings, gain): (Bounds, usize, Settings, f32),
        [width, height]: [usize; 2],
        display: Option<&TransformF32Executor>,
        pixels: &mut [[u8; 4]],
    ) -> Result<(), String> {
        // No edits or base pixels contribute to the source pane. Use the
        // same sampler and color transforms as the full-size compositor.
        let render = |band: usize, rows: &mut [[u8; 4]]| -> Result<(), String> {
            let mut read = asset.data.reader();
            for (row, line) in rows.chunks_mut(width).enumerate() {
                let y = real(
                    bounds
                        .y()
                        .saturating_add(band.saturating_add(row).saturating_mul(step)),
                )?;
                for (column, target) in line.iter_mut().enumerate() {
                    let x = real(bounds.x().saturating_add(column.saturating_mul(step)))?;
                    let point = source_point(settings, [x, y]);
                    let rgb = match sample_donor(asset, point, &mut read)? {
                        Some(raw) => self.output.encode(color.linear(raw)?)?,
                        None => [0.0; 3],
                    };
                    *target = display_pixel(display, rgb, gain)?;
                }
            }
            Ok(())
        };
        if cfg!(not(target_family = "wasm")) && pixels.len() >= 128 * 1024 {
            use rayon::prelude::*;
            // At most 16 independent page caches, even on large hosts.
            let lines = height.div_ceil(16);
            return pixels
                .par_chunks_mut(lines.saturating_mul(width))
                .enumerate()
                .try_for_each(|(band, rows)| render(band.saturating_mul(lines), rows));
        }
        render(0, pixels)
    }

    /// Evaluate a sample that does not depend on pixels in neighboring tiles.
    /// # Errors
    /// Returns an unavailable page or a color conversion failure.
    fn point(
        &self,
        base: &Asset,
        crop: Bounds,
        active: &[&PreparedRepair<'_>],
        cx: usize,
        cy: usize,
    ) -> Result<Pixel, String> {
        let mut sample = exact(base, crop, cx, cy)?;
        for item in active {
            let repair = item.repair;
            let coverage = mask::alpha(repair.mask.at(cx, cy)) * mask::alpha(repair.strength);
            if coverage > 0.0
                && let Some(next) =
                    item.pixel(&self.output, None, [real(cx)?, real(cy)?], sample, coverage)?
            {
                sample = next;
            }
        }
        self.display(sample, cx, cy)
    }
}

/// A pane's most recent grids, never serialized with the workfile.
#[derive(Debug, Default)]
pub(super) struct DisplayCache(Mutex<VecDeque<Displayed>>);

impl DisplayCache {
    /// Keep only the current composite and Before image. Immutable registered
    /// sources can reuse both zoom and fitted grids across changes of focus plane.
    /// # Errors
    /// Returns an unavailable display cache.
    fn remember(
        &self,
        key: (Bounds, usize, View, u32),
        path: Vec<Arc<Repair>>,
        pixels: &[[u8; 4]],
    ) -> Result<(), String> {
        let mut grids = self.0.lock().map_err(|_| "Display cache unavailable.")?;
        if matches!(
            key.2,
            View::Aligned {
                difference: false,
                ..
            }
        ) {
            // Bound both tiny thumbnails and large displays (64 MiB of RGBA).
            const LIMIT: usize = 16 * 1024 * 1024;
            if pixels.len() > LIMIT {
                return Ok(());
            }
            let mut used = pixels.len();
            grids.truncate(15);
            grids.retain(|entry| {
                if entry.key == key
                    || !matches!(
                        entry.key.2,
                        View::Aligned {
                            difference: false,
                            ..
                        }
                    )
                {
                    return false;
                }
                used = used.saturating_add(entry.pixels.len());
                used <= LIMIT
            });
        } else {
            if pixels.len() > 4 * 1024 * 1024 {
                return Ok(());
            }
            grids.clear();
        }
        grids.push_front(Displayed {
            key,
            path,
            pixels: pixels.to_vec(),
        });
        drop(grids);
        Ok(())
    }
}

/// Cache identity includes the immutable repair prefix, crop, stride, view and display gain.
#[derive(Debug)]
struct Displayed {
    /// Sampling and display settings.
    key: (Bounds, usize, View, u32),
    /// Immutable repair identities preserve branch and undo semantics.
    path: Vec<Arc<Repair>>,
    /// Untinted output before overlays.
    pixels: Vec<[u8; 4]>,
}

impl Displayed {
    /// Invalidate just the new stamp pages for a continuing stroke. For history
    /// changes, include both sides of the branch back to the last shared repair.
    fn damage(&self, path: &[Arc<Repair>]) -> Vec<Bounds> {
        let common = self
            .path
            .iter()
            .zip(path)
            .take_while(|(a, b)| Arc::ptr_eq(a, b))
            .count();
        if common.saturating_add(1) == path.len()
            && path.len() == self.path.len()
            && let (Some(a), Some(b)) = (self.path.last(), path.last())
            && (a.settings, a.mode, a.donor, a.strength)
                == (b.settings, b.mode, b.donor, b.strength)
        {
            return a.mask.changed_tiles(&b.mask);
        }
        self.path
            .iter()
            .skip(common)
            .chain(path.iter().skip(common))
            .filter_map(|r| r.mask.active_bounds())
            .collect()
    }
}

/// A frozen composite evaluated only for pages requested by a spatial brush.
#[derive(Debug)]
pub(super) struct Frozen(pub(super) Document);

impl super::RasterBacking for Frozen {
    fn read(&self, first: usize, pixels: &mut [Pixel]) -> Result<(), String> {
        let crop = self.0.crop;
        let prepared = Preparation::new(&self.0, View::Result)?;
        let mut output = pixels;
        let mut at = first;
        while !output.is_empty() {
            let x = at.checked_rem(crop.width()).ok_or("Empty sample grid.")?;
            let y = at.checked_div(crop.width()).ok_or("Empty sample grid.")?;
            let count = output.len().min(crop.width().saturating_sub(x));
            let row = Bounds::new(
                crop.x().saturating_add(x),
                crop.y().saturating_add(y),
                count,
                1,
            )?;
            let tile = prepared.region(&self.0, row)?;
            let (target, rest) = output
                .split_at_mut_checked(count)
                .ok_or("Invalid clone page.")?;
            target.copy_from_slice(&tile.pixels);
            output = rest;
            at = at.saturating_add(count);
        }
        Ok(())
    }
}
