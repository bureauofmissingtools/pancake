//! Result-bound review for the workspace and command line. Display ordinals start at one.

use serde::{Deserialize, Serialize};

use super::quality::ATTRIBUTION_EDGE;
use super::{
    FrameQuality, FrameReview, QualityIssue, RegistrationStatus, StackResult, StackReview,
};
use crate::registration::AlignmentIssue;

/// Photographer-facing evidence, derived without changing the saved report.
#[derive(Debug, Serialize)]
pub struct ReviewGuide {
    /// Number of originals with fallback placements.
    pub placement_count: usize,
    /// Number of isolated brightness deviations, distinct from spatial findings.
    pub brightness_count: usize,
    /// Separate fallback counts and any common crop notice.
    pub summary: String,
    /// Explanation of how to use the evidence.
    pub guidance: &'static str,
    /// Interpretation of the two sampled measurements.
    pub definitions: &'static str,
    /// Consecutive runs of identical fallback outcomes.
    pub groups: Vec<PlacementGroup>,
    /// One row per original, including those with missing measurements.
    pub frames: Vec<ReviewFrame>,
    /// Spatial findings in retained order.
    pub areas: Vec<ReviewArea>,
}

/// An inclusive run of originals requiring the same placement check.
#[derive(Debug, Serialize)]
pub struct PlacementGroup {
    /// First one-based capture.
    pub first: usize,
    /// Last one-based capture.
    pub last: usize,
    /// Placement actually used.
    pub placement: &'static str,
    /// Recorded reason or an explicit absence for legacy renders.
    pub reason: &'static str,
    /// Suggested check before changing the stack.
    pub advice: &'static str,
}

/// Source identity, placement and optional quality evidence.
#[derive(Debug, Serialize)]
pub struct ReviewFrame {
    /// One-based order in this result.
    pub number: usize,
    /// Original filename if still available.
    pub name: Option<String>,
    /// One-based reference for this frame.
    pub reference: Option<usize>,
    /// Requested reference point mapped into this original, when covered.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub original_position: Option<[f32; 2]>,
    /// Applied placement or other frame status.
    pub placement: &'static str,
    /// Short explanation of a fallback.
    pub reason: &'static str,
    /// Separate exposure, size and coverage findings.
    pub advisory: String,
    /// Formatted measurements, distinguishing missing data and small shares.
    pub metrics: String,
}

/// Spatial evidence preserves separate roles even when a frame fills several.
#[derive(Debug, Serialize)]
pub struct ReviewArea {
    /// Reference-canvas rectangle, independent of the preview origin.
    pub bounds: [usize; 4],
    /// What was observed.
    pub observation: &'static str,
    /// One-based originals that triggered the finding.
    pub frames: Vec<usize>,
    /// Original with strongest sampled fine detail.
    pub detail_frame: usize,
    /// Most frequent local winner among crop samples, when available.
    pub leader: Option<usize>,
}

impl ReviewGuide {
    /// Map the same reference-canvas pixel across all originals using the retained transforms.
    pub fn map_point(&mut self, review: &StackReview, [x, y]: [usize; 2]) {
        let float = |v| u16::try_from(v).map(f32::from).ok();
        for (row, frame) in self.frames.iter_mut().zip(&review.frames) {
            row.original_position = frame.source_mapping().ok().and_then(|map| {
                let point = map.point(float(x)?, float(y)?)?;
                let [width, height] = frame.size;
                (x < review.canvas[0]
                    && y < review.canvas[1]
                    && point[0] >= 0.0
                    && point[0] < float(width)?
                    && point[1] >= 0.0
                    && point[1] < float(height)?)
                .then_some(point)
            });
        }
    }
}

/// Describe actual placement separately from any matching issue.
const fn placement(status: RegistrationStatus) -> &'static str {
    match status {
        RegistrationStatus::Provisional => "Provisional fit",
        RegistrationStatus::Uncertain => "Kept in place",
        RegistrationStatus::Reference => "Reference",
        RegistrationStatus::Aligned => "Aligned",
        RegistrationStatus::Stationary => "Stationary",
        RegistrationStatus::Off => "Alignment off",
        RegistrationStatus::Corrected => "Manually corrected",
        RegistrationStatus::Unreadable => "Unreadable",
    }
}

