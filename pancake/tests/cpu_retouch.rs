//! Retouch contracts through the shared native and browser engine.

use std::sync::Arc;

use pancake::image_io::RgbImage;
use pancake::registration::{Affine, Bounds, Resampling, Transform};
use pancake::retouch::{Brush, Dab, Document, Encoding, Mode};

/// Selecting and clearing an area occupy their own steps in document history.
///
/// # Errors
/// Returns a failed edit, an incorrect history target, or lost saved coverage.
#[test]
fn selection_undo_and_redo_round_trip_with_the_project() -> Result<(), String> {
    use pancake::retouch::{Editor, Input};

    let crop = Bounds::new(0, 0, 16, 16)?;
    let base = Arc::new(RgbImage::new(16, 16, vec![0.0; 768])?);
    let mut editor = Editor::new(Document::new(base, crop)?);
    let send = |editor: &mut Editor, action: &str, text: &str| {
        editor.input(&Input {
            action: action.into(),
            text: text.into(),
            numbers: [0.0; 3],
            zoom: None,
        })
    };
    editor.select_rectangle(Bounds::new(2, 3, 6, 7)?)?;
    let _cleared = send(&mut editor, "mask", "clear")?;
    let _undone = send(&mut editor, "history", "undo")?;
    let mut selection = Vec::new();
    editor.export_selection(&mut selection)?;
    let expected = pancake::retouch::Mask::read_png(&selection, crop)?;
    if expected.at(2, 3) != u16::MAX || expected.at(1, 3) != 0 {
        return Err("Undo must restore the selected area and its exact boundary.".into());
    }
    let mut reopened = Editor::new(Document::open(&editor.document().save()?)?);
    let mut after = Vec::new();
    reopened.export_selection(&mut after)?;
    if after != selection {
        return Err("Saving the document must preserve the selected area.".into());
    }
    let _redone = send(&mut editor, "history", "redo")?;
    if editor.export_selection(Vec::new()).is_ok() {
        return Err("Redo must clear the selection again.".into());
    }
    let _undone = send(&mut reopened, "history", "undo")?;
    if reopened.export_selection(Vec::new()).is_ok() {
        return Err("The restored document must be able to undo the selection.".into());
    }
    Ok(())
}

/// Retains the exact donor projection and interpolation recipe across reopening.
/// # Errors
/// Returns a geometry, storage or reconstruction error.
#[test]
fn saved_perspective_donor_uses_its_recorded_sampler() -> Result<(), String> {
    let crop = Bounds::new(0, 0, 7, 5)?;
    let base = Arc::new(RgbImage::new(7, 5, vec![0.0; 105])?);
    let mut project = Document::with_encoding(base, crop, Encoding::Linear)?;
    let donor = (0_u8..5)
        .flat_map(|_| (0_u8..7).flat_map(|x| [f32::from(x).powi(2); 3]))
        .collect();
    let original = Arc::new(RgbImage::new(7, 5, donor)?);
    let map = Transform::projective([[1.0, 0.0, 0.5], [0.0, 1.0, 0.0], [0.004, 0.0, 1.0]])?;
    let id = project.add_donor("Perspective", original, (map, Resampling::Cubic))?;
    let old = project
        .donor_sample(id, [2.0, 2.0])?
        .ok_or("The projected pixel has no support.")?;
    let expected = (2.5_f32 / 1.008_f32).powi(2);
    if (old[0] - expected).abs() > 0.000_05 {
        return Err(format!(
            "Stored perspective donor lost the cubic reconstruction: {old:?}."
        ));
    }
    let decoded = Document::read_project(std::io::Cursor::new(project.save()?))?;
    if decoded.donor_sample(id, [2.0, 2.0])? != Some(old) {
        return Err("Reopening changed the donor's applied map or sampler.".into());
    }
    Ok(())
}

/// Deterministic donor data from a large paged capture.
#[derive(Debug)]
struct FullResolutionBacking;

impl pancake::retouch::RasterBacking for FullResolutionBacking {
    /// Sample values are independent of the size of the backing page.
    fn read(&self, first: usize, pixels: &mut [[f32; 3]]) -> Result<(), String> {
        for (offset, pixel) in pixels.iter_mut().enumerate() {
            let index = first.saturating_add(offset);
            *pixel = if index.is_multiple_of(2) {
                [0.75; 3]
            } else {
                [0.5; 3]
            };
        }
        Ok(())
    }
}

/// A native Retouch donor can contribute from the far edge of a 102 MP capture.
///
/// # Errors
/// Returns a geometry, storage, or rendering mismatch.
#[test]
fn native_retouch_samples_paged_medium_format_donor() -> Result<(), String> {
    let base = Arc::new(RgbImage::new(2, 2, vec![0.0; 12])?);
    let bounds = Bounds::new(11_646, 8_734, 2, 2)?;
    let mut document = Document::new(base, bounds)?;
    let donor = document.add_backed(
        "Medium-format capture",
        Affine::IDENTITY,
        Encoding::Linear,
        [11_648, 8_736],
        None,
        Box::new(FullResolutionBacking),
    )?;
    document.paint(
        "Far edge",
        donor,
        Mode::Pixels,
        Brush::hard(1),
        &[Dab::at(11_646.0, 8_734.0, 1.0)?],
    )?;
    if document.render()?.samples().get(..3) != Some(&[0.75; 3]) {
        return Err("Retouch did not sample the full-resolution donor at the far edge.".into());
    }
    Ok(())
}

/// A pinned donor stays beside the edited image and supplies the next stroke.
/// # Errors
/// Returns a failed editor command or a mismatched paint result.
#[test]
fn pinned_donor_supplies_the_stroke() -> Result<(), String> {
    use pancake::retouch::{Editor, Input};
    let bounds = Bounds::new(0, 0, 4, 4)?;
    let base = Arc::new(RgbImage::new(4, 4, vec![0.0; 48])?);
    let mut document = Document::new(base, bounds)?;
    let donor = Arc::new(RgbImage::new(4, 4, vec![1.0; 48])?);
    let _donor = document.add_donor("Foreground subset", donor, Affine::IDENTITY)?;
    let mut editor = Editor::new(document);
    let send = |editor: &mut Editor, action: &str, x, y, value| {
        editor.input(&Input {
            action: action.into(),
            text: String::new(),
            numbers: [x, y, value],
            zoom: None,
        })
    };
    let _update = send(&mut editor, "pin-donor", 1.0, 0.0, 0.0)?;
    if editor.pinned_source() != Some(1)
        || editor.preview([4, 4], None)?.1.pixels.first() != Some(&[0, 0, 0, 255])
        || editor.comparison_preview([4, 4], None)?.1.pixels.first() != Some(&[255; 4])
    {
        return Err("The edit and its pinned donor must be visible simultaneously.".into());
    }
    let _update = send(&mut editor, "down", 2.0, 2.0, 1.0)?;
    let _update = send(&mut editor, "up", 2.0, 2.0, 1.0)?;
    if editor.document().repairs().first().map(|layer| layer.donor) != Some(1) {
        return Err("The explicit donor was replaced by automatic selection.".into());
    }
    Ok(())
}

/// Pointer and replayed strokes use the same image-space footprint at different zooms.
/// # Errors
/// Returns an invalid command or a mismatched repair mask or radius.
#[test]
fn retouch_strokes_keep_image_size_across_zoom() -> Result<(), String> {
    use pancake::retouch::{Editor, Input};
    use serde_json::json;

    let bounds = Bounds::new(0, 0, 64, 64)?;
    let base = Arc::new(RgbImage::new(64, 64, vec![0.0; 12_288])?);
    let mut editor = Editor::new(Document::new(base, bounds)?);
    let send =
        |editor: &mut Editor, action: &str, text: &str, numbers: [f32; 3], zoom: Option<f32>| {
            let input: Input = serde_json::from_value(json!({
                "action": action, "text": text, "numbers": numbers, "zoom": zoom,
            }))
            .map_err(|error| error.to_string())?;
            editor.input(&input)
        };
    let donor = editor.add_donor(
        "Detail",
        Arc::new(RgbImage::new(64, 64, vec![0.5; 12_288])?),
        Affine::IDENTITY,
        Encoding::Linear,
    )?;
    editor.pin(donor)?;
    let _mode = send(&mut editor, "mode", "detail", [0.0; 3], None)?;
    let _size = send(&mut editor, "brush", "size", [12.0, 0.0, 0.0], None)?;
    let _radius = send(&mut editor, "brush", "radius", [6.0, 0.0, 0.0], None)?;
    let _hardness = send(&mut editor, "brush", "hardness", [100.0, 0.0, 0.0], None)?;
    let _start = send(&mut editor, "down", "", [32.0, 32.0, 1.0], Some(0.5))?;
    let _finish = send(&mut editor, "up", "", [32.0, 32.0, 1.0], Some(2.0))?;
    editor.replay_gesture(&[[32.0, 32.0]])?;

    let project = Document::open(&editor.document().save()?)?;
    let repairs = project.repairs();
    let [wide, narrow] = repairs.as_slice() else {
        return Err("Both strokes must be stored in the project.".into());
    };
    if wide.settings.radius != 6
        || narrow.settings.radius != 6
        || wide.mask.at(35, 32) != narrow.mask.at(35, 32)
        || wide.mask.at(35, 32) == 0
        || wide.mask.at(39, 32) != 0
    {
        return Err("The image-space mask and radius must stay fixed across zooms.".into());
    }
    Ok(())
}

/// A matching-sample donor paints only the covered area and survives exact replay.
///
/// # Errors
/// Returns an error when the rendered edit differs from the expected result.
#[test]
fn exact_stroke_history_and_project() -> Result<(), String> {
    let base = Arc::new(RgbImage::new(8, 8, vec![0.125; 192])?);
    let crop = Bounds::new(3, 5, 8, 8)?;
    let mut document = Document::new(base, crop)?;
    let donor = Arc::new(RgbImage::new(8, 8, vec![0.75; 192])?);
    let map = Affine::from_matrix([[1.0, 0.0, -3.0], [0.0, 1.0, -5.0]])?;
    let source = document.add_donor("Frame 1", donor, map)?;
    let point = Dab::at(6.0, 8.0, 1.0)?;
    document.paint("Bristle", source, Mode::Pixels, Brush::hard(1), &[point])?;
    let edited = document.render()?;
    let center = edited.samples().get(81..84).ok_or("Missing edited pixel")?;
    if center != [0.75; 3] {
        return Err("Full coverage copies the donor sample".into());
    }
    if edited.samples().first() != Some(&0.125) {
        return Err("The corner is untouched".into());
    }
    if !document.undo() {
        return Err("The finished stroke is one undo step".into());
    }
    if document.render()?.samples() != [0.125; 192] {
        return Err("Undo restores exact pixels".into());
    }
    if !document.redo() {
        return Err("The edit can be redone".into());
    }
    let bytes = document.save()?;
    let restored = Document::open(&bytes)?;
    if restored.render()?.samples() != edited.samples() {
        return Err("Project replay is exact".into());
    }
    if Document::open(bytes.get(..12).ok_or("Missing header")?).is_ok() {
        return Err("Truncated project is rejected".into());
    }
    Ok(())
}

