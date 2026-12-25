//! Read sampled rows or filter bounded blocks of packed TIFF strips. Other layouts stay
//! with the regular decoder, including predictors, rotation and compression.

use std::io::{BufReader, Read, Seek, SeekFrom};
use std::path::Path;
use std::sync::Mutex;

use tiff::decoder::{ChunkType, Decoder, DecodingSampleType};
use tiff::tags::{ByteOrder, Tag};

use super::{Pixels, Quality, Raster, Target, dimensions};
use crate::image_io::{checked_pixel_count, open_regular, profile_from_tiff};

/// Bounds and color information for one open, validated strip source.
struct Strips {
    /// Oriented original axes.
    native: [u32; 2],
    /// Bytes in one RGB pixel.
    bytes: usize,
    /// File positions of consecutive strips.
    offsets: Vec<u64>,
    /// Rows in each complete strip.
    rows: usize,
    /// Bytes per packed row.
    row_bytes: usize,
    /// Byte order of the original samples.
    order: ByteOrder,
    /// Embedded source color space.
    profile: Option<Vec<u8>>,
    /// The same regular file used to validate the directory.
    input: BufReader<std::fs::File>,
}

impl Strips {
    /// Reject unsupported layouts before any raster allocation.
    fn open(path: &Path) -> Option<Self> {
        let file = open_regular(path).ok()?;
        let length = file.metadata().ok()?.len();
        let mut input = BufReader::new(file);
        let mut decoder = Decoder::new(&mut input).ok()?;
        let bytes = pixel_bytes(&mut decoder)?;
        let native = decoder.dimensions().ok()?.into();
        let [width, height] = dimensions(native).ok()?;
        let _pixels = checked_pixel_count(width, height).ok()?;
        let row_bytes = width.checked_mul(bytes)?;
        let rows = usize::try_from(decoder.chunk_dimensions().1)
            .ok()?
            .min(height);
        let offsets = strip_offsets(&mut decoder, length, height, rows, row_bytes)?;
        let order = decoder.byte_order();
        let profile = profile_from_tiff(decoder);
        Some(Self {
            native,
            bytes,
            offsets,
            rows,
            row_bytes,
            order,
            profile,
            input,
        })
    }
}

impl Raster {
    /// Stream upright packed RGB16 strips through the exact fitted preview
    /// filter. Leave unsupported layouts and unrepresentable views to normal import.
    #[must_use]
    pub fn strip_fit(path: &Path, viewport: [u32; 2]) -> Option<(Self, [u32; 2])> {
        let Strips {
            native,
            bytes: 6,
            offsets,
            rows,
            row_bytes,
            order,
            profile,
            input,
        } = Strips::open(path)?
        else {
            return None;
        };
        let original = dimensions(native).ok()?;
        let Target::Filter(size) = Quality::Fit(viewport).target(native).ok()? else {
            return None;
        };
        if size == original {
            return None;
        }
        let transform = crate::color::display_transform(profile.as_deref()).ok()?;
        let reader = Mutex::new(input);
        let raster =
            super::resize::stream(original, size, transform.as_deref(), |mut y, codes| {
                let mut data = bytemuck::cast_slice_mut::<_, u8>(codes);
                {
                    let mut file = reader.lock().ok()?;
                    while !data.is_empty() {
                        let offset = offsets.get(y.checked_div(rows)?)?;
                        let within = y.checked_rem(rows)?;
                        let start = offset
                            .checked_add(u64::try_from(within.checked_mul(row_bytes)?).ok()?)?;
                        let length = rows
                            .checked_sub(within)?
                            .checked_mul(row_bytes)?
                            .min(data.len());
                        let (part, tail) = data.split_at_mut_checked(length)?;
                        let _position = file.seek(SeekFrom::Start(start)).ok()?;
                        file.read_exact(part).ok()?;
                        data = tail;
                        y = y.checked_add(length.checked_div(row_bytes)?)?;
                    }
                    drop(file);
                }
                if order != ByteOrder::native() {
                    for sample in codes.as_flattened_mut() {
                        *sample = sample.swap_bytes();
                    }
                }
                Some(())
            })?;
        Some((raster, native))
    }

