//! Presentation for the retained bracket and spatial quality evidence.

use std::fmt::Write as _;
use std::rc::Rc;

use pancake::job::{QualityRegion, ReviewFrame, ReviewSamples, StackReview};
use slint::{ModelRc, SharedString, VecModel};
use slint_interpreter::{ComponentInstance, Struct, Value};

use crate::presentation::{UiResult, ordinal, text};

/// Publish advisory rows for the exact stack result.
///
/// # Errors
/// Returns an invalid workspace binding or a report that exceeds its bounded coordinate space.
pub fn publish(
    window: &ComponentInstance,
    review: Option<&StackReview>,
    original: impl Fn(usize) -> Option<String>,
) -> UiResult {
    let guide = review.map(|report| report.guide(&original, None));
    let mut frames = Vec::new();
    let mut groups = Vec::new();
    let mut regions = Vec::new();
    if let Some(guide) = &guide {
        for frame in &guide.frames {
            frames.push(frame_row(frame)?);
        }
        for group in &guide.groups {
            let start = group.first.saturating_sub(1);
            let end = group.last;
            let range = if group.first == end {
                title(&original, start)
            } else {
                format!("Frames {}–{}", group.first, end)
            };
            let members = frames
                .get(start..end)
                .ok_or("Invalid placement group.")?
                .to_vec();
            groups.push(row([
                ("first", i32::try_from(start)?.into()),
                (
                    "title",
                    SharedString::from(format!("{range} · {}", group.placement)).into(),
                ),
                (
                    "reason",
                    SharedString::from(format!("{} {}", group.reason, group.advice)).into(),
                ),
                ("members", ModelRc::new(VecModel::from(members)).into()),
            ]));
        }
        if let Some(quality) = review.and_then(|r| r.quality.as_ref()) {
            for (index, (region, area)) in quality.regions.iter().zip(&guide.areas).enumerate() {
                regions.push(region_row(index, region, area.observation, &original)?);
            }
        }
    }
    let brightness = guide.as_ref().map_or(0, |g| g.brightness_count);
    window.set_property("brightness-count", i32::try_from(brightness)?.into())?;
    let count = guide.as_ref().map_or(0, |g| g.placement_count);
    window.set_property("placement-count", i32::try_from(count)?.into())?;
    text(
        window,
        "quality-summary",
        guide.as_ref().map_or("", |g| g.summary.as_str()),
    )?;
    text(
        window,
        "quality-guidance",
        guide.as_ref().map_or("", |g| g.guidance),
    )?;
    text(
        window,
        "quality-definitions",
        guide.as_ref().map_or("", |g| g.definitions),
    )?;
    for (name, rows) in [
        ("quality-frames", frames),
        ("quality-groups", groups),
        ("quality-regions", regions),
    ] {
        window.set_property(name, ModelRc::new(VecModel::from(rows)).into())?;
    }
    samples(window, None, None)
}

/// Keep a single bounded grid for the selected result. Discard it on every result switch.
/// # Errors
/// Returns a missing review binding or invalid saved ordinal.
pub fn samples(
    window: &ComponentInstance,
    review: Option<&StackReview>,
    grid: Option<ReviewSamples>,
) -> UiResult {
    let grid = grid.filter(|g| g.raster().is_some()).map(Rc::new);
    let count = review.map_or(0, |r| r.frames.len());
    let source = grid.clone();
    window.set_callback("review-mask", move |args| {
        let image = source
            .as_deref()
            .zip(ordinal(args.first()).ok())
            .and_then(|(g, i)| mask(g, i))
            .unwrap_or_default();
        image.into()
    })?;
    let leaders: Vec<i32> = review
        .and_then(|r| r.quality.as_ref())
        .into_iter()
        .flat_map(|q| &q.regions)
        .map(|region| leader(grid.as_deref(), count, region.bounds))
        .collect();
    window.set_property(
        "quality-leaders",
        ModelRc::new(VecModel::from(leaders)).into(),
    )?;
    window.set_property("has-review-samples", grid.is_some().into())?;
    window.set_callback("review-leader", move |args| {
        let bounds = args
            .iter()
            .map(|v| ordinal(Some(v)))
            .collect::<UiResult<Vec<_>>>();
        let found = bounds
            .ok()
            .and_then(|b| b.try_into().ok())
            .map_or(-1_i32, |b| leader(grid.as_deref(), count, b));
        found.into()
    })?;
    Ok(())
}

/// Zero-based index in the retained bracket, never an ordinal in today's filmstrip.
fn leader(grid: Option<&ReviewSamples>, count: usize, bounds: [usize; 4]) -> i32 {
    grid.and_then(|g| g.leader(bounds))
        .filter(|&i| i < count)
        .and_then(|i| i32::try_from(i).ok())
        .unwrap_or(-1)
}