/// Invalid source footprints cannot copy clamped border pixels into the stack.
///
/// # Errors
/// Returns an error when the rendered edit differs from the expected result.
#[test]
fn donor_coverage_is_geometric() -> Result<(), String> {
    let base = Arc::new(RgbImage::new(2, 2, vec![0.25; 12])?);
    let mut document = Document::new(base, Bounds::new(0, 0, 2, 2)?)?;
    let black = Arc::new(RgbImage::new(2, 2, vec![0.0; 12])?);
    let map = Affine::from_matrix([[1.0, 0.0, -1.0], [0.0, 1.0, 0.0]])?;
    let donor = document.add_donor("Black source", black, map)?;
    document.paint(
        "Edge",
        donor,
        Mode::Pixels,
        Brush::hard(8),
        &[Dab::at(0.0, 0.0, 1.0)?],
    )?;
    if document.render()?.samples()
        != [
            0.25, 0.25, 0.25, 0.0, 0.0, 0.0, 0.25, 0.25, 0.25, 0.0, 0.0, 0.0,
        ]
    {
        return Err(
            "Black is a valid captured sample only where the donor covers the destination".into(),
        );
    }
    Ok(())
}

/// A selection keeps reference coordinates and values in external PNG interchange.
///
/// # Errors
/// Returns an error when the rendered edit differs from the expected result.
#[test]
fn mask_and_named_versions() -> Result<(), String> {
    use pancake::retouch::{Mask, Settings};

    let crop = Bounds::new(7, 4, 4, 4)?;
    let image = Arc::new(RgbImage::new(4, 4, vec![0.25; 48])?);
    let mut document = Document::new(image, crop)?;
    let mut mask = Mask::empty(crop);
    mask.set(8, 5, 10_000)?;
    let mut png = Vec::new();
    mask.write_png(&mut png)?;
    let mask = Mask::read_png(&png, crop)?;
    if mask.at(8, 5) != 10_000 {
        return Err("Mask coverage survives roundtrip".into());
    }
    if mask.at(0, 0) != 0 {
        return Err("Mask alpha remains in the retained crop".into());
    }
    let settings = Settings {
        tone: pancake::retouch::Tone {
            exposure: 100,
            ..Default::default()
        },
        ..Default::default()
    };
    document.apply("Raise exposure", 0, Mode::Tone, settings, mask)?;
    document.keep("Raised exposure")?;
    if !document.undo() {
        return Err("Named versions do not hide the prior snapshot".into());
    }
    document.apply(
        "Another pass",
        0,
        Mode::Restore,
        Settings::default(),
        Mask::full(crop),
    )?;
    let revision = *document
        .versions()
        .get("Raised exposure")
        .ok_or("Missing named version")?;
    document.select_revision(revision)?;
    if document.repairs().len() != 1 {
        return Err("Named branch remains reachable".into());
    }
    if document.repairs().first().map(|layer| layer.name.as_str()) != Some("Raise exposure") {
        return Err("Branch restores the selected repair".into());
    }
    Ok(())
}

/// A live stroke has pixels before release and creates no revision on cancellation.
///
/// # Errors
/// Returns an error when the rendered edit differs from the expected result.
#[test]
fn live_brush_cancel_restores_committed_view() -> Result<(), String> {
    use pancake::retouch::{Editor, Encoding, Input};

    let image = Arc::new(RgbImage::new(8, 8, vec![0.125; 192])?);
    let crop = Bounds::new(0, 0, 8, 8)?;
    let mut editor = Editor::new(Document::new(image, crop)?);
    let donor = Arc::new(RgbImage::new(8, 8, vec![0.75; 192])?);
    let id = editor.add_donor("Near focus", donor, Affine::IDENTITY, Encoding::Linear)?;
    editor.pin(id)?;
    let request = |action: &str, text: &str| Input {
        action: action.into(),
        text: text.into(),
        numbers: [4.0, 4.0, 1.0],
        zoom: None,
    };
    let _mode = editor.input(&request("mode", "pixels"))?;
    let before = editor.preview([8, 8], None)?.1.pixels;
    let _draft = editor.input(&request("down", ""))?;
    let staged = editor.preview([8, 8], None)?.1.pixels;
    if before == staged {
        return Err("The camera frame is visible in the live draft".into());
    }
    if editor.document().revision() != 0 {
        return Err("A draft does not publish a revision".into());
    }
    let _cancelled = editor.input(&request("cancel", ""))?;
    if editor.preview([8, 8], None)?.1.pixels != before {
        return Err("Cancel removes the draft pixels".into());
    }
    if editor.document().revision() != 0 {
        return Err("Cancelling a stroke does not add history".into());
    }
    Ok(())
}

/// A recovery head validates chunks and reproduces the published image.
///
/// # Errors
/// Returns invalid fixture data or a recovery parity failure.
#[test]
fn checkpoint_requires_matching_assets() -> Result<(), String> {
    let crop = Bounds::new(0, 0, 8, 8)?;
    let image = Arc::new(RgbImage::new(8, 8, vec![0.25; 192])?);
    let mut document = Document::new(image, crop)?;
    let donor = document.add_donor(
        "Original B",
        Arc::new(RgbImage::new(8, 8, vec![0.875; 192])?),
        Affine::IDENTITY,
    )?;
    document.paint(
        "Repair",
        donor,
        Mode::Pixels,
        Brush::hard(3),
        &[Dab::at(4.0, 4.0, 1.0)?],
    )?;
    let mut header = Vec::new();
    document.write_checkpoint(&mut header)?;
    let mut chunks = Vec::new();
    for id in 0..document.asset_count() {
        let mut bytes = Vec::new();
        document.write_asset(id, &mut bytes)?;
        chunks.push(bytes);
    }
    let recovered = Document::read_checkpoint(header.as_slice(), |index| {
        chunks
            .get(index)
            .map(Vec::as_slice)
            .ok_or_else(|| "Missing recovery chunk".into())
    })?;
    if recovered.render()?.samples() != document.render()?.samples() {
        return Err("Recovery changed the edited raster.".into());
    }
    let result = Document::read_checkpoint(header.as_slice(), |index| {
        if index == donor {
            Ok(&[][..])
        } else {
            chunks
                .get(index)
                .map(Vec::as_slice)
                .ok_or_else(|| "Missing recovery chunk".into())
        }
    });
    if result.is_ok() {
        return Err("Recovery accepted an incomplete donor chunk.".into());
    }
    Ok(())
}

/// Detail rendering samples surrounding pixels consistently in cropped viewports.
///
/// # Errors
/// Returns invalid fixture data or a tile boundary mismatch.
#[test]
fn detail_tiles_match_the_flattened_result() -> Result<(), String> {
    let crop = Bounds::new(2, 3, 8, 12)?;
    let image = Arc::new(RgbImage::new(8, 12, vec![0.25; 288])?);
    let mut document = Document::new(image, crop)?;
    let samples = (0_u16..288)
        .map(|sample| f32::from(sample % 23) / 23.0)
        .collect();
    let donor = document.add_donor(
        "Detail",
        Arc::new(RgbImage::new(8, 12, samples)?),
        Affine::from_matrix([[1.0, 0.0, -2.0], [0.0, 1.0, -3.0]])?,
    )?;
    document.paint(
        "Bristle",
        donor,
        Mode::Detail,
        Brush::hard(8),
        &[Dab::at(6.0, 9.0, 1.0)?],
    )?;
    let result = document.render()?;
    let band = document.render_region(Bounds::new(2, 8, 8, 3)?, pancake::retouch::View::Result)?;
    if result.samples().get(120..192) != Some(band.image.samples()) {
        return Err("Retouching at a viewport edge changed detail transfer.".into());
    }
    Ok(())
}

/// Restore samples the automatic stack at the destination even after cloning.
///
/// # Errors
/// Returns an invalid fixture or an unexpected restored pixel.
#[test]
fn restore_uses_the_original_destination() -> Result<(), String> {
    use pancake::retouch::{Mask, Settings};

    let crop = Bounds::new(2, 3, 3, 1)?;
    let base = RgbImage::new(
        3,
        1,
        vec![0.125, 0.125, 0.125, 0.25, 0.25, 0.25, 0.5, 0.5, 0.5],
    )?;
    let mut document = Document::new(Arc::new(base), crop)?;
    let mask = Mask::rectangle(crop, Bounds::new(3, 3, 1, 1)?)?;
    document.apply(
        "Brighten",
        0,
        Mode::Tone,
        Settings {
            tone: pancake::retouch::Tone {
                exposure: 100,
                ..Default::default()
            },
            ..Default::default()
        },
        mask.clone(),
    )?;
    let mut settings = Settings::default();
    settings.set_offset([1.0, 0.0])?;
    document.apply("Restore", 0, Mode::Restore, settings, mask)?;
    if document.render()?.samples().get(3..6) != Some(&[0.25; 3][..]) {
        return Err("Restore must use the automatic sample at the destination.".into());
    }
    Ok(())
}

/// Alignment-off donors use the stack's box filter when the capture is larger.
///
/// # Errors
/// Returns failed normalization or an unexpected source sample.
#[test]
fn donor_resize_uses_the_stack_kernel() -> Result<(), String> {
    let image = RgbImage::new(
        4,
        1,
        vec![
            0.0, 0.0, 0.0, 0.25, 0.25, 0.25, 0.5, 0.5, 0.5, 1.0, 1.0, 1.0,
        ],
    )?;
    let device = cubecl::Device::Cpu(cubecl::cpu::CpuDevice);
    let resized = cubecl::future::block_on(pancake::retouch::resize_original(
        &device,
        image,
        Bounds::new(0, 0, 2, 1)?,
        1024 * 1024,
    ))?;
    if resized.samples() != [0.125, 0.125, 0.125, 0.75, 0.75, 0.75] {
        return Err("The retouch donor must use normalized capture samples.".into());
    }
    Ok(())
}

/// Automatic depth has its own fixed canvas and remains available after reopen.
///
/// # Errors
/// Returns invalid fixture geometry or changed automatic depth samples.
#[test]
fn automatic_depth_survives_retouch_project_reopen() -> Result<(), String> {
    use pancake::result_view::DepthMap;
    use pancake::retouch::View;

    let canvas = Bounds::new(0, 0, 8, 8)?;
    let crop = Bounds::new(2, 1, 6, 6)?;
    let image = Arc::new(RgbImage::new(6, 6, vec![0.4; 108])?);
    let mut document = Document::new(image, crop)?;
    let depth = DepthMap::from_grid(canvas, [3, 3], vec![0.25; 9])?;
    document.set_automatic_depth(Some(Arc::new(depth)))?;
    let pixels = document.render_region(crop, View::AutomaticDepth)?.image;
    let reopened = Document::open(&document.save()?)?;
    let restored = reopened.render_region(crop, View::AutomaticDepth)?.image;
    if pixels.samples() == [0.4; 108] || restored.samples() != pixels.samples() {
        return Err(
            "The saved project must keep automatic depth on the original coordinate grid.".into(),
        );
    }
    Ok(())
}

