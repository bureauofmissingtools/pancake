//! Validate preview reuse and eviction with actual decoded RGB samples.

use pancake::image_io::RgbImage;

use super::{Cache, ImageKey, Preview};

/// Display cache reuses one immutable preview and evicts the oldest entry.
///
/// # Errors
///
/// Returns an invalid preview or a violated cache boundary.
#[test]
fn retains_no_more_than_four_display_images() -> Result<(), String> {
    let mut cache = Cache::for_runtime(None);
    let raster = RgbImage::new(1, 1, vec![0.2, 0.4, 0.6])?;
    let viewport = [1200, 1000];
    for index in 0_usize..4 {
        let _preview = cache.get(ImageKey::Result(index), viewport, || {
            Preview::new(&raster, viewport)
        })?;
    }
    let _preview = cache.get(ImageKey::Result(0), viewport, || {
        Err("new preview for cached result".into())
    })?;
    let _preview = cache.get(ImageKey::Result(4), viewport, || {
        Preview::new(&raster, viewport)
    })?;
    let _preview = cache.get(ImageKey::Result(0), viewport, || {
        Err("evicted recently used preview".into())
    })?;
    if cache
        .get(ImageKey::Result(1), viewport, || {
            Err("preview was evicted".into())
        })
        .is_ok()
    {
        return Err("oldest preview was retained over the four-image limit".into());
    }
    Ok(())
}

/// A larger viewport replaces an undersized cached sample on either axis.
/// # Errors
/// Returns an invalid result raster or preview size mismatch.
#[test]
fn cached_preview_grows_to_cover_both_physical_axes() -> Result<(), String> {
    let mut cache = Cache::for_runtime(None);
    let frame = RgbImage::new(600, 400, vec![0.5; 600_usize * 400 * 3])?;
    for (viewport, expected) in [
        ([240, 80], [240, 160]),
        ([240, 220], [330, 220]),
        ([1200, 1000], [600, 400]),
    ] {
        let preview = cache.get(ImageKey::Result(0), viewport, || {
            Preview::new(&frame, viewport)
        })?;
        let size = preview.picture.size();
        if [size.width, size.height] != expected {
            return Err(format!("Expected raster {expected:?}, got {size:?}."));
        }
    }
    Ok(())
}

/// A filmstrip thumbnail retains image orientation and bounded RGB samples.
/// # Errors
/// Returns a sample, geometry or renderer-buffer mismatch.
#[test]
fn thumbnail_samples_a_real_wide_frame_with_bounded_storage() -> Result<(), String> {
    let width = 480;
    let height = 240;
    let mut samples = Vec::with_capacity(480_usize.saturating_mul(240).saturating_mul(3));
    for _ in 0..height {
        for x in 0..width {
            let sample = if x == 0 {
                [1.0, 0.0, 0.0]
            } else {
                [0.0, 0.0, 1.0]
            };
            samples.extend(sample);
        }
    }
    let frame = RgbImage::new(width, height, samples)?;
    let thumbnail = super::PreviewRaster::thumbnail(&frame)?.into_preview();
    if (thumbnail.width, thumbnail.height) != (480, 240) {
        return Err("A thumbnail must retain the native viewer geometry.".into());
    }
    let raster = thumbnail
        .picture
        .to_rgba8()
        .ok_or("Missing filmstrip thumbnail raster.")?;
    let first = raster
        .as_slice()
        .first()
        .ok_or("Missing thumbnail sample.")?;
    let last = raster
        .as_slice()
        .last()
        .ok_or("Missing thumbnail sample.")?;
    if (
        raster.width(),
        raster.height(),
        first.r,
        first.b,
        last.r,
        last.b,
    ) != (160, 80, 255, 0, 0, 255)
    {
        return Err(
            "The thumbnail lost real source samples, proportions, or its size limit.".into(),
        );
    }
    Ok(())
}

/// Independently enforce both admission limits on bounded source rasters.
/// # Errors
/// Returns a mismatched eviction or oversize admission.
#[test]
fn preview_cache_limits_bytes_and_entry_count() -> Result<(), &'static str> {
    let mut cache = super::Recent::<u8, 3, 10>::default();
    for i in 0_usize..4 {
        cache.remember(ImageKey::Result(i), 1, 2);
    }
    if cache.get(&ImageKey::Result(0), |_| true).is_some() {
        return Err("Count limit exceeded.");
    }
    cache.remember(ImageKey::Result(4), 2, 8);
    cache.remember(ImageKey::Result(5), 3, 11);
    if cache.get(&ImageKey::Result(2), |_| true).is_some()
        || cache.get(&ImageKey::Result(3), |_| true) != Some(1)
        || cache.get(&ImageKey::Result(4), |_| true) != Some(2)
        || cache.get(&ImageKey::Result(5), |_| true).is_some()
    {
        return Err("Cache admitted an oversized raster or used an incorrect pixel budget.");
    }
    Ok(())
}

/// Prepared viewer storage must count physical pixels and retain native geometry.
/// # Errors
/// Returns an undersized display, damaged sample, or failed import.
#[test]
fn prepared_frame_keeps_physical_fit_and_original_geometry() -> Result<(), String> {
    let frame = RgbImage::new(1500, 1000, vec![0.5; 1500_usize * 1000 * 3])?;
    let viewport = [1826, 960];
    let prepared =
        super::PreviewRaster::new(&frame, pancake::preview::Quality::Fit(viewport))?.prepare(None);
    if !prepared.fits(viewport)
        || prepared.fits([1826, 961])
        || prepared.covers(viewport)
        || prepared.pixels() != 1_382_400
    {
        return Err("Prepared preview used the wrong physical extent".into());
    }
    let photo = prepared.into_preview()?;
    let raster = photo.picture.to_rgba8().ok_or("No software pixels")?;
    if (photo.width, photo.height, raster.width(), raster.height()) != (1500, 1000, 1440, 960)
        || raster.as_bytes().get(..4) != Some(&[128, 128, 128, 255])
    {
        return Err("Prepared source lost original size, coverage or color".into());
    }
    Ok(())
}