/// Present saved evidence without inventing a diagnosis for older results.
fn reason(frame: &FrameReview) -> &'static str {
    if frame.fallback_issue().is_none() {
        return "";
    }
    frame
        .issue
        .map_or("Reason not recorded.", AlignmentIssue::description)
}

/// Display actual measurements without suggesting a pass mark.
fn metrics(quality: Option<&FrameQuality>) -> String {
    let detail = quality.and_then(|f| f.sharpness).map_or_else(
        || "Sharpness unavailable".to_owned(),
        |value| format!("Sharpness {:.1}", value * 100.0),
    );
    let share = quality.and_then(|f| f.dominant_share).map_or_else(
        || "Blend share unavailable".to_owned(),
        |value| {
            let percent = value * 100.0;
            if percent > 0.0 && percent < 0.1 {
                "<0.1% dominant".to_owned()
            } else if percent.fract() == 0.0 {
                format!("{percent:.0}% dominant")
            } else {
                format!("{percent:.1}% dominant")
            }
        },
    );
    format!("{detail} · {share}")
}

/// Describe what the samples can establish without assuming the location of the subject.
const fn observation(issue: QualityIssue) -> &'static str {
    match issue {
        QualityIssue::WeakFocus => {
            "Little fine detail across the sweep. Check the subject edge. Background blur may be intentional."
        }
        QualityIssue::PossibleMotion => {
            "The pattern changed between these frames. Check for movement or doubled edges."
        }
        QualityIssue::LocalBrightnessChange => {
            "Brightness changed while the pattern held. Check for a visible seam."
        }
    }
}

impl StackReview {
    /// Keep adjacent fallbacks together only when both the status and reason agree.
    fn placement_groups(&self) -> (Vec<PlacementGroup>, usize, usize) {
        let mut groups = Vec::new();
        let mut placement_count = 0_usize;
        let mut provisional = 0_usize;
        let mut first = 1_usize;
        for run in self
            .frames
            .chunk_by(|a, b| a.status == b.status && a.issue == b.issue)
        {
            let next = first.saturating_add(run.len());
            if let Some(frame) = run.first().filter(|frame| frame.fallback_issue().is_some()) {
                placement_count = placement_count.saturating_add(run.len());
                if frame.status == RegistrationStatus::Provisional {
                    provisional = provisional.saturating_add(run.len());
                }
                groups.push(PlacementGroup {
                    first,
                    last: next.saturating_sub(1),
                    placement: placement(frame.status),
                    reason: reason(frame),
                    advice: frame.issue.map_or(
                        "Compare edges with nearby originals.",
                        AlignmentIssue::advice,
                    ),
                });
            }
            first = next;
        }
        (groups, placement_count, provisional)
    }

    /// Join the exact retained order, including when optional quality evidence was discarded.
    #[must_use]
    pub fn guide(
        &self,
        name: impl Fn(usize) -> Option<String>,
        samples: Option<&ReviewSamples>,
    ) -> ReviewGuide {
        let quality = self
            .quality
            .as_ref()
            .filter(|q| q.frames.len() == self.frames.len());
        let (groups, placement_count, provisional) = self.placement_groups();
        let mut summary = Vec::new();
        if placement_count > 0 {
            summary.push(format!(
                "{provisional} provisional · {} kept in place",
                placement_count.saturating_sub(provisional)
            ));
        }
        let brightness_count = quality.map_or(0, |q| {
            q.frames
                .iter()
                .filter(|frame| frame.exposure_deviation.is_some())
                .count()
        });
        if brightness_count > 0 {
            summary.push(format!("Brightness changes in Frames ({brightness_count})"));
        }
        if self.crop_limited {
            summary.push("No common crop. Check the outer edges of the full canvas.".into());
        }
        let frames = self
            .frames
            .iter()
            .enumerate()
            .map(|(index, frame)| {
                let evidence = quality.and_then(|q| q.frames.get(index));
                let mut notes = Vec::new();
                if let Some(error) = &frame.error {
                    notes.push(error.clone());
                }
                if let Some(delta) = evidence.and_then(|f| f.exposure_deviation) {
                    notes.push(format!(
                        "Brightness change {:+.0}% against adjacent frames.",
                        delta * 100.0
                    ));
                }
                if frame.size != self.canvas {
                    notes.push("Different dimensions from the canvas.".into());
                }
                notes.extend(frame.coverage_note(self.canvas));
                ReviewFrame {
                    number: index.saturating_add(1),
                    name: name(index),
                    original_position: None,
                    reference: frame
                        .reference
                        .filter(|&i| i < self.frames.len())
                        .map(|i| i.saturating_add(1)),
                    placement: placement(frame.status),
                    reason: reason(frame),
                    metrics: metrics(evidence),
                    advisory: notes.join(" "),
                }
            })
            .collect();
        let areas = quality
            .into_iter()
            .flat_map(|q| &q.regions)
            .map(|region| ReviewArea {
                bounds: region.bounds,
                frames: region
                    .related_frames
                    .iter()
                    .map(|i| i.saturating_add(1))
                    .collect(),
                detail_frame: region.donor.saturating_add(1),
                leader: samples
                    .and_then(|grid| grid.leader(region.bounds))
                    .map(|i| i.saturating_add(1)),
                observation: observation(region.issue),
            })
            .collect();
        ReviewGuide {
            placement_count,
            brightness_count,
            summary: summary.join(" · "),
            groups,
            frames,
            areas,
            definitions: "Sharpness measures fine contrast (0–100). Dominant is the share of sampled points where this frame had the most weight. Small shares can cover fine edges.",
            guidance: "Check subject edges. Export if clean. Retouch a local flaw from a clean original. For widespread doubling, try another stack with a different reference.",
        }
    }
}