/// Original links retain their identity, registration, and capture order.
///
/// # Errors
/// Returns invalid reference data or a mismatch in relocation validation.
#[test]
fn original_links_require_exact_file_fingerprints() -> Result<(), String> {
    use pancake::retouch::{CaptureCatalog, OriginalCapture, fingerprint};

    let crop = Bounds::new(0, 0, 4, 4)?;
    let mut document = Document::new(Arc::new(RgbImage::new(4, 4, vec![0.25; 48])?), crop)?;
    let bytes = b"original fixture";
    let capture = OriginalCapture {
        name: "frame-0001.tif".into(),
        fingerprint: Some(fingerprint(bytes)),
        transform: Affine::IDENTITY.matrix(),
        projective_transform: None,
        sampling: Resampling::Bilinear,
        embedded: None,
    };
    document.set_capture_catalog(CaptureCatalog {
        canvas: [0, 0, 4, 4],
        resize_unregistered: false,
        originals: vec![capture.clone(), capture],
    })?;
    let reopen = Document::open(&document.save()?)?;
    let catalog = reopen
        .capture_catalog()
        .ok_or("Missing original catalog.")?;
    if catalog.originals.len() != 2
        || catalog.match_original(1, b"replacement").is_ok()
        || catalog.match_original(1, bytes)?.name != "frame-0001.tif"
    {
        return Err("The workfile accepted changed bytes or merged two captures.".into());
    }
    Ok(())
}

/// A cancelled contextual restack publishes no edit. Per-source exclusions then
/// leave only the eligible original inside the selected repair.
///
/// # Errors
/// Returns a failed setup, cancellation, or unexpected compositing result.
#[test]
fn regional_fusion_respects_exclusions_and_cancellation() -> Result<(), String> {
    use pancake::config::{DevicePreference, JobSettings};
    use pancake::retouch::{Editor, Encoding, Input, Mask};
    use pancake::runtime::select_runtime;

    let crop = Bounds::new(0, 0, 8, 8)?;
    let image = Arc::new(RgbImage::new(8, 8, vec![0.25; 192])?);
    let mut editor = Editor::new(Document::new(image, crop)?);
    let near = editor.add_donor(
        "Near",
        Arc::new(RgbImage::new(8, 8, vec![0.875; 192])?),
        Affine::IDENTITY,
        Encoding::Linear,
    )?;
    let far = editor.add_donor(
        "Far",
        Arc::new(RgbImage::new(8, 8, vec![0.5; 192])?),
        Affine::IDENTITY,
        Encoding::Linear,
    )?;
    editor.choose(near)?;
    let excluded = Mask::rectangle(crop, Bounds::new(3, 3, 2, 2)?)?;
    let mut png = Vec::new();
    excluded.write_png(&mut png)?;
    editor.import_mask(&png)?;
    let _updated = editor.input(&Input {
        action: "assist".into(),
        text: "exclude".into(),
        numbers: [0.0; 3],
        zoom: None,
    })?;
    let selection = Mask::rectangle(crop, Bounds::new(1, 1, 6, 6)?)?;
    png.clear();
    selection.write_png(&mut png)?;
    editor.import_mask(&png)?;
    let runtime = select_runtime(DevicePreference::Cpu, None, 256 * 1024 * 1024, None)?;
    let settings = JobSettings::default();
    let current = editor.document().revision();
    let cancelled = editor.restack_native(&runtime, &settings, &[near, far], true, |_, _| {
        Err("Cancelled the regional computation.".into())
    });
    if cancelled.is_ok()
        || editor.document().revision() != current
        || editor.document().donors().len() != 3
    {
        return Err("A cancelled restack changed the project.".into());
    }
    let _variant = editor.restack_native(&runtime, &settings, &[near, far], true, |_, _| Ok(()))?;
    let output = editor.document().render()?;
    if output.samples().get(81..84) != Some(&[0.5; 3][..])
        || output.samples().first() != Some(&0.25)
        || editor.document().repairs().len() != 1
    {
        return Err(
            "The region must use the remaining donor and preserve pixels outside selection.".into(),
        );
    }
    Ok(())
}

/// Clone samples the edited image without an explicit source selection.
///
/// # Errors
/// Returns invalid image data or a mismatch in the cloned sample.
#[test]
fn workspace_clone_samples_the_visible_edit() -> Result<(), String> {
    use pancake::retouch::{Editor, Input, Mask, Settings, Tone};

    let canvas = Bounds::new(0, 0, 8, 8)?;
    let image = Arc::new(RgbImage::new(8, 8, vec![0.125; 192])?);
    let mut document = Document::new(image, canvas)?;
    document.apply(
        "Brighten source",
        0,
        Mode::Tone,
        Settings {
            tone: Tone {
                exposure: 100,
                ..Tone::default()
            },
            ..Settings::default()
        },
        Mask::rectangle(canvas, Bounds::new(2, 2, 1, 1)?)?,
    )?;
    let mut editor = Editor::new(document);
    let mut command = |action: &str, text: &str, numbers: [f32; 3]| {
        editor.input(&Input {
            action: action.into(),
            text: text.into(),
            numbers,
            zoom: None,
        })
    };
    let _update = command("workspace-tool", "clone", [0.0; 3])?;
    let _update = command("brush", "size", [1.0, 0.0, 0.0])?;
    let _update = command("brush", "hardness", [100.0, 0.0, 0.0])?;
    let _update = command("down", "", [1.0, 1.0, 1.0])?;
    let _update = command("up", "", [1.0, 1.0, 1.0])?;
    let _update = command("tool", "anchor", [0.0; 3])?;
    let _update = command("down", "", [2.0, 2.0, 1.0])?;
    let _update = command("up", "", [2.0, 2.0, 1.0])?;
    let _update = command("down", "", [5.0, 5.0, 1.0])?;
    let _update = command("up", "", [5.0, 5.0, 1.0])?;
    let edited = editor.document().render()?;
    if edited.samples().get(135..138) != Some(&[0.25; 3][..])
        || editor.document().repairs().len() != 2
        || editor.document().donors().len() != 2
    {
        return Err(
            "The clone should reuse the sampled revision and match the edited sample.".into(),
        );
    }
    Ok(())
}

/// Smoothing stays outside saved history until the background preview is applied.
///
/// # Errors
/// Returns invalid image data or a nontransactional background repair.
#[test]
fn background_preview_requires_confirmation() -> Result<(), String> {
    use pancake::retouch::{Editor, Encoding, Input, Mask};

    let bounds = Bounds::new(0, 0, 8, 8)?;
    let original = Arc::new(RgbImage::new(8, 8, vec![0.25; 192])?);
    let mut editor = Editor::new(Document::new(original, bounds)?);
    let source = editor.admit_source(
        "Original frame",
        Arc::new(RgbImage::new(8, 8, vec![0.3; 192])?),
        Affine::IDENTITY,
        Encoding::Linear,
    )?;
    let mut mask = Vec::new();
    Mask::rectangle(bounds, Bounds::new(2, 2, 4, 4)?)?.write_png(&mut mask)?;
    editor.import_mask(&mask)?;
    let before = editor.document().save_point();
    let command = |text: &str| Input {
        action: "background".into(),
        text: text.into(),
        numbers: [0.0; 3],
        zoom: None,
    };

    editor.preview_background(source)?;
    if editor.document().save_point() != before {
        return Err("Previewing should leave the saved revision intact.".into());
    }
    let _cancelled = editor.input(&command("cancel"))?;
    if editor.document().save_point() != before {
        return Err("Cancelling should leave the saved revision intact.".into());
    }
    editor.preview_background(source)?;
    let _applied = editor.input(&command("apply"))?;
    if editor
        .document()
        .repairs()
        .first()
        .map(|layer| layer.name.as_str())
        != Some("Smooth background")
    {
        return Err("Confirming should commit one editable background layer.".into());
    }
    Ok(())
}

/// Make distinguishable originals and a neutral render for workspace gesture contracts.
/// # Errors
/// Returns invalid fixture geometry or source pixels.
fn workspace_edit() -> Result<pancake::retouch::Editor, String> {
    let bounds = Bounds::new(0, 0, 24, 16)?;
    let base = Arc::new(RgbImage::new(24, 16, vec![0.125; 24 * 16 * 3])?);
    let mut document = Document::with_encoding(base, bounds, Encoding::Linear)?;
    let _donor = document.add_donor(
        "Far capture",
        Arc::new(RgbImage::new(24, 16, vec![0.75; 24 * 16 * 3])?),
        Affine::IDENTITY,
    )?;
    Ok(pancake::retouch::Editor::new(document))
}

/// Send the exact command shape used by both Retouch hosts.
/// # Errors
/// Returns an editor validation or rendering error.
fn edit_command(
    editor: &mut pancake::retouch::Editor,
    action: &str,
    text: &str,
    numbers: [f32; 3],
) -> Result<(), String> {
    let _update = editor.input(&pancake::retouch::Input {
        action: action.into(),
        text: text.into(),
        numbers,
        zoom: None,
    })?;
    Ok(())
}

/// Paint and Restore respect the current selection while creating independent edits.
/// # Errors
/// Returns a paint error or a stroke that crosses the selection.
#[test]
fn retouch_selection_clips_paint_and_restore() -> Result<(), String> {
    let mut editor = workspace_edit()?;
    editor.pin(1)?;
    edit_command(&mut editor, "brush", "size", [3.0, 0.0, 0.0])?;
    editor.select_rectangle(Bounds::new(8, 4, 6, 8)?)?;
    editor.replay_gesture(&[[5.0, 8.0], [17.0, 8.0]])?;
    editor.select_rectangle(Bounds::new(8, 4, 3, 8)?)?;
    edit_command(&mut editor, "workspace-tool", "restore", [0.0; 3])?;
    editor.replay_gesture(&[[9.0, 8.0], [15.0, 8.0]])?;
    let repairs = editor.document().repairs();
    let [paint, restore] = repairs.as_slice() else {
        return Err("Expected two repairs.".into());
    };
    if paint.mask.at(5, 8) != 0
        || paint.mask.at(11, 8) == 0
        || paint.mask.at(17, 8) != 0
        || restore.mask.at(9, 8) == 0
        || restore.mask.at(12, 8) != 0
        || restore.mode != Mode::Restore
    {
        return Err("The paint or Restore brush crossed the selection boundary.".into());
    }
    Ok(())
}

/// An excluded stroke leaves the revision and undo state intact.
/// # Errors
/// Returns a gesture error or a spurious history revision.
#[test]
fn retouch_selection_excludes_an_entire_stroke() -> Result<(), String> {
    let mut editor = workspace_edit()?;
    edit_command(&mut editor, "pin-donor", "", [1.0, 0.0, 0.0])?;
    edit_command(&mut editor, "brush", "size", [1.0, 0.0, 0.0])?;
    editor.select_rectangle(Bounds::new(18, 8, 4, 4)?)?;
    let current = editor.document().revision();
    editor.replay_gesture(&[[2.0, 2.0], [5.0, 2.0]])?;
    if editor.document().revision() != current || !editor.document().repairs().is_empty() {
        return Err("An excluded stroke created an edit.".into());
    }
    Ok(())
}

