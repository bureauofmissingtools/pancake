//! Placement groups and sampled footprints describe the retained result only.

use super::{RegistrationStatus, StackReview};
use crate::registration::AlignmentIssue;

/// A legacy fallback carries no recorded reason and must not acquire one during presentation.
/// # Errors
/// Returns malformed fixture data or a misleading grouping.
#[test]
fn review_groups_preserve_legacy_frames_and_separate_placements() -> Result<(), String> {
    let mut review: StackReview = serde_json::from_str(
        r#"{"canvas":[200,100],"frames":[{"status":"provisional","size":[200,100],
        "confidence":0,"transform":[[1,0,5],[0,1,10]]}]}"#,
    )
    .map_err(|error| error.to_string())?;
    let mut frame = review.frames.first().ok_or("Missing frame.")?.clone();
    review.frames.push(frame.clone());
    frame.issue = Some(AlignmentIssue::Ambiguous);
    frame.reference = Some(0);
    review.frames.push(frame.clone());
    frame.status = RegistrationStatus::Uncertain;
    review.frames.push(frame);
    let guide = review.guide(|index| Some(format!("plane-{index}")), None);
    let [first, second, third] = guide.groups.as_slice() else {
        return Err("Expected separate groups for different reasons and placements.".into());
    };
    if guide.placement_count != 4
        || first.first != 1
        || first.last != 2
        || !first.reason.contains("not recorded")
        || second.first != 3
        || third.first != 4
        || guide.frames.last().and_then(|row| row.reference) != Some(1)
        || !guide
            .frames
            .first()
            .is_some_and(|row| row.metrics.contains("unavailable"))
    {
        return Err(format!("Misleading placement guide: {guide:?}"));
    }
    Ok(())
}

/// Sampling starts at the delivered crop origin. Missing coverage and ties are deterministic.
/// # Errors
/// Returns bad worker data or a crop offset applied twice.
#[test]
fn review_grid_respects_crop_stride_and_missing_coverage() -> Result<(), String> {
    use super::ReviewSamples;
    let decode = |width: usize, sources: Vec<u16>| -> Result<ReviewSamples, String> {
        serde_json::from_value(
            serde_json::json!({"crop":[10_usize,7_usize,width,1_usize],"sources":sources}),
        )
        .map_err(|e| e.to_string())
    };
    let grid = decode(5, vec![u16::MAX, 1, 2, 2, 1])?;
    if grid.leader([10, 7, 1, 1]).is_some()
        || grid.leader([11, 7, 2, 1]) != Some(1)
        || grid.leader([11, 7, 3, 1]) != Some(2)
        || grid.leader([0, 0, 10, 7]).is_some()
        || grid.leader([usize::MAX, 7, 2, 1]).is_some()
        || decode(0, Vec::new())?.raster().is_some()
        || decode(5, vec![0])?.raster().is_some()
    {
        return Err("Invalid crop or uncovered sites changed the local leader.".into());
    }
    let mut sites = vec![1; 64];
    sites.push(3);
    let wide = decode(129, sites)?;
    if wide.leader([138, 7, 1, 1]) != Some(3) || wide.leader([137, 7, 1, 1]).is_some() {
        return Err("A 129-pixel crop must sample every second column.".into());
    }
    Ok(())
}

/// Comparison coordinates are in the full canvas, even when the result was cropped.
/// # Errors
/// Returns a malformed report or an incorrect original position.
#[test]
fn review_point_uses_projective_map_and_omits_uncovered_originals() -> Result<(), String> {
    let review: StackReview = serde_json::from_str(
        r#"{"canvas":[200,100],"crop":[10,5,160,80],"frames":[
        {"status":"aligned","size":[200,100],"confidence":1,
         "transform":[[1,0,0],[0,1,0]],
         "projective_transform":[[1,0,0],[0,1,0],[0.015625,0,1]]},
        {"status":"provisional","size":[200,100],"confidence":0,
         "transform":[[1,0,-80],[0,1,0]],"reference":88}
        ]}"#,
    )
    .map_err(|error| error.to_string())?;
    let mut guide = review.guide(|_| None, None);
    guide.map_point(&review, [64, 24]);
    let [first, second] = guide.frames.as_slice() else {
        return Err("Comparison lost the order of the originals.".into());
    };
    if first.original_position.map(|point| point.map(f32::to_bits))
        != Some([32_f32, 12_f32].map(f32::to_bits))
        || second.original_position.is_some()
        || second.reference.is_some()
    {
        return Err(format!("Unexpected original coordinates: {guide:?}"));
    }
    guide.map_point(&review, [200, 24]);
    if guide
        .frames
        .iter()
        .any(|frame| frame.original_position.is_some())
    {
        return Err("An off-canvas request retained a previous comparison.".into());
    }
    Ok(())
}
