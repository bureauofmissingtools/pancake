//! Recover a break in focus without changing the requested blend order.

use super::{
    Alignment, AlignmentIssue, Arc, Candidate, Frames, JobControl, JobError, Original, Reference,
    RegistrationStatus, RgbImage, Stage, Thumbnail, Transform, bounded_bridge, make_proxy,
    maps_agree_within, native_detail,
};
use crate::color::WorkingColor;

/// Read-only access to later originals through the same decoder and color pipeline.
pub(in crate::job) struct Lookahead<'a, Load> {
    /// Pause and cancellation boundaries for additional registration work.
    pub(in crate::job) control: &'a JobControl,
    /// Stable ordinals, independent of the current blend position.
    pub(in crate::job) frames: &'a mut Frames<Load>,
    /// Normalize probes the same way as the original being registered.
    pub(in crate::job) color: &'a WorkingColor,
}

/// Require verified support on both sides of a short interruption. Beyond
/// this radius a reverse fit could merely move a discontinuity earlier.
const PROBE_RADIUS: usize = 2;

impl Alignment {
    /// Check the next two exposures before committing a stale placement.
    /// A failed probe is handled normally when the job reaches that input.
    /// # Errors
    /// Returns cancellation at a registration checkpoint.
    #[expect(
        clippy::future_not_send,
        reason = "Probes use the job owner's source decoder"
    )]
    pub(super) async fn recover(
        &mut self,
        device: &cubecl::Device,
        index: usize,
        (image, source): (&RgbImage, Thumbnail),
        candidate: &mut Candidate,
        budget: usize,
        future: &mut Lookahead<'_, impl AsyncFnMut(usize) -> Result<Original, String>>,
    ) -> Result<(), JobError> {
        let control = future.control;
        let start = index == 0
            && self.anchor != 0
            && candidate.evidence.issue == Some(AlignmentIssue::WeakMatch);
        let held = candidate.evidence.status == RegistrationStatus::Provisional
            && candidate.evidence.issue == Some(AlignmentIssue::ReferenceConflict)
            && candidate
                .evidence
                .reference
                .is_some_and(|prior| index.abs_diff(prior) <= PROBE_RADIUS);
        if !start && !held {
            return Ok(());
        }
        let reserved = size_of_val(image.samples())
            .saturating_mul(2)
            .saturating_add(source.retained_bytes().saturating_mul(2));
        let Some(available) = budget.checked_sub(reserved) else {
            return Ok(());
        };
        // Reserve this route for discontinuities. A second unverified fit
        // within one percent of the short side can disturb fine texture
        // without resolving a substantial break in the sweep.
        let short = self.canvas.width().min(self.canvas.height());
        let tolerance = u16::try_from(short).map_or_default(f32::from) * 0.01;
        for probe in index.saturating_add(1)
            ..index
                .saturating_add(1 + PROBE_RADIUS)
                .min(future.frames.count)
        {
            control.checkpoint_async(Stage::Register).await?;
            let Ok(next) = (future.frames.load)(probe)
                .await
                .and_then(|input| future.color.normalize(input)?.into_rgb())
            else {
                break;
            };
            if next.width() != image.width() || next.height() != image.height() {
                break;
            }
            let Ok((neighbor, _)) = make_proxy(
                device,
                &next,
                self.canvas,
                self.scale_factor,
                available,
                false,
            )
            .await
            else {
                break;
            };
            control.checkpoint_async(Stage::Register).await?;
            if start {
                // An informative but unreachable distant anchor can strand the entire
                // leading sequence at identity. Require a real local link to restart.
                if self
                    .measure(device, (&source, &neighbor), false)
                    .await
                    .is_ok_and(|(map, confidence)| {
                        confidence > 0.0 && bounded_bridge(self.canvas, map, map)
                    })
                {
                    self.restart(index, source, image, candidate);
                }
                break;
            }
            let Ok(link) = self
                .resolve_links(device, probe, (&neighbor, &next), control)
                .await?
            else {
                continue;
            };
            let Some(back) = link
                .map
                .inverse()
                .ok()
                .and_then(|inverse| candidate.common.compose(inverse).ok())
            else {
                continue;
            };
            let Ok((local, confidence)) = self.measure(device, (&neighbor, &source), false).await
            else {
                continue;
            };
            if confidence > 0.0
                && let Ok(map) = local
                    .compose(link.map)
                    .and_then(|map| map.validate_canvas(self.canvas))
                && bounded_bridge(self.canvas, local, map)
                && !maps_agree_within(self.canvas, candidate.common, map, 0.0, tolerance)
                && neighbor.supports_motion(&source, [back, local])
            {
                candidate.common = map;
                candidate.evidence.reference = Some(probe);
                break;
            }
        }
        Ok(())
    }

    /// Rebase before the first committed map. Retain the upload for fusion.
    fn restart(
        &mut self,
        index: usize,
        source: Thumbnail,
        image: &RgbImage,
        candidate: &mut Candidate,
    ) {
        self.anchor = index;
        self.trusted = None;
        self.fixed = None;
        let resident = candidate.resident.take();
        *candidate = Candidate::original(RegistrationStatus::Reference);
        candidate.resident = resident;
        candidate.next = Some(Reference {
            index,
            thumbnail: Arc::new(source),
            common: Transform::IDENTITY,
            detail: native_detail(self.canvas, image, self.sampling),
            same_aspect: true,
        });
    }
}