/// The first stroke transfers selective detail and keeps the capture's registered placement.
/// # Errors
/// Returns a rejected command or an incorrect repair mode or placement.
#[test]
fn retouch_defaults_to_detail_with_registered_placement() -> Result<(), String> {
    let mut editor = workspace_edit()?;
    editor.pin_original(1, 0)?;
    edit_command(&mut editor, "down", "", [8.0, 5.0, 1.0])?;
    edit_command(&mut editor, "up", "", [8.0, 5.0, 1.0])?;
    let saved = Document::open(&editor.document().save()?)?;
    let repairs = saved.repairs();
    let [repair] = repairs.as_slice() else {
        return Err("The brush should produce one repair.".into());
    };
    if repair.mode != Mode::SelectiveDetail
        || repair.settings.offset != [0_i32; 2]
        || repair.donor != 1
    {
        return Err(
            "The brush must selectively transfer detail from the registered original.".into(),
        );
    }
    Ok(())
}

/// Switching to selection and back preserves a chosen Stack Brush effect.
/// # Errors
/// Returns a command error or a reset effect.
#[test]
fn retouch_stack_brush_keeps_its_effect_after_tool_changes() -> Result<(), String> {
    let mut editor = workspace_edit()?;
    edit_command(&mut editor, "mode", "seamless", [0.0; 3])?;
    edit_command(&mut editor, "workspace-tool", "rectangle", [0.0; 3])?;
    edit_command(&mut editor, "workspace-tool", "brush", [0.0; 3])?;
    let state: serde_json::Value =
        serde_json::from_str(&editor.state()).map_err(|error| error.to_string())?;
    if state.get("mode").and_then(serde_json::Value::as_str) != Some("seamless") {
        return Err("Returning to the Stack Brush reset its effect.".into());
    }
    Ok(())
}

/// Aligned cloning continues across separate strokes until a new sample is explicitly set.
/// # Errors
/// Returns a command error or inconsistent offsets in consecutive layers.
#[test]
fn retouch_clone_keeps_its_alignment_between_strokes() -> Result<(), String> {
    let mut editor = workspace_edit()?;
    edit_command(&mut editor, "workspace-tool", "clone", [0.0; 3])?;
    edit_command(&mut editor, "brush", "size", [1.0, 0.0, 0.0])?;
    edit_command(&mut editor, "sample", "", [3.0, 4.0, 1.0])?;
    editor.replay_gesture(&[[8.0, 8.0]])?;
    editor.replay_gesture(&[[9.0, 9.0]])?;
    let repairs = editor.document().repairs();
    let [first, second] = repairs.as_slice() else {
        return Err("Expected two separate clone strokes.".into());
    };
    if first.settings.offset != second.settings.offset {
        return Err("The second stroke jumped back to the initial sample.".into());
    }
    Ok(())
}

/// A stroke, a selection change, and a Restore operation replay in chronological order.
/// # Errors
/// Returns an invalid edit or inconsistent undo and redo.
#[test]
fn retouch_undo_preserves_the_pinned_source() -> Result<(), String> {
    let mut editor = workspace_edit()?;
    editor.pin(1)?;
    editor.replay_gesture(&[[8.0, 8.0]])?;
    editor.select_rectangle(Bounds::new(2, 2, 20, 12)?)?;
    edit_command(&mut editor, "workspace-tool", "restore", [0.0; 3])?;
    editor.replay_gesture(&[[8.0, 8.0]])?;
    let rendered = editor.document().render()?;
    edit_command(&mut editor, "history", "undo", [0.0; 3])?;
    edit_command(&mut editor, "history", "undo", [0.0; 3])?;
    if editor.pinned_source() != Some(1)
        || editor.document().selection().is_some()
        || editor.document().repairs().len() != 1
    {
        return Err("Undo lost the pin or skipped a history operation.".into());
    }
    edit_command(&mut editor, "history", "redo", [0.0; 3])?;
    edit_command(&mut editor, "history", "redo", [0.0; 3])?;
    if editor.document().render()?.samples() != rendered.samples() {
        return Err("Redo did not reproduce the restored pixels.".into());
    }
    Ok(())
}

/// Automatic source selection changes the pin immediately and leaves the composite alone.
/// # Errors
/// Returns an unexpected automatic edit or stale comparison.
#[test]
fn retouch_auto_source_is_ready_for_painting() -> Result<(), String> {
    let mut editor = workspace_edit()?;
    let before = editor.original_preview([24, 16], None)?.1.pixels;
    let _update = editor.auto_source([8.0, 8.0], &[(0, 1)], false)?;
    if editor.pinned_source() != Some(1) || editor.document().can_undo() {
        return Err("A source search must pin immediately without an edit.".into());
    }
    editor.replay_gesture(&[[8.0, 8.0]])?;
    if editor.pinned_source() != Some(1)
        || editor.original_preview([24, 16], None)?.1.pixels != before
        || editor.comparison_preview([24, 16], None)?.1.pixels == before
        || editor
            .document()
            .repairs()
            .first()
            .map(|repair| repair.donor)
            != Some(1)
    {
        return Err("The chosen source must supply the repair while Before stays constant.".into());
    }
    Ok(())
}

/// Archived layer snapshots retain ordered compositing, visibility, named versions and redo.
/// # Errors
/// Returns an invalid fixture or a change to the legacy render or history.
#[test]
fn imports_legacy_history_with_exact_order_and_visibility() -> Result<(), Box<dyn std::error::Error>>
{
    use serde_json::{Value, json};
    use sha2::{Digest as _, Sha256};

    let crop = Bounds::new(0, 0, 2, 2)?;
    let mut original = Document::new(Arc::new(RgbImage::new(2, 2, vec![0.0; 12])?), crop)?;
    let white = original.add_donor(
        "White",
        Arc::new(RgbImage::new(2, 2, vec![1.0; 12])?),
        Affine::IDENTITY,
    )?;
    let gray = original.add_donor(
        "Gray",
        Arc::new(RgbImage::new(2, 2, vec![0.25; 12])?),
        Affine::IDENTITY,
    )?;
    original.paint(
        "White pixels",
        white,
        Mode::Pixels,
        Brush::hard(1),
        &[Dab::at(0.0, 0.0, 1.0)?],
    )?;
    original.paint(
        "Gray pixels",
        gray,
        Mode::Pixels,
        Brush::hard(1),
        &[Dab::at(0.0, 0.0, 1.0)?],
    )?;
    let modern = original.save()?;
    let length = u32::from_le_bytes(
        modern
            .get(8..12)
            .ok_or("Missing header length")?
            .try_into()?,
    );
    let end = 44 + usize::try_from(length)?;
    let mut manifest: Value =
        serde_json::from_slice(modern.get(44..end).ok_or("Missing manifest")?)?;
    let legacy = |step: usize, id: u32, visible: bool, opacity: u16| -> Result<Value, String> {
        let mut record = manifest
            .pointer(&format!("/history/{step}/operation/repair"))
            .and_then(Value::as_object)
            .cloned()
            .ok_or("Missing repair")?;
        let _strength = record.remove("strength");
        record.extend([
            ("id".into(), json!(id)),
            ("visible".into(), json!(visible)),
            ("opacity".into(), json!(opacity)),
        ]);
        Ok(Value::Object(record))
    };
    let white = legacy(1, 1, true, u16::MAX)?;
    let gray = legacy(2, 2, true, u16::MAX)?;
    let hidden_white = legacy(1, 1, false, u16::MAX)?;
    let manifest = manifest.as_object_mut().ok_or("Missing workfile object.")?;
    manifest.extend([
        (
            "history".into(),
            json!([
                { "parent": null, "layers": [] },
                { "parent": 0_usize, "layers": [white] },
                { "parent": 1_usize, "layers": [gray, white] },
                { "parent": 2_usize, "layers": [gray, hidden_white] },
            ]),
        ),
        ("current".into(), json!(2_usize)),
        ("redo".into(), json!([3_usize])),
        ("versions".into(), json!({ "Gray edit": 3_usize })),
    ]);
    let manifest = serde_json::to_vec(&manifest)?;
    let mut file = b"PCAKE\0\x02\n".to_vec();
    file.extend(u32::try_from(manifest.len())?.to_le_bytes());
    file.extend(Sha256::digest(&manifest));
    file.extend(&manifest);
    file.extend(modern.get(end..).ok_or("Missing assets")?);
    let mut reopened = Document::open(&file)?;
    if reopened.render()?.samples().first() != Some(&1.0)
        || !reopened.redo()
        || reopened.render()?.samples().first() != Some(&0.25)
        || !reopened.undo()
        || reopened.versions().get("Gray edit") != Some(&3)
    {
        return Err(
            "The old file did not preserve its compositing, undo, redo and version.".into(),
        );
    }
    let saved = reopened.save()?;
    let mut migrated = Document::open(&saved)?;
    if !Document::uses_repair_history(saved.as_slice())?
        || !migrated.redo()
        || migrated.render()?.samples().first() != Some(&0.25)
    {
        return Err("The migrated project lost its imported branch.".into());
    }
    Ok(())
}

/// Only the registered placement can be used when painting from the filmstrip.
/// # Errors
/// Returns an obsolete command that changes the selected source or history.
#[test]
fn retouch_rejects_manual_source_alignment() -> Result<(), String> {
    let mut editor = workspace_edit()?;
    editor.pin(1)?;
    for (action, text) in [
        ("align-drag", "start-preview"),
        ("align-drag", "nudge"),
        ("align-drag", "apply"),
        ("workspace-tool", "hand"),
    ] {
        if edit_command(&mut editor, action, text, [3.0, -2.0, 0.0]).is_ok() {
            return Err(format!("Unexpected command {action} {text}"));
        }
    }
    if editor.document().can_undo() || editor.pinned_source() != Some(1) {
        return Err("Rejected input changed the edit history or source.".into());
    }
    Ok(())
}

/// A partial stack keeps its full bracket's reference canvas even if its first frame changes.
/// # Errors
/// Returns a missing reference canvas or a failed repair from a partial stack.
#[test]
fn partial_stack_retains_reference_canvas_and_becomes_a_donor()
-> Result<(), Box<dyn std::error::Error>> {
    use pancake::config::{AlignmentMode, BitDepth, DevicePreference, JobSettings};
    use pancake::job::{Options, run};
    use pancake::project::{Geometry, Project, Recipe};
    use pancake::retouch::Editor;

    let directory = tempfile::tempdir()?;
    // Job inputs are canonical even when the system temporary directory is a symlink.
    let root = directory.path().canonicalize()?;
    let paths = ["first.png", "middle.png", "last.png"].map(|file| root.join(file));
    for (index, (path, [width, height])) in
        paths.iter().zip([[32, 24], [48, 36], [48, 36]]).enumerate()
    {
        let level = f32::from(u8::try_from(index + 1)?) / 4.0;
        let image = RgbImage::new(width, height, vec![level; width * height * 3])?;
        pancake::image_io::export(path, &image, BitDepth::Sixteen, 95, &[])?;
    }
    let recipe = Recipe::new(
        paths.clone(),
        JobSettings {
            alignment: AlignmentMode::Off,
            device: DevicePreference::Cpu,
            ..JobSettings::default()
        },
    );
    let mut project = Project::new("Full bracket", recipe.clone());
    let base = run(recipe.job(None)?, &Options::default(), |_| {})?;
    project.add_variant(
        "Full".into(),
        recipe.clone(),
        Some(Geometry::from_stack(&base)),
    )?;
    let (subset, replay) = project.selected_stack(&[paths[2].clone(), paths[1].clone()])?;
    let replay = replay.ok_or("Missing verified registration.")?;
    let verified = replay.known_sources().map(<[_]>::to_vec);
    let subset = run(
        subset
            .job(None)?
            .with_applied_registration(replay.review, verified),
        &Options::default(),
        |_| {},
    )?;
    if subset.canvas() != base.canvas()
        || subset.source_mapping(0) != base.source_mapping(1)
        || project.recipe != recipe
        || subset.sources() != paths.get(1..).ok_or("No test subset.")?
    {
        return Err("The subset changed the frozen placement, file order, or full recipe.".into());
    }
    let mut editor = Editor::new(Document::from_stack(&base)?);
    editor.pin_alternate(&base, &subset)?;
    editor.replay_gesture(&[[8.0, 8.0]])?;
    if editor.document().repairs().len() != 1 {
        return Err("The partial stack could not supply a repair.".into());
    }
    Ok(())
}