    /// Sample upright RGB8 or RGB16 TIFF strips without reading a full image.
    /// A miss, including malformed metadata or a short read, must go through
    /// ordinary decoding for authoritative error handling.
    #[must_use]
    pub fn strip_thumbnail(path: &Path) -> Option<(Self, [u32; 2])> {
        let Strips {
            native,
            bytes,
            offsets,
            rows,
            row_bytes,
            order,
            profile,
            mut input,
        } = Strips::open(path)?;
        let [width, height] = dimensions(native).ok()?;
        let Target::Stride(step) = Quality::Thumbnail.target(native).ok()? else {
            return None;
        };
        let size = [width.div_ceil(step), height.div_ceil(step)];
        let [columns, lines] = size;
        let mut samples = Vec::with_capacity(columns.checked_mul(lines)?);
        let mut row = vec![0; row_bytes];
        for y in (0..height).step_by(step) {
            let offset = offsets.get(y.checked_div(rows)?)?;
            let within = y.checked_rem(rows)?.checked_mul(row_bytes)?;
            let start = offset.checked_add(u64::try_from(within).ok()?)?;
            let _position = input.seek(SeekFrom::Start(start)).ok()?;
            input.read_exact(&mut row).ok()?;
            for pixel in row.chunks_exact(bytes).step_by(step) {
                samples.push(rgb(pixel, order)?);
            }
        }
        let grid = Pixels {
            data: &samples,
            stride: columns,
            origin: [0, 0],
            size,
        };
        Some((
            grid.render(Target::Stride(1), profile.as_deref()).ok()?,
            native,
        ))
    }
}

/// Admit packed integer triples only when stored bytes are untransformed RGB.
fn pixel_bytes(decoder: &mut Decoder<impl Read + Seek>) -> Option<usize> {
    if decoder.get_chunk_type() != ChunkType::Strip {
        return None;
    }
    for tag in [
        Tag::Compression,
        Tag::Orientation,
        Tag::Predictor,
        Tag::FillOrder,
        Tag::PlanarConfiguration,
    ] {
        if decoder.find_tag_unsigned::<u16>(tag).ok()?.unwrap_or(1) != 1 {
            return None;
        }
    }
    let layout = decoder.image_buffer_layout().ok()?;
    match (
        decoder.colortype().ok()?,
        layout.sample_type?,
        layout.planes,
    ) {
        (tiff::ColorType::RGB(8), DecodingSampleType::U8, 1) => Some(3),
        (tiff::ColorType::RGB(16), DecodingSampleType::U16, 1) => Some(6),
        _ => None,
    }
}

/// Check all spans, including strips containing no sampled rows.
fn strip_offsets(
    decoder: &mut Decoder<impl Read + Seek>,
    length: u64,
    height: usize,
    rows: usize,
    row_bytes: usize,
) -> Option<Vec<u64>> {
    let offsets = decoder.get_tag_u64_vec(Tag::StripOffsets).ok()?;
    let counts = decoder.get_tag_u64_vec(Tag::StripByteCounts).ok()?;
    if rows == 0 || offsets.len() != height.div_ceil(rows) || counts.len() != offsets.len() {
        return None;
    }
    for ((&offset, count), y) in offsets.iter().zip(counts).zip((0..height).step_by(rows)) {
        let actual = rows.min(height.checked_sub(y)?).checked_mul(row_bytes)?;
        if count != u64::try_from(actual).ok()? || offset.checked_add(count)? > length {
            return None;
        }
    }
    Some(offsets)
}

/// Normalize only sampled triples, in the same encoding as full import.
fn rgb(pixel: &[u8], order: ByteOrder) -> Option<[f32; 3]> {
    match *pixel {
        [r, g, b] => Some([r, g, b].map(|code| f32::from(code) / 255.0)),
        [r0, r1, g0, g1, b0, b1] => Some([[r0, r1], [g0, g1], [b0, b1]].map(|pair| {
            let code = match order {
                ByteOrder::LittleEndian => u16::from_le_bytes(pair),
                ByteOrder::BigEndian => u16::from_be_bytes(pair),
            };
            f32::from(code) / f32::from(u16::MAX)
        })),
        _ => None,
    }
}
