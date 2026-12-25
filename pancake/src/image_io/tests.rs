//! Native raster admission without allocating a complete frame.

use super::checked_pixel_count;

/// Full-frame and medium-format capture dimensions fit the native pipeline.
///
/// # Errors
/// Returns an incorrect geometry limit.
#[test]
fn native_admission_accepts_61_and_102_megapixel_captures() -> Result<(), String> {
    for (width, height) in [(9_504_usize, 6_336_usize), (11_648, 8_736)] {
        if checked_pixel_count(width, height)? != width.saturating_mul(height) {
            return Err("Native admission changed the capture geometry.".into());
        }
    }
    if checked_pixel_count(11_000, 10_001).is_ok()
        || checked_pixel_count(32_769, 1).is_ok()
        || checked_pixel_count(0, 8_736).is_ok()
    {
        return Err("Native admission accepted geometry beyond its checked limits.".into());
    }
    Ok(())
}

/// RGB8 conversion preserves every integer level in the floating-point working raster.
/// # Errors
/// Returns an invalid fixture or an incorrect transferred sample.
#[test]
fn camera_rgb8_preserves_every_code() -> Result<(), String> {
    let samples = (0..=u8::MAX)
        .flat_map(|value| [value, u8::MAX.saturating_sub(value), value])
        .collect::<Vec<_>>();
    let fixture =
        image::RgbImage::from_raw(256, 1, samples.clone()).ok_or("Invalid RGB8 fixture.")?;
    let decoded = super::raster_to_rgb(
        image::DynamicImage::ImageRgb8(fixture),
        Some(image::ImageFormat::Jpeg),
        None,
    )?;
    let expected = samples
        .into_iter()
        .map(|value| (f32::from(value) / 255.0).to_bits());
    if decoded.sample_encoding() != super::SampleEncoding::U8
        || decoded
            .samples()
            .iter()
            .copied()
            .map(f32::to_bits)
            .ne(expected)
    {
        return Err("A camera RGB8 code changed in the working raster.".into());
    }
    Ok(())
}

/// A prepared camera original has the same samples, dimensions and encoding as a normal decode.
/// # Errors
/// Returns an invalid fixture, failed decode or changed working samples.
#[test]
fn camera_transfer_preserves_jpeg_raster() -> Result<(), String> {
    let mut encoded = Vec::new();
    image::codecs::jpeg::JpegEncoder::new(&mut encoded)
        .encode(
            &[0, 125, 255, 120, 63, 31, 7, 255, 242, 255, 235, 43],
            2,
            2,
            image::ExtendedColorType::Rgb8,
        )
        .map_err(|error| error.to_string())?;
    let actual = super::decode_camera_codes("camera.jpg", encoded.clone())?
        .ok_or("JPEG was not prepared for transfer.")?
        .into_image()?;
    let expected = super::decode_bytes("camera.jpg", encoded)?;
    let actual_size = [actual.width(), actual.height()];
    let expected_size = [expected.width(), expected.height()];
    if actual_size != expected_size
        || actual.sample_encoding() != expected.sample_encoding()
        || actual.icc_profile() != expected.icc_profile()
        || actual
            .samples()
            .iter()
            .map(|value| value.to_bits())
            .ne(expected.samples().iter().map(|value| value.to_bits()))
    {
        return Err("The prepared JPEG changed its working raster.".into());
    }
    Ok(())
}

/// Tagged JPEG files must stay on the first decode's compact path.
/// # Errors
/// Returns a codec, metadata or compact admission failure.
#[test]
fn tagged_display_jpeg_keeps_compact_samples() -> Result<(), Box<dyn std::error::Error>> {
    use image::ImageEncoder as _;

    let folder = tempfile::tempdir()?;
    let path = folder.path().join("tagged.JPEG");
    let mut bytes = Vec::new();
    let mut encoder = image::codecs::jpeg::JpegEncoder::new(&mut bytes);
    encoder.set_icc_profile(crate::color::linear_srgb().encode()?)?;
    encoder.encode(&[48_u8; 12], 2, 2, image::ExtendedColorType::Rgb8)?;
    std::fs::write(&path, bytes)?;
    if super::display_codes(&path)?.is_none() {
        return Err("Tagged JPEGs discarded the first decode.".into());
    }
    Ok(())
}

/// Display compression must only select the original eight-bit TIFF codes.
/// # Errors
/// Returns a bad TIFF fixture or a lossy precision decision.
#[test]
fn compact_tiff_preserves_native_precision() -> Result<(), Box<dyn std::error::Error>> {
    let folder = tempfile::tempdir()?;
    let path = folder.path().join("frame.tiff");
    let image = image::RgbImage::from_pixel(3, 2, image::Rgb([1, 46, 255]));
    image.save(&path)?;
    let bytes = std::fs::read(&path)?;
    let file = super::display_codes(&path)?.ok_or("RGB8 TIFF was expanded to float.")?;
    let memory = super::display_codes_bytes("frame.tif", &bytes)?.ok_or("TIFF was expanded.")?;
    if file.rgb != image || memory.rgb != image {
        return Err("TIFF display codes changed.".into());
    }
    let precise = image::ImageBuffer::from_pixel(3, 2, image::Rgb([43_u16, 423, 65432]));
    precise.save(&path)?;
    let bytes = std::fs::read(&path)?;
    if super::display_codes(&path)?.is_some()
        || super::display_codes_bytes("misnamed.jpg", &bytes)?.is_some()
    {
        return Err("RGB16 TIFF must keep full precision until display filtering.".into());
    }
    Ok(())
}