/// Decode the same command response used by both hosts.
/// # Errors
/// Returns malformed editor state.
fn repair_state(editor: &pancake::retouch::Editor) -> Result<serde_json::Value, String> {
    serde_json::from_str(&editor.state()).map_err(|error| error.to_string())
}

/// Replay combines exact selection bounds, including sparse masks.
/// # Errors
/// Returns incorrect geometry, coverage or selection history.
#[test]
fn precise_retouch_selection() -> Result<(), String> {
    let mut editor = workspace_edit()?;
    editor.select_rectangle(Bounds::new(3, 4, 7, 6)?)?;
    if repair_state(&editor)?.get("selection_bounds")
        != Some(&serde_json::json!([3_i32, 4_i32, 7_i32, 6_i32]))
    {
        return Err("Selection bounds must match the pixels".into());
    }
    edit_command(&mut editor, "workspace-tool", "rectangle", [0.0; 3])?;
    edit_command(&mut editor, "selection-mode", "subtract", [0.0; 3])?;
    editor.replay_gesture(&[[5.0, 5.0], [7.0, 7.0]])?;
    let area = editor
        .document()
        .selection()
        .ok_or("Missing subtracted selection")?;
    if area.at(6, 6) != 0
        || area.at(4, 5) == 0
        || repair_state(&editor)?.get("selection_bounds")
            != Some(&serde_json::json!([3_i32, 4_i32, 7_i32, 6_i32]))
    {
        return Err("Subtract must leave a hole while preserving the outer bounds".into());
    }
    edit_command(&mut editor, "selection-mode", "add", [0.0; 3])?;
    editor.replay_gesture(&[[5.0, 5.0], [7.0, 7.0]])?;
    if editor
        .document()
        .selection()
        .is_none_or(|mask| mask.at(6, 6) == 0)
    {
        return Err("Add did not restore coverage".into());
    }
    Ok(())
}

/// Both hosts supply absolute sizes and the final diameter is stored in image pixels.
/// # Errors
/// Returns a command error or an incorrectly quantized brush size.
#[test]
fn retouch_size_is_bounded_and_rounded() -> Result<(), String> {
    let mut editor = workspace_edit()?;
    for (size, expected) in [(0.5, 1_u16), (10.2, 10), (10.7, 11), (2049.0, 2048)] {
        edit_command(&mut editor, "brush", "size", [size, 0.0, 0.0])?;
        if repair_state(&editor)?.pointer("/brush/diameter") != Some(&expected.into()) {
            return Err(format!("Unexpected brush diameter at {size}"));
        }
    }
    if edit_command(&mut editor, "brush", "size", [f32::NAN, 0.0, 0.0]).is_ok() {
        return Err("Invalid brush size accepted.".into());
    }
    Ok(())
}

/// Escape leaves the area intact, and a new spatial tool needs its own sample.
/// # Errors
/// Returns an invalid gesture or leaked mode.
#[test]
fn exclusive_retouch_gestures() -> Result<(), String> {
    let mut editor = workspace_edit()?;
    editor.pin(1)?;
    editor.select_rectangle(Bounds::new(2, 2, 6, 6)?)?;
    edit_command(&mut editor, "workspace-tool", "clone", [0.0; 3])?;
    edit_command(&mut editor, "sample", "", [2.0, 3.0, 1.0])?;
    editor.replay_gesture(&[[5.0, 5.0]])?;
    if editor
        .document()
        .repairs()
        .last()
        .map(|repair| repair.settings.offset)
        != Some([-768_i32, -512_i32])
    {
        return Err("Missing moving clone origin".into());
    }
    edit_command(&mut editor, "tool", "anchor", [0.0; 3])?;
    edit_command(&mut editor, "dismiss", "", [0.0; 3])?;
    if editor.document().selection().is_none()
        || repair_state(&editor)?.get("sampling") != Some(&false.into())
    {
        return Err("Escape must stop sampling before clearing the selection".into());
    }
    edit_command(&mut editor, "workspace-tool", "heal", [0.0; 3])?;
    if repair_state(&editor)?.get("sampling") != Some(&true.into()) {
        return Err("Heal reused a stale sample".into());
    }
    Ok(())
}

/// Moving across focus planes must update both the pin and its filmstrip ordinal.
/// # Errors
/// Returns stale comparison pixels, a wrong capture, or an unnecessary redraw.
#[test]
fn retouch_auto_source_tracks_local_detail() -> Result<(), String> {
    use pancake::retouch::Update;
    let mut editor = workspace_edit()?;
    let mut sources = Vec::new();
    for (index, right) in [(4, false), (9, true)] {
        let pixels = (0_usize..24 * 16)
            .flat_map(|pixel| {
                let x = pixel % 24;
                let bright = (x >= 12) == right && x.is_multiple_of(2);
                [if bright { 1.0 } else { 0.0 }; 3]
            })
            .collect();
        let image = Arc::new(RgbImage::new(24, 16, pixels)?);
        let donor = editor.admit_source("same name", image, Affine::IDENTITY, Encoding::Linear)?;
        sources.push((index, donor));
    }
    let saved = editor.document().save_point();
    for ((index, donor), x) in sources.iter().zip([5.0, 18.0]) {
        if editor.auto_source([x, 8.0], &sources, false)? != Update::Image
            || editor.pinned_source() != Some(*donor)
            || repair_state(&editor)?.get("active_capture") != Some(&(*index).into())
            || editor.auto_source([x, 9.0], &sources, false)? != Update::State
            || editor.document().save_point() != saved
        {
            return Err("The automatic source did not track local contrast".into());
        }
    }
    let pin = editor.pinned_source();
    if editor.auto_source([80.0, 8.0], &sources, false)? != Update::State
        || editor.pinned_source() != pin
        || editor.auto_source([8.0, 8.0], &[(0, 9999)], false).is_ok()
    {
        return Err("An uncovered or invalid candidate must not replace the active pin".into());
    }
    Ok(())
}

/// The recorded focus plane competes with its immediate neighbors, even at the edges.
/// # Errors
/// Returns an omitted capture or an out-of-range candidate.
#[test]
fn retouch_auto_source_candidates() -> Result<(), String> {
    use pancake::retouch::stack_brush_candidates;
    if stack_brush_candidates(5, Some(0)) != [0, 1, 2]
        || stack_brush_candidates(5, Some(2)) != [2, 1, 3, 0, 4]
        || stack_brush_candidates(5, Some(4)) != [4, 3, 2]
        || stack_brush_candidates(6, None) != [0, 3, 5]
        || !stack_brush_candidates(0, None).is_empty()
    {
        return Err("Incorrect automatic source search bounds".into());
    }
    Ok(())
}

/// A recorded tone gesture affects only the stroke and remains undoable.
/// # Errors
/// Returns unexpected whole-image coverage or preview state.
#[test]
fn paint_retouch_tone() -> Result<(), String> {
    let mut editor = workspace_edit()?;
    edit_command(&mut editor, "workspace-tool", "tone", [0.0; 3])?;
    edit_command(&mut editor, "tone", "exposure", [80.0, 0.0, 0.0])?;
    if editor.preview([24, 16], None)?.1.pixels != editor.original_preview([24, 16], None)?.1.pixels
        || editor.document().can_undo()
    {
        return Err("Recorded settings changed the image before the stroke.".into());
    }
    edit_command(&mut editor, "brush", "size", [3.0, 0.0, 0.0])?;
    editor.replay_gesture(&[[5.0, 5.0]])?;
    edit_command(&mut editor, "inspect-repair", "", [5.0, 5.0, 0.0])?;
    let state = repair_state(&editor)?;
    if state.pointer("/evidence/repair") != Some(&"Tone stroke".into())
        || state.pointer("/history/1") != Some(&"Tone stroke".into())
        || editor.document().repair_at(0, 0).is_some()
    {
        return Err("Tone gesture or history mismatch".into());
    }
    edit_command(&mut editor, "history", "keep:bright", [0.0; 3])?;
    edit_command(&mut editor, "history", "undo", [0.0; 3])?;
    if editor.document().versions().get("bright") != Some(&1)
        || editor.preview([24, 16], None)?.1.pixels
            != editor.original_preview([24, 16], None)?.1.pixels
    {
        return Err("Undo lost the named tone stroke or retained its pixels.".into());
    }
    Ok(())
}

/// Inspection must identify and reuse the actual contributing source.
/// # Errors
/// Returns an incorrect source, revision or cursor location.
#[test]
fn inspect_retouch_source() -> Result<(), String> {
    let mut editor = workspace_edit()?;
    editor.pin(1)?;
    editor.replay_gesture(&[[4.0, 7.0]])?;
    editor.pin(0)?;
    edit_command(&mut editor, "inspect-repair", "", [4.0, 7.0, 0.0])?;
    let state = repair_state(&editor)?;
    if state.pointer("/evidence/source") != Some(&"Far capture".into()) {
        return Err("Inspection omitted the actual contributing source".into());
    }
    edit_command(&mut editor, "reuse-source", "", [4.0, 7.0, 0.0])?;
    if editor.pinned_source() != Some(1) {
        return Err("Expected the contributing source".into());
    }
    if editor.document().revision() != 1 {
        return Err("Inspection changed the document".into());
    }
    Ok(())
}

/// Count storage reads for a downscaled registration of a large original.
#[derive(Debug)]
struct CountedOriginal(Arc<std::sync::atomic::AtomicUsize>);

impl pancake::retouch::RasterBacking for CountedOriginal {
    fn read(&self, _: usize, pixels: &mut [[f32; 3]]) -> Result<(), String> {
        let _before = self.0.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
        pixels.fill([0.75; 3]);
        Ok(())
    }
}