/// Crop-aligned leading source indices at the same sites as dominant share.
/// Computed on demand, never included in a saved project or retained per frame.
#[derive(Debug, Deserialize, Serialize)]
pub struct ReviewSamples {
    /// Delivered rectangle in reference coordinates.
    crop: [usize; 4],
    /// Row-major, zero-based. The largest u16 denotes an uncovered sample.
    sources: Vec<u16>,
}

impl StackResult {
    /// Sample the retained blend in at most 128 × 128 lookups.
    #[must_use]
    pub fn review_samples(&self) -> Option<ReviewSamples> {
        let codes = self.source_records()?;
        let crop = self.crop();
        let (width, height) = (crop.width(), crop.height());
        let sources = super::quality::sampled_sources(self.canvas(), crop, codes).collect();
        Some(ReviewSamples {
            crop: [crop.x(), crop.y(), width, height],
            sources,
        })
    }
}

impl ReviewSamples {
    /// Bounded raster shape and samples for a single overlay, validating worker input.
    #[must_use]
    pub fn raster(&self) -> Option<([usize; 2], &[u16])> {
        let [_, _, w, h] = self.crop;
        if w == 0 || h == 0 {
            return None;
        }
        let size = [w, h].map(|v| v.div_ceil(v.div_ceil(ATTRIBUTION_EDGE)));
        let [columns, rows] = size;
        (columns.checked_mul(rows)? == self.sources.len()).then_some((size, &self.sources))
    }

    /// Most frequent highest-weight source in a reference rectangle, breaking ties by order.
    #[must_use]
    pub fn leader(&self, [x, y, width, height]: [usize; 4]) -> Option<usize> {
        let ([columns, _], sources) = self.raster()?;
        let [left, top, crop_width, crop_height] = self.crop;
        let dx = crop_width.div_ceil(ATTRIBUTION_EDGE);
        let dy = crop_height.div_ceil(ATTRIBUTION_EDGE);
        let start = x.saturating_sub(left).div_ceil(dx).min(columns);
        let end = x
            .checked_add(width)?
            .saturating_sub(left)
            .div_ceil(dx)
            .min(columns);
        let first_row = y.saturating_sub(top).div_ceil(dy);
        let end_row = y.checked_add(height)?.saturating_sub(top).div_ceil(dy);
        let mut counts = std::collections::BTreeMap::new();
        for row in sources.chunks_exact(columns).take(end_row).skip(first_row) {
            for &frame in row.get(start..end)? {
                if frame != u16::MAX {
                    let count = counts.entry(usize::from(frame)).or_insert(0_usize);
                    *count = count.saturating_add(1);
                }
            }
        }
        counts
            .into_iter()
            .rev()
            .max_by_key(|&(_, count)| count)
            .map(|(index, _)| index)
    }
}
