//! Source sampling, including color profiles, orientation and transport parity.

use std::error::Error;

use image::ImageEncoder as _;

use super::{Quality, Raster, Source, fit_size};

/// A fit request rounds both projected axes outward without including matte.
/// # Errors
/// Returns incorrect fitted dimensions or enlargement.
#[test]
fn fit_uses_the_displayed_rectangle() -> Result<(), &'static str> {
    let pane = [1920, 1080];
    for (image, expected) in [
        ([6000, 4000], [1620, 1080]),
        ([4000, 6000], [720, 1080]),
        ([4001, 6000], [721, 1080]),
        ([6000, 1500], [1920, 480]),
        ([78, 55], [78, 55]),
        ([1, u32::MAX], [1, 1080]),
        ([0, 1080], [0, 0]),
    ] {
        if fit_size(image, pane) != expected || fit_size(image, [10, 0]) != [0, 0] {
            return Err("Fitted dimensions exceeded the visible photograph or lost detail.");
        }
    }
    Ok(())
}

/// A single decode serves both filmstrip and viewer, with exact color and orientation.
/// # Errors
/// Returns invalid fixture data or differing viewer samples.
#[test]
fn shared_jpeg_decode_preserves_oriented_color() -> Result<(), Box<dyn Error>> {
    let directory = tempfile::tempdir()?;
    let path = directory.path().join("frame.jpg");
    for tagged in [false, true] {
        let mut bytes = Vec::new();
        let mut encoder = image::codecs::jpeg::JpegEncoder::new(&mut bytes);
        if tagged {
            encoder.set_icc_profile(crate::color::linear_srgb().encode()?)?;
        }
        // Little-endian TIFF with EXIF orientation 6 (rotate 90 degrees clockwise).
        encoder.set_exif_metadata(vec![
            73, 73, 42, 0, 8, 0, 0, 0, 1, 0, 18, 1, 3, 0, 1, 0, 0, 0, 6, 0, 0, 0, 0, 0, 0, 0,
        ])?;
        let input: Vec<_> = (0_u8..=255).cycle().take(200_usize * 80 * 3).collect();
        encoder.encode(&input, 200, 80, image::ExtendedColorType::Rgb8)?;
        std::fs::write(&path, &bytes)?;
        let expected = crate::image_io::decode(&path)?;
        let desktop = Source::open(&path)?;
        let browser = Source::from_bytes("frame.jpg", bytes)?;
        std::fs::remove_file(&path)?;
        if desktop.dimensions() != [80, 200] || desktop.dimensions() != browser.dimensions() {
            return Err("The shared preview did not apply orientation before sampling.".into());
        }
        for (quality, size) in [
            (Quality::Thumbnail, [40, 100]),
            (Quality::Fit([200, 200]), [80, 200]),
            (Quality::Fit([50, 80]), [32, 80]),
            (Quality::Viewport([50, 80]), [50, 125]),
        ] {
            let reference = Raster::sample(&expected, quality)?;
            let local = desktop.sample(quality)?;
            let remote = browser.sample(quality)?;
            if local.size != size
                || remote.size != size
                || reference.size != size
                || local.pixels != remote.pixels
                || local.pixels.len() != reference.pixels.len()
                || local
                    .pixels
                    .as_flattened()
                    .iter()
                    .zip(reference.pixels.as_flattened())
                    .any(|(a, b)| a.abs_diff(*b) > 1)
            {
                return Err(
                    format!("Source sampling lost display precision for {quality:?}.").into(),
                );
            }
        }
        if desktop.sample(Quality::Fit([0, 50])).is_ok() {
            return Err("An empty viewport cannot request a fitted raster.".into());
        }
    }
    Ok(())
}

/// Non-JPEG byte input stays on the full precision decoder.
/// # Errors
/// Returns an unexpected codec error or changed samples.
#[test]
fn fallback_preserves_source_precision_and_rejects_invalid_bytes() -> Result<(), String> {
    let fixture = super::RgbImage::new(6, 2, [1.0, 0.25, 0.5].repeat(12))?;
    let bytes = Raster::sample(&fixture, Quality::Viewer)?.png()?;
    let input = Source::from_bytes("actual.png", bytes)?;
    let fit = input.sample(Quality::Fit([3, 90]))?;
    if input.dimensions() != [6, 2]
        || fit.size != [3, 1]
        || fit.pixels != [[255, 64, 128, 255]; 3]
        || Source::from_bytes("broken.jpg", vec![255, 216, 255]).is_ok()
    {
        return Err(
            "The fallback failed to preserve valid samples or reject malformed JPEGs.".into(),
        );
    }
    Ok(())
}

/// Detail reads use the original row stride without enlarging edge pixels.
/// # Errors
/// Returns an invalid image, detail request or mismatched crop.
#[test]
fn source_detail_tracks_nonzero_origin_and_checks_bounds() -> Result<(), String> {
    let image = Raster {
        size: [6, 3],
        pixels: (0_u8..18).map(|n| [n, n, n, 255]).collect(),
    };
    let source = Source::from_bytes("detail.png", image.png()?)?;
    let actual = source.region([2, 1, 4, 2], [8, 4])?;
    let scaled = source.region([2, 1, 4, 2], [2, 1])?;
    if actual.size != [4, 2]
        || actual
            .pixels
            .iter()
            .map(|&[r, _, _, _]| r)
            .ne([8, 9, 10, 11, 14, 15, 16, 17])
        || scaled.size != [2, 1]
        || scaled.pixels.iter().map(|&[r, _, _, _]| r).ne([12, 13])
        || source.region([3, 1, 4, 2], [1, 1]).is_ok()
        || source.region([u32::MAX, 0, 2, 1], [2, 1]).is_ok()
        || source.region([0, 0, 0, 1], [2, 1]).is_ok()
        || source.region([0, 0, 1, 1], [2, 0]).is_ok()
    {
        return Err("Source detail request lost pixels or accepted invalid bounds.".into());
    }
    Ok(())
}

/// Extra speculative readers may never fall through to a full-precision decode.
/// # Errors
/// Returns a file, pixel budget or raster equivalence failure.
#[test]
fn compact_prefetch_obeys_byte_and_pixel_limits() -> Result<(), Box<dyn Error>> {
    let dir = tempfile::tempdir()?;
    let path = dir.path().join("frame.jpg");
    let mut bytes = Vec::new();
    image::codecs::jpeg::JpegEncoder::new(&mut bytes).encode(
        &[37; 16 * 8 * 3],
        16,
        8,
        image::ExtendedColorType::Rgb8,
    )?;
    std::fs::write(&path, &bytes)?;
    let length = u64::try_from(bytes.len())?;
    if Source::open_compact(&path, length, 127).is_ok_and(|source| source.is_some())
        || Source::open_compact(&path, length.saturating_sub(1), 128)?.is_some()
    {
        return Err("Speculative decode exceeded admission limits.".into());
    }
    let source = Source::open_compact(&path, length, 128)?.ok_or("Missing compact source.")?;
    let quality = Quality::Fit([8, 8]);
    if source.sample(quality)?.pixels != Source::open(&path)?.sample(quality)?.pixels {
        return Err("Cold prefetch changed viewer samples.".into());
    }
    let png = dir.path().join("not-a-jpeg.jpg");
    image::RgbImage::new(8, 8).save_with_format(&png, image::ImageFormat::Png)?;
    if Source::open_compact(&png, 4096, 128)?.is_some() {
        return Err("Prefetch fell through to unrestricted decode.".into());
    }
    Ok(())
}