/// Each row of the cubic filter must stay resident for the adjacent preview pixel.
/// # Errors
/// Returns a sampling failure or excessive page traffic.
#[test]
fn retouch_large_original_reuses_filter_rows() -> Result<(), String> {
    use std::sync::atomic::{AtomicUsize, Ordering};
    let reads = Arc::new(AtomicUsize::new(0));
    let base = Arc::new(RgbImage::new(64, 2, vec![0.0; 384])?);
    let mut document = Document::with_encoding(base, Bounds::new(0, 0, 64, 2)?, Encoding::Linear)?;
    let transform = Affine::from_matrix([[1.02, 0.0, 10.5], [0.0, 1.02, 15.5]])?;
    let donor = document.add_backed(
        "Large original",
        (Transform::from(transform), Resampling::Cubic),
        Encoding::Linear,
        [8192, 4096],
        None,
        Box::new(CountedOriginal(Arc::clone(&reads))),
    )?;
    let mut editor = pancake::retouch::Editor::new(document);
    editor.pin_original(donor, 199)?;
    let (_, raster) = editor.comparison_preview([64, 2], None)?;
    let count = reads.load(Ordering::Relaxed);
    if count > 12
        || raster.pixels.len() != 128
        || raster.pixels.iter().any(|p| *p != [191, 191, 191, 255])
    {
        return Err(format!(
            "Two preview rows read {count} donor pages or lost pixels"
        ));
    }
    Ok(())
}

/// A tool click only changes controls unless it removes a visible preview.
/// # Errors
/// Returns unexpected raster work or a stale source.
#[test]
fn retouch_large_original_switches_tools_without_rendering() -> Result<(), String> {
    use pancake::retouch::{Input, Update};
    let mut editor = workspace_edit()?;
    for tool in ["rectangle", "lasso", "clone"] {
        if editor.input(&Input {
            action: "workspace-tool".into(),
            text: tool.into(),
            numbers: [0.0; 3],
            zoom: None,
        })? != Update::State
        {
            return Err(format!("Selecting {tool} needlessly rerendered the result"));
        }
    }
    editor.pin_original(1, 199)?;
    if repair_state(&editor)?.get("mode") != Some(&"selective_detail".into()) {
        return Err("Selecting an original did not arm the stack brush.".into());
    }
    editor.replay_gesture(&[[4.0, 7.0]])?;
    if editor
        .document()
        .repair_at(4, 7)
        .is_none_or(|(_, source, _)| source != 1)
    {
        return Err("The next stroke did not use the chosen original.".into());
    }
    Ok(())
}

/// Panning and previewing should read only the sampled stripes and reuse unchanged pixels.
/// # Errors
/// Returns excessive page traffic, invalid geometry or stale compositing.
#[test]
fn preview_storage_budget() -> Result<(), String> {
    use pancake::retouch::{Editor, Mask, Settings};
    use std::sync::atomic::{AtomicUsize, Ordering};
    let reads = Arc::new(AtomicUsize::new(0));
    let crop = Bounds::new(0, 0, 1024, 256)?;
    let mut doc = Document::new(
        Arc::new(RgbImage::new(1024, 256, vec![0.25; 1024 * 256 * 3])?),
        crop,
    )?;
    let donor = doc.add_backed(
        "Paged",
        Affine::IDENTITY,
        Encoding::Linear,
        [4096, 256],
        None,
        Box::new(CountedOriginal(Arc::clone(&reads))),
    )?;
    doc.apply(
        "layer",
        donor,
        Mode::Pixels,
        Settings::default(),
        Mask::full(crop),
    )?;
    let mut editor = Editor::new(doc);
    editor.pin(donor)?;
    let view = [256, 64];
    let first = editor.preview(view, None)?.1.pixels;
    let layer = reads.swap(0, Ordering::Relaxed);
    let repeated = editor.preview(view, None)?.1.pixels;
    let repeat = reads.swap(0, Ordering::Relaxed);
    let source = editor.comparison_preview(view, None)?.1.pixels;
    let compared = reads.swap(0, Ordering::Relaxed);
    edit_command(&mut editor, "workspace-tool", "clone", [0.0; 3])?;
    edit_command(&mut editor, "sample", "", [2.0, 4.0, 1.0])?;
    let freeze = reads.load(Ordering::Relaxed);
    if first != source
        || repeated != first
        || layer > 64
        || repeat != 0
        || compared > 64
        || freeze != 0
    {
        return Err(format!(
            "Expected one read per visible row and lazy clone. Layer {layer}, repeat {repeat}, source {compared}, freeze {freeze}"
        ));
    }
    Ok(())
}

/// A feathered inverse mask must stay sparse even against the edge of a crop.
/// # Errors
/// Returns lost coverage, incorrect edge rounding or full-canvas allocation.
#[test]
fn sparse_inverted_feather() -> Result<(), String> {
    use pancake::retouch::{Mask, Refinement};
    let crop = Bounds::new(5, 7, 512, 512)?;
    let mut mask = Mask::empty(crop);
    mask.set(5, 7, u16::MAX)?;
    mask.invert();
    let result = mask.refine(1, Refinement::Feather)?;
    if result.at(5, 7) != 49151 || result.at(500, 500) != u16::MAX || result.bytes() > 8192 {
        return Err(format!(
            "Feather must preserve implicit fill and edge rounding, got {} bytes",
            result.bytes()
        ));
    }
    Ok(())
}

/// Critical vertices after the old 512-sample cutoff must survive selection.
/// # Errors
/// Returns a rejected lasso or a lost corner.
#[test]
fn precise_long_lasso() -> Result<(), String> {
    let mut editor = workspace_edit()?;
    edit_command(&mut editor, "workspace-tool", "lasso", [0.0; 3])?;
    let mut path = vec![[1.0, 1.0], [22.0, 1.0], [22.0, 14.0], [1.0, 14.0]];
    for i in 0..510_u16 {
        path.push([1.0, 14.0 - f32::from(i) / 40.0]);
    }
    editor.replay_gesture(&path)?;
    if editor
        .document()
        .selection()
        .is_none_or(|area| area.at(19, 3) == 0)
    {
        return Err("Lasso discarded the top-right vertex".into());
    }
    Ok(())
}

/// A repeated identical pen sample must not request an expensive unchanged raster.
/// # Errors
/// Returns an input or preview mismatch.
#[test]
fn incremental_gesture_matches_replay() -> Result<(), String> {
    use pancake::retouch::{Input, Update};
    let mut editor = workspace_edit()?;
    editor.pin(1)?;
    let mut samples = Vec::new();
    let mut last = Vec::new();
    for (action, x, p) in [("down", 2.0, 0.3), ("move", 7.0, 0.7), ("move", 15.0, 1.0)] {
        edit_command(&mut editor, action, "", [x, 5.0, p])?;
        samples.push(Dab::at(x, 5.0, p)?);
        last = editor.preview([24, 16], None)?.1.pixels;
    }
    let duplicate = editor.input(&Input {
        action: "move".into(),
        text: String::new(),
        numbers: [15.0, 5.0, 1.0],
        zoom: None,
    })?;
    edit_command(&mut editor, "up", "", [15.0, 5.0, 1.0])?;
    let mut brush = Brush::hard(36);
    brush.hardness = 39321;
    let expected = brush.rasterize(editor.document().crop(), &samples)?;
    let actual = editor
        .document()
        .repairs()
        .first()
        .ok_or("Missing stroke")?
        .mask
        .clone();
    if duplicate != Update::State
        || editor.preview([24, 16], None)?.1.pixels != last
        || (0..16).any(|y| (0..24).any(|x| actual.at(x, y) != expected.at(x, y)))
    {
        return Err("Duplicate input, draft or stamp spacing changed".into());
    }
    Ok(())
}

/// First use can occur in any order. Earlier durable files must keep their identities.
/// # Errors
/// Returns unexpected donor retention, lost redo history or corrupt recovery.
#[test]
fn checkpoint_uses_only_authored_capture_dependencies() -> Result<(), String> {
    let mut editor = workspace_edit()?;
    let second = editor.add_donor(
        "Near",
        Arc::new(RgbImage::new(24, 16, vec![0.35; 24 * 16 * 3])?),
        Affine::IDENTITY,
        Encoding::Linear,
    )?;
    let captures = [1, second];
    editor.pin(second)?;
    editor.replay_gesture(&[[12.0, 8.0]])?;
    let first = editor.recovery_snapshot(captures.into_iter());
    if first.asset_count() != 2 {
        return Err("Retained a donor that was only browsed.".into());
    }
    let mut files = vec![Vec::new(); 3];
    for (index, file) in files.iter_mut().take(2).enumerate() {
        first.write_asset(index, file)?;
    }
    editor.pin(1)?;
    editor.replay_gesture(&[[6.0, 4.0]])?;
    let expected = editor.document().render()?;
    edit_command(&mut editor, "history", "undo", [0.0; 3])?;
    let next = editor.recovery_snapshot(captures.into_iter());
    let mut header = Vec::new();
    next.write_checkpoint(&mut header)?;
    next.write_asset(2, files.last_mut().ok_or("Missing test file")?)?;
    let restore = |chunks: &[Vec<u8>]| {
        Document::read_checkpoint_backed(
            header.as_slice(),
            |index| {
                chunks
                    .get(index)
                    .map(Vec::as_slice)
                    .ok_or_else(|| "Missing chunk".to_owned())
            },
            |_, _| Err("Small assets should remain resident".into()),
        )
    };
    let mut restored = restore(&files)?;
    if !restored.redo() || restored.render()?.samples() != expected.samples() {
        return Err("A later checkpoint changed the identity of a prior donor.".into());
    }
    let _removed = files.last_mut().and_then(Vec::pop);
    if restore(&files).is_ok() {
        return Err("Accepted a truncated recovery asset.".into());
    }
    Ok(())
}

/// Compare sparse extrema and the two rounded feather passes with a dense reference.
/// # Errors
/// Returns a difference at the crop, tile boundary, or implicit fill.
#[test]
fn sparse_refinement_matches_dense_reference() -> Result<(), String> {
    use pancake::retouch::{Mask, Refinement};
    let crop = Bounds::new(60, 62, 72, 70)?;
    let mut mask = Mask::empty(crop);
    for x in 62..70 {
        for y in 63..72 {
            mask.set(x, y, if y == 66 { 12345 } else { u16::MAX })?;
        }
    }
    mask.set(131, 131, 32000)?;
    for operation in [Refinement::Feather, Refinement::Grow, Refinement::Contract] {
        for radius in [1_u16, 4, 64] {
            mask.invert();
            let result = mask.refine(radius, operation)?;
            let r = usize::from(radius);
            let reduce = |values: Vec<u16>| -> Result<u16, String> {
                match operation {
                    Refinement::Grow => values
                        .into_iter()
                        .max()
                        .ok_or_else(|| "Empty support".into()),
                    Refinement::Contract => values
                        .into_iter()
                        .min()
                        .ok_or_else(|| "Empty support".into()),
                    Refinement::Feather => {
                        let count =
                            u32::try_from(values.len()).map_err(|error| error.to_string())?;
                        let sum = values.into_iter().map(u32::from).sum::<u32>();
                        u16::try_from(sum.checked_div(count).ok_or("Empty support")?)
                            .map_err(|error| error.to_string())
                    }
                }
            };
            for x in [60_usize, 63, 64, 70, 100, 127, 128, 131] {
                for y in [62_usize, 63, 67, 73, 126, 129, 131] {
                    let mut rows = Vec::new();
                    for row in y.saturating_sub(r).max(62)..=y.saturating_add(r).min(131) {
                        rows.push(reduce(
                            (x.saturating_sub(r).max(60)..=x.saturating_add(r).min(131))
                                .map(|column| mask.at(column, row))
                                .collect(),
                        )?);
                    }
                    if result.at(x, y) != reduce(rows)? {
                        return Err(format!(
                            "{operation:?} at {x},{y} differs from the dense filter."
                        ));
                    }
                }
            }
        }
    }
    Ok(())
}