/// A strip shortcut may skip rows, but never color conversion or native precision.
/// # Errors
/// Returns a TIFF fixture, sample mismatch, or unsafe admission.
#[test]
fn sparse_strips_match_full_display() -> Result<(), Box<dyn std::error::Error>> {
    use crate::preview::{Quality, Raster, Source};
    use std::io::Cursor;
    use tiff::encoder::{TiffEncoder, colortype::RGB16};
    use tiff::tags::Tag;

    let folder = tempfile::tempdir()?;
    let path = folder.path().join("odd.tif");
    let profile = crate::color::linear_srgb().encode()?;
    let codes = (0..=u16::MAX)
        .cycle()
        .take(339 * 125 * 3)
        .collect::<Vec<_>>();
    for orientation in [1_u16, 6] {
        let mut file = Cursor::new(Vec::new());
        let mut writer = TiffEncoder::new(&mut file)?;
        let mut image = writer.new_image::<RGB16>(339, 125)?;
        image.rows_per_strip(17)?;
        image.encoder().write_tag(Tag::Orientation, orientation)?;
        image.encoder().write_tag(Tag::IccProfile, &profile[..])?;
        image.write_data(&codes)?;
        std::fs::write(&path, file.into_inner())?;
        let quick = Raster::strip_thumbnail(&path);
        if orientation == 6 {
            if quick.is_some() || Raster::strip_fit(&path, [80, 60]).is_some() {
                return Err("Sparse sampling ignored rotation.".into());
            }
            continue;
        }
        let source = Source::open(&path)?;
        for view in [[89, 55], [201, 74], [256, 123]] {
            let (fit, size) =
                Raster::strip_fit(&path, view).ok_or("Missing streamed TIFF preview")?;
            let expected = source.sample(Quality::Fit(view))?;
            if size != source.dimensions()
                || fit.size != expected.size
                || fit.pixels != expected.pixels
            {
                return Err("Streaming changed the filtered TIFF preview.".into());
            }
        }
        let full = crate::image_io::decode(&path)?;
        let (tile, native) = quick.ok_or("Eligible strips took the full decode path.")?;
        if native != [339, 125] || tile.pixels != Raster::sample(&full, Quality::Thumbnail)?.pixels
        {
            return Err("Sparse sampling changed TIFF pixels.".into());
        }
        for quality in [Quality::Thumbnail, Quality::Fit([89, 55]), Quality::Viewer] {
            if source.sample(quality)?.pixels != Raster::sample(&full, quality)?.pixels {
                return Err("Display sampling lost RGB16 precision.".into());
            }
        }
        let file = std::fs::OpenOptions::new().write(true).open(&path)?;
        file.set_len(file.metadata()?.len().saturating_sub(1))?;
        if Raster::strip_thumbnail(&path).is_some() || Raster::strip_fit(&path, [80, 60]).is_some()
        {
            return Err("Truncated TIFF accepted as a valid thumbnail.".into());
        }
    }
    Ok(())
}

/// RGB8 strips keep exact display bytes. Compressed files still decode normally.
/// # Errors
/// Returns a failed fixture, sample mismatch or unsupported sparse admission.
#[test]
fn strip_thumbnail_distinguishes_packed_and_compressed_bytes()
-> Result<(), Box<dyn std::error::Error>> {
    use crate::preview::{Quality, Raster, Source};
    use tiff::encoder::{Compression, TiffEncoder, colortype::RGB8};

    let folder = tempfile::tempdir()?;
    let path = folder.path().join("photo.TIFF");
    let samples = (0..=u8::MAX).cycle().take(259 * 33 * 3).collect::<Vec<_>>();
    for compressed in [false, true] {
        let writer = TiffEncoder::new(std::fs::File::create(&path)?)?;
        let mut writer = if compressed {
            writer.with_compression(Compression::Lzw)
        } else {
            writer
        };
        writer.write_image::<RGB8>(259, 33, &samples)?;
        drop(writer);
        let reference = Source::open(&path)?.sample(Quality::Thumbnail)?;
        let quick = Raster::strip_thumbnail(&path);
        if compressed {
            if quick.is_some() {
                return Err("LZW strip bytes were treated as raw RGB.".into());
            }
        } else if quick
            .is_none_or(|(tile, native)| native != [259, 33] || tile.pixels != reference.pixels)
        {
            return Err("RGB8 strip sampling changed the image.".into());
        }
    }
    Ok(())
}