/// Generate only the selected source's translucent, sample-resolution overlay.
fn mask(grid: &ReviewSamples, index: usize) -> Option<slint::Image> {
    let ([width, height], sources) = grid.raster()?;
    let mut pixels = slint::SharedPixelBuffer::<slint::Rgba8Pixel>::new(
        u32::try_from(width).ok()?,
        u32::try_from(height).ok()?,
    );
    for (pixel, &frame) in pixels.make_mut_slice().iter_mut().zip(sources) {
        if frame != u16::MAX && usize::from(frame) == index {
            *pixel = slint::Rgba8Pixel::new(255, 255, 255, 145);
        }
    }
    Some(slint::Image::from_rgba8(pixels))
}

/// Resolve an action against the same report that created its row.
///
/// # Errors
/// Returns an unavailable region or invalid saved bounds.
pub fn area(review: Option<&StackReview>, index: usize) -> UiResult<[usize; 4]> {
    let review = review.ok_or("The stack quality report is unavailable.")?;
    let &QualityRegion {
        bounds: [x, y, width, height],
        ..
    } = review
        .quality
        .as_ref()
        .and_then(|quality| quality.regions.get(index))
        .ok_or("That quality finding is no longer available.")?;
    let [canvas_width, canvas_height] = review.canvas;
    if width == 0
        || height == 0
        || x.saturating_add(width) > canvas_width
        || y.saturating_add(height) > canvas_height
    {
        return Err("The quality finding is outside the retained canvas.".into());
    }
    Ok([x, y, width, height])
}

/// Pair filenames with the immutable, one-based order of the report.
fn title(original: &impl Fn(usize) -> Option<String>, index: usize) -> String {
    let number = index.saturating_add(1);
    original(index).map_or_else(
        || format!("Frame {number}"),
        |name| format!("{number} · {name}"),
    )
}

/// Format available evidence while preserving the difference between zero and unavailable.
///
/// # Errors
/// Returns a frame ordinal which cannot be represented by Slint.
fn frame_row(frame: &ReviewFrame) -> UiResult<Value> {
    let title = frame.name.as_ref().map_or_else(
        || format!("Frame {}", frame.number),
        |name| format!("{} · {name}", frame.number),
    );
    let reference = frame
        .reference
        .map_or(Ok(-1_i32), |n| i32::try_from(n.saturating_sub(1)))?;
    Ok(row([
        (
            "index",
            i32::try_from(frame.number.saturating_sub(1))?.into(),
        ),
        ("title", SharedString::from(title).into()),
        ("placement", SharedString::from(frame.placement).into()),
        ("reason", SharedString::from(frame.reason).into()),
        ("reference", reference.into()),
        ("metrics", SharedString::from(frame.metrics.as_str()).into()),
        (
            "advisory",
            SharedString::from(frame.advisory.as_str()).into(),
        ),
    ]))
}

/// Format a spatial finding with bounds and an original worth inspecting.
///
/// # Errors
/// Returns coordinates which cannot be represented by Slint.
fn region_row(
    index: usize,
    region: &QualityRegion,
    evidence: &str,
    original: &impl Fn(usize) -> Option<String>,
) -> UiResult<Value> {
    let [x, y, width, height] = region.bounds;
    let mut detail = evidence.to_owned();
    if let [a, b] = region.related_frames.as_slice() {
        write!(
            detail,
            " Compare {} and {}.",
            title(original, *a),
            title(original, *b)
        )?;
    }
    write!(
        detail,
        " Strongest sampled detail in {}.",
        title(original, region.donor)
    )?;
    let related = |position| -> UiResult<i32> {
        Ok(region
            .related_frames
            .get(position)
            .copied()
            .map(i32::try_from)
            .transpose()?
            .unwrap_or(-1_i32))
    };
    Ok(row([
        ("index", i32::try_from(index)?.into()),
        ("title", SharedString::from(region.issue.label()).into()),
        (
            "place",
            SharedString::from(format!("Column {x}, row {y}, {width} × {height} px")).into(),
        ),
        ("detail", SharedString::from(detail).into()),
        ("donor", i32::try_from(region.donor)?.into()),
        ("earlier", related(0)?.into()),
        ("later", related(1)?.into()),
        ("x", i32::try_from(x)?.into()),
        ("y", i32::try_from(y)?.into()),
        ("width", i32::try_from(width)?.into()),
        ("height", i32::try_from(height)?.into()),
    ]))
}

/// Construct the model row without guessing how the window stores its fields.
fn row<const N: usize>(fields: [(&str, Value); N]) -> Value {
    Struct::from_iter(fields.map(|(name, value)| (name.to_owned(), value))).into()
}