/// Compare cached and cold display bytes through a continuing stroke and a fork.
/// # Errors
/// Returns stale display pages on commit, cancellation, undo or a new branch.
#[test]
fn retouch_tile_cache_matches_fresh_composite() -> Result<(), String> {
    use pancake::retouch::Editor;
    let crop = Bounds::new(5, 7, 384, 144)?;
    let image = |value| RgbImage::new(384, 144, vec![value; 384 * 144 * 3]).map(Arc::new);
    let mut doc = Document::new(image(0.25)?, crop)?;
    let donor = doc.add_donor("Near capture", image(0.75)?, Affine::IDENTITY)?;
    let mut editor = Editor::new(doc);
    editor.pin(donor)?;
    let grid = [192, 72];
    let check = |editor: &Editor| -> Result<(), String> {
        if editor.preview(grid, None)?.1.pixels != editor.committed_preview(grid)?.pixels {
            return Err("The visible result differed from a fresh render.".into());
        }
        Ok(())
    };
    check(&editor)?;
    for (action, x) in [
        ("down", 18.0),
        ("move", 99.0),
        ("move", 208.0),
        ("move", 351.0),
    ] {
        edit_command(&mut editor, action, "", [x, 66.0, 1.0])?;
        let _draft = editor.preview(grid, None)?;
    }
    edit_command(&mut editor, "up", "", [351.0, 66.0, 1.0])?;
    check(&editor)?;
    edit_command(&mut editor, "history", "undo", [0.0; 3])?;
    check(&editor)?;
    editor.replay_gesture(&[[301.0, 110.0]])?;
    check(&editor)?;
    edit_command(&mut editor, "down", "", [70.0, 70.0, 1.0])?;
    let _draft = editor.preview(grid, None)?;
    edit_command(&mut editor, "cancel", "", [0.0; 3])?;
    check(&editor)
}

/// Render an opaque repair on a one-row stack with an explicit detail scale.
/// # Errors
/// Returns invalid test geometry or a failed render.
fn brush_strip(
    stack: &[[f32; 3]],
    source: &[[f32; 3]],
    mode: Mode,
    encoding: Encoding,
) -> Result<Document, String> {
    use pancake::retouch::{Mask, Settings};
    let crop = Bounds::new(0, 0, stack.len(), 1)?;
    let image =
        |row: &[[f32; 3]]| RgbImage::new(row.len(), 1, row.as_flattened().to_vec()).map(Arc::new);
    let mut document = Document::with_encoding(image(stack)?, crop, encoding)?;
    let donor =
        document.add_with_encoding("Aligned", image(source)?, Affine::IDENTITY, encoding)?;
    let settings = Settings {
        radius: 1,
        ..Settings::default()
    };
    document.apply("Paint", donor, mode, settings, Mask::full(crop))?;
    Ok(document)
}

/// An in-focus edge shared by both images must never be sharpened on repaint.
/// # Errors
/// Returns a changed sample or a failed render.
#[test]
fn brush_identical_registered_detail_is_unchanged() -> Result<(), String> {
    let row = [[0.01, 0.02, 0.03], [0.45, 0.32, 0.19], [1.0, 0.95, 0.84]];
    for mode in [
        Mode::SelectiveDetail,
        Mode::Detail,
        Mode::Seamless,
        Mode::Heal,
        Mode::Luminance,
        Mode::Color,
        Mode::Pixels,
        Mode::Lighten,
        Mode::Darken,
        Mode::Clone,
        Mode::Restore,
    ] {
        let document = brush_strip(&row, &row, mode, Encoding::Encoded)?;
        if document.render()?.samples() != row.as_flattened() {
            return Err(format!("{mode:?} changed a matching edge"));
        }
    }
    Ok(())
}

/// A sharp source over a blurred boundary should resolve detail without a black rim
/// or a bright fringe, even after overlapping strokes and at a crop boundary.
/// # Errors
/// Returns a failed render, contrast overshoot or missing texture.
#[test]
fn brush_edge_stays_between_source_and_result() -> Result<(), String> {
    let stack = [0.03, 0.20, 0.55, 0.80, 0.82].map(|v| [v; 3]);
    let source = [0.02, 0.02, 0.85, 0.87, 0.89].map(|v| [v; 3]);
    for encoding in [Encoding::Linear, Encoding::Encoded] {
        for mode in [
            Mode::Seamless,
            Mode::Heal,
            Mode::SelectiveDetail,
            Mode::Detail,
            Mode::Luminance,
            Mode::Color,
            Mode::Pixels,
            Mode::Lighten,
            Mode::Darken,
        ] {
            let mut document = brush_strip(&stack, &source, mode, encoding)?;
            for pass in 1_u8..=2 {
                let result = document.render()?;
                for ((&value, &before), &sample) in result
                    .samples()
                    .iter()
                    .zip(stack.as_flattened())
                    .zip(source.as_flattened())
                {
                    if !(before.min(sample) - 1e-6..=before.max(sample) + 1e-6).contains(&value) {
                        return Err(format!(
                            "{mode:?} pass {pass} gave {value} outside {before} and {sample}"
                        ));
                    }
                }
                if mode == Mode::Detail && result.samples().get(6).is_none_or(|v| *v <= 0.6) {
                    return Err("Texture failed to bring back the edge.".into());
                }
                if pass == 1 {
                    document.paint(
                        "Repaint",
                        1,
                        mode,
                        Brush::hard(12),
                        &[Dab::at(2.0, 0.0, 1.0)?],
                    )?;
                }
            }
        }
    }
    Ok(())
}

/// Replace the stack's fine detail while retaining its own broad brightness.
/// # Errors
/// Returns a missing or incorrect local tone match.
#[test]
fn brush_texture_replaces_existing_detail_at_the_requested_scale() -> Result<(), String> {
    let stack = [0.4, 0.52, 0.58].map(|v| [v; 3]);
    let source = [0.65, 0.85, 0.9].map(|v| [v; 3]);
    let document = brush_strip(&stack, &source, Mode::Detail, Encoding::Linear)?;
    let center =
        document.render_region(Bounds::new(1, 0, 1, 1)?, pancake::retouch::View::Result)?;
    // Source detail is 0.85 - 0.80, destination shading is 0.50.
    if center
        .image
        .samples()
        .iter()
        .any(|&v| (v - 0.55).abs() > 1e-6)
    {
        return Err(format!(
            "Wrong texture transfer {:?}",
            center.image.samples()
        ));
    }
    Ok(())
}

/// Transferring one color component must not generate clipped shadows or highlights.
/// # Errors
/// Returns a failed render, lost luminance or out-of-range channel.
#[test]
fn brush_color_transfer_preserves_brightness_in_gamut() -> Result<(), String> {
    let color = [[0.90, 0.10, 0.10]; 2];
    let gray = [[0.04; 3], [0.95; 3]];
    for (mode, base, donor) in [(Mode::Color, gray, color), (Mode::Luminance, color, gray)] {
        let document = brush_strip(&base, &donor, mode, Encoding::Linear)?;
        let result = document.render()?;
        for (&[r, g, b], [target, ..]) in result.samples().as_chunks::<3>().0.iter().zip(gray) {
            let light = r.mul_add(0.2126, g.mul_add(0.7152, b * 0.0722));
            if (light - target).abs() > 1e-6
                || [r, g, b].iter().any(|v| !(0.0..=1.0).contains(v))
                || r <= g
            {
                return Err(format!("{mode:?} produced {r} {g} {b} at {target}"));
            }
        }
    }
    Ok(())
}

/// Red and green can change in opposite directions while brightness barely moves.
/// # Errors
/// Returns a false brightness edge from independent channel corrections.
#[test]
fn brush_colored_edges_do_not_overshoot_luminance() -> Result<(), String> {
    let stack = [[0.5; 3]; 3];
    let source = [[0.5, 0.2, 0.5], [0.85, 0.40, 0.5], [0.5, 0.2, 0.5]];
    let light = |[r, g, b]: [f32; 3]| r.mul_add(0.2126, g.mul_add(0.7152, b * 0.0722));
    for mode in [
        Mode::SelectiveDetail,
        Mode::Detail,
        Mode::Seamless,
        Mode::Heal,
    ] {
        let result = brush_strip(&stack, &source, mode, Encoding::Linear)?.render()?;
        for ((&pixel, before), sample) in result
            .samples()
            .as_chunks::<3>()
            .0
            .iter()
            .zip(stack)
            .zip(source)
        {
            let (a, b) = (light(before), light(sample));
            if !(a.min(b) - 1e-6..=a.max(b) + 1e-6).contains(&light(pixel)) {
                return Err(format!("{mode:?} made a false edge at {pixel:?}"));
            }
        }
    }
    Ok(())
}

/// One covered pixel cannot establish a detail residual or a shading difference.
/// # Errors
/// Returns an unmeasured brightness change on the edge of a donor.
#[test]
fn brush_insufficient_support_preserves_input() -> Result<(), String> {
    for mode in [
        Mode::SelectiveDetail,
        Mode::Detail,
        Mode::Seamless,
        Mode::Heal,
    ] {
        let stack = [[0.1; 3], [0.3; 3]];
        let document = brush_strip(&stack, &[[0.9; 3]], mode, Encoding::Encoded)?;
        if document.render()?.samples() != stack.as_flattened() {
            return Err(format!(
                "{mode:?} copied brightness without matching neighbors"
            ));
        }
    }
    Ok(())
}

/// Render an actual brush stroke, then verify the live preview, committed result,
/// and reopened project all agree on which details to transfer.
/// # Errors
/// Returns a bad fixture, inconsistent replay or preview error.
fn selective_stroke(
    stack: &[f32],
    source: &[f32],
    effect: Option<&str>,
    radius: Option<f32>,
) -> Result<Vec<f32>, String> {
    use pancake::retouch::Editor;
    let crop = Bounds::new(0, 0, stack.len(), 9)?;
    let image = |values: &[f32]| {
        let row: Vec<_> = values.iter().flat_map(|v| [*v; 3]).collect();
        RgbImage::new(values.len(), 9, row.repeat(9)).map(Arc::new)
    };
    let mut doc = Document::with_encoding(image(stack)?, crop, Encoding::Linear)?;
    let id = doc.add_with_encoding("Source", image(source)?, Affine::IDENTITY, Encoding::Linear)?;
    let mut editor = Editor::new(doc);
    editor.pin_original(id, 0)?;
    if let Some(mode) = effect {
        edit_command(&mut editor, "mode", mode, [0.0; 3])?;
    }
    if let Some(scale) = radius {
        edit_command(&mut editor, "brush", "radius", [scale, 0.0, 0.0])?;
    }
    edit_command(&mut editor, "brush", "size", [64.0, 0.0, 0.0])?;
    edit_command(&mut editor, "brush", "hardness", [100.0, 0.0, 0.0])?;
    let point = [4.0, 4.0, 1.0];
    edit_command(&mut editor, "down", "", point)?;
    let draft = editor.preview([64, 9], None)?.1;
    edit_command(&mut editor, "up", "", point)?;
    let doc = Document::open(&editor.document().save()?)?;
    let image = doc.render()?;
    let center = Bounds::new(3, 4, 3, 1)?;
    let part = doc.render_region(center, pancake::retouch::View::Result)?;
    let offset = stack.len().saturating_mul(4);
    let first = offset.saturating_add(3).saturating_mul(3);
    if image.samples().get(first..first.saturating_add(9)) != Some(part.image.samples())
        || Editor::new(doc).committed_preview([64, 9])?.pixels != draft.pixels
    {
        return Err("Brush preview and saved result differ.".into());
    }
    Ok(image
        .samples()
        .as_chunks::<3>()
        .0
        .iter()
        .skip(offset)
        .take(stack.len())
        .map(|[r, _, _]| *r)
        .collect())
}

/// A single stroke should sharpen a soft feature and preserve an adjacent focused one.
/// # Errors
/// Returns a lost feature, sharpened halo, or changed legacy Texture behavior.
#[test]
fn selective_detail_only_recovers_sharper_features() -> Result<(), String> {
    let mut stack = [0.25; 21];
    let mut source = stack;
    stack[3] = 0.33;
    stack[4] = 0.38;
    stack[5] = 0.33;
    source[4] = 0.8;
    stack[16] = 0.8;
    source[15] = 0.33;
    source[16] = 0.38;
    source[17] = 0.33;
    let result = selective_stroke(&stack, &source, None, None)?;
    if result.get(4).is_none_or(|v| *v < 0.60 || *v > 0.80) || result.get(10..) != stack.get(10..) {
        return Err(format!(
            "Default brush lost or exaggerated detail: {result:?}"
        ));
    }
    let legacy = selective_stroke(&stack, &source, Some("detail"), None)?;
    if legacy.get(16).is_none_or(|v| *v >= 0.7) {
        return Err("Existing Texture recordings must still replace softer detail.".into());
    }
    Ok(())
}

/// Exposure changes, ramps, weak fluctuations and shifted edges are not evidence of focus.
/// # Errors
/// Returns a spurious change to the stack.
#[test]
fn selective_detail_rejects_noise_and_misalignment() -> Result<(), String> {
    let flat = [0.4; 9];
    let edge = [0.1, 0.1, 0.1, 0.1, 0.9, 0.9, 0.9, 0.9, 0.9];
    for (base, source) in [
        (
            flat,
            [0.401, 0.399, 0.4, 0.401, 0.399, 0.4, 0.401, 0.399, 0.4],
        ),
        (flat, [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]),
        (edge.map(|v| v * 0.6), edge),
        (edge, [0.1, 0.1, 0.1, 0.1, 0.1, 0.9, 0.9, 0.9, 0.9]),
        (edge, [0.2, 0.2, 0.2, 0.35, 0.65, 0.8, 0.8, 0.8, 0.8]),
    ] {
        let result = selective_stroke(&base, &source, None, None)?;
        if result != base {
            return Err(format!("Unexpected detail from {source:?}: {result:?}"));
        }
    }
    Ok(())
}

/// A single hot pixel on a flat donor is not a resolved feature.
/// # Errors
/// Returns a spurious bright speck from the automatic source.
#[test]
fn selective_detail_rejects_a_hot_pixel() -> Result<(), String> {
    let crop = Bounds::new(0, 0, 9, 9)?;
    let stack = Arc::new(RgbImage::new(9, 9, vec![0.2; 243])?);
    let mut editor = pancake::retouch::Editor::new(Document::new(Arc::clone(&stack), crop)?);
    let mut samples = vec![0.2; 243];
    samples.get_mut(120..123).ok_or("Missing center")?.fill(0.9);
    let id = editor.add_donor(
        "Noise",
        Arc::new(RgbImage::new(9, 9, samples)?),
        Affine::IDENTITY,
        Encoding::Linear,
    )?;
    editor.pin_original(id, 0)?;
    editor.replay_gesture(&[[4.0, 4.0]])?;
    if editor.document().render()?.samples() != stack.samples() {
        return Err("Hot pixel copied as focused detail".into());
    }
    Ok(())
}

/// Widening the brush scale should recover more of a broad feature.
/// # Errors
/// Returns an ineffective scale adjustment.
#[test]
fn selective_detail_respects_the_smallest_scales() -> Result<(), String> {
    let stack = [0.25; 9];
    let source = [0.25, 0.25, 0.25, 0.45, 0.8, 0.45, 0.25, 0.25, 0.25];
    let fine = selective_stroke(&stack, &source, None, Some(1.0))?;
    let wide = selective_stroke(&stack, &source, None, Some(2.0))?;
    if fine.get(4).ok_or("Missing fine detail")? >= wide.get(4).ok_or("Missing wide detail")? {
        return Err("Detail scale did not change the recovered feature.".into());
    }
    Ok(())
}

/// A broad dab must recover the entire focused antenna and its dark margins,
/// even where the stack is already fairly sharp, without copying a soft foreground.
/// # Errors
/// Returns residual halos, lost highlights or damage to the sharp foreground.
#[test]
fn selective_detail_recovers_antenna_and_protects_foreground() -> Result<(), String> {
    let mut stack = [0.02; 25];
    let mut source = stack;
    stack[2..7].copy_from_slice(&[0.065, 0.38, 0.42, 0.38, 0.065]);
    source[2..7].copy_from_slice(&[0.02, 0.42, 0.46, 0.42, 0.02]);
    stack[15..18].fill(0.7);
    source[12..21].copy_from_slice(&[0.04, 0.09, 0.17, 0.26, 0.3, 0.26, 0.17, 0.09, 0.04]);
    let result = selective_stroke(&stack, &source, None, None)?;
    for ((&before, &target), &after) in stack.iter().zip(&source).zip(&result).take(8) {
        if (after - target).abs() > 0.2_f32.mul_add((before - target).abs(), 1e-6) {
            return Err(format!("Incomplete antenna repair: {result:?}"));
        }
    }
    if result.get(12..) != stack.get(12..) {
        return Err(format!("Copied defocused foreground: {result:?}"));
    }
    Ok(())
}

/// Switching between two originals should not resample either display grid.
/// # Errors
/// Returns a stale frame, a lost zoom crop or extra reads from a paged original.
#[test]
fn retouch_comparison_reuses_recent_sources_at_both_scales() -> Result<(), String> {
    use std::sync::atomic::{AtomicUsize, Ordering};
    let reads = Arc::new(AtomicUsize::new(0));
    let image = Arc::new(RgbImage::new(512, 256, vec![0.25; 512 * 256 * 3])?);
    let mut document = Document::with_encoding(
        Arc::clone(&image),
        Bounds::new(0, 0, 512, 256)?,
        Encoding::Linear,
    )?;
    let near = document.add_backed(
        "Photo",
        Affine::IDENTITY,
        Encoding::Linear,
        [512, 256],
        None,
        Box::new(CountedOriginal(Arc::clone(&reads))),
    )?;
    let far = document.add_with_encoding("Photo", image, Affine::IDENTITY, Encoding::Linear)?;
    let mut editor = pancake::retouch::Editor::new(document);
    let detail = Bounds::new(100, 100, 90, 90)?;
    for (donor, byte) in [(near, 191), (far, 64), (near, 191)] {
        editor.pin(donor)?;
        for region in [None, Some(detail)] {
            let (_, raster) = editor.comparison_preview([256, 128], region)?;
            if raster.size
                != if region.is_some() {
                    [90, 90]
                } else {
                    [256, 128]
                }
                || raster.pixels.iter().any(|p| *p != [byte, byte, byte, 255])
            {
                return Err("Stale source or scale".into());
            }
        }
        if donor == far {
            reads.store(0, Ordering::Relaxed);
        }
    }
    if reads.load(Ordering::Relaxed) != 0 {
        return Err("Revisiting a recent source reread the full image".into());
    }
    Ok(())
}

/// A cold parallel preview must use the exact registered samples, including
/// uncovered margins and incomplete final bands.
/// # Errors
/// Returns an inconsistent preview or sampling error.
#[test]
fn large_comparison_matches_registered_donor() -> Result<(), String> {
    use num_traits::ToPrimitive as _;
    let size = [607, 451];
    let bounds = Bounds::new(0, 0, size[0], size[1])?;
    let base = Arc::new(RgbImage::new(size[0], size[1], vec![0.5; 607 * 451 * 3])?);
    let mut document = Document::with_encoding(base, bounds, Encoding::Linear)?;
    let data = (0..607 * 451)
        .flat_map(|index: usize| {
            let byte = u8::try_from(index % 251).unwrap_or_default();
            [f32::from(byte) / 255.0; 3]
        })
        .collect();
    let donor = document.add_with_encoding(
        "Registered",
        Arc::new(RgbImage::new(size[0], size[1], data)?),
        (
            Transform::from(Affine::from_matrix([[1.0, 0.0, -2.3], [0.0, 1.0, 1.25]])?),
            Resampling::Cubic,
        ),
        Encoding::Linear,
    )?;
    let mut editor = pancake::retouch::Editor::new(document);
    editor.pin(donor)?;
    let (_, raster) = editor.comparison_preview([607, 451], None)?;
    for y in [0_u16, 31, 32, 224, 448, 450] {
        for x in [0_u16, 3, 250, 606] {
            let sample = editor
                .document()
                .donor_sample(donor, [f32::from(x), f32::from(y)])?
                .unwrap_or_default();
            let byte = (255.0 * sample[0])
                .round()
                .to_u8()
                .ok_or("Invalid sample")?;
            let index = usize::from(y)
                .saturating_mul(607)
                .saturating_add(usize::from(x));
            if raster.pixels.get(index) != Some(&[byte, byte, byte, 255]) {
                return Err(format!("Wrong registered pixel at {x},{y}"));
            }
        }
    }
    Ok(())
}

/// The middle of a narrow, evenly colored antenna has no one-pixel contrast.
/// Two stronger boundaries on opposite sides still identify it as part of the repair.
/// # Errors
/// Returns an incomplete or hollow repair.
#[test]
fn selective_detail_fills_a_resolved_ridge() -> Result<(), String> {
    let stack = [0.02, 0.02, 0.075, 0.38, 0.38, 0.38, 0.075, 0.02, 0.02];
    let source = [0.02, 0.02, 0.02, 0.42, 0.42, 0.42, 0.02, 0.02, 0.02];
    let result = selective_stroke(&stack, &source, None, None)?;
    if result
        .get(3..6)
        .is_none_or(|ridge| ridge.iter().any(|&v| v < 0.41))
    {
        return Err(format!("Hollow ridge: {result:?}"));
    }
    Ok(())
}
