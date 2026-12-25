//! Full-canvas display pixels published at confirmed blend boundaries.

use crate::registration::Bounds;

use super::JobSnapshot;

/// Small, transient composite belonging to one accepted job.
#[derive(Debug)]
pub struct LivePreview {
    /// Source count and optional slab represented in these pixels.
    pub snapshot: JobSnapshot,
    /// Registration extent in original pixel coordinates.
    pub canvas: Bounds,
    /// Width and height of the bounded raster.
    pub size: [usize; 2],
    /// Packed display codes. Never used for the finished result.
    pub pixels: Vec<[u8; 4]>,
}

impl LivePreview {
    /// Name the exact blend boundary shown in the raster.
    #[must_use]
    pub fn caption(&self) -> String {
        let snapshot = self.snapshot;
        let mut caption = if let Some([group, total]) = snapshot.activity.slab {
            format!("Partial blend · {group}/{total} groups")
        } else {
            format!(
                "Partial blend · {}/{} frames",
                snapshot.completed, snapshot.total
            )
        };
        if snapshot.alignment_fallbacks > 0 {
            caption.push_str(" · Check alignment");
        }
        caption
    }
}

#[cfg(test)]
mod tests {
    use super::{Bounds, LivePreview};
    use crate::job::{FrameFinding, Generation, JobControl, RegistrationStatus, Stage};
    use crate::registration::AlignmentIssue;

    /// Captions travel with the pixels, including an earlier unresolved placement.
    /// # Errors
    /// Returns a control failure or a misleading snapshot caption.
    #[test]
    fn partial_preview_reports_included_frames_and_fallbacks() -> Result<(), String> {
        let control = JobControl::new(Generation::from_counter(1), 12)?;
        let mut preview = LivePreview {
            snapshot: control.snapshot()?,
            canvas: Bounds::new(0, 0, 1, 1)?,
            size: [1, 1],
            pixels: vec![[0, 0, 0, 255]],
        };
        preview.snapshot.completed = 6;
        if preview.caption() != "Partial blend · 6/12 frames" {
            return Err(preview.caption());
        }
        control
            .checkpoint(Stage::Fuse)
            .map_err(|error| format!("{error:?}"))?;
        for _ in 0_usize..2 {
            control.complete_checked_frame(None)?;
        }
        control.complete_checked_frame(Some(FrameFinding {
            frame: 3,
            issue: Some(AlignmentIssue::ReferenceConflict),
            status: RegistrationStatus::Provisional,
            mixed_size: false,
            unreadable: false,
        }))?;
        control.complete_checked_frame(Some(FrameFinding {
            frame: 4,
            issue: None,
            status: RegistrationStatus::Stationary,
            mixed_size: true,
            unreadable: false,
        }))?;
        control.complete_checked_frame(None)?;
        control.complete_checked_frame(None)?;
        preview.snapshot = control.snapshot()?;
        if preview.caption() != "Partial blend · 6/12 frames · Check alignment" {
            return Err(preview.caption());
        }
        preview.snapshot = JobControl::new(Generation::from_counter(2), 12)?.snapshot()?;
        preview.snapshot.activity.slab = Some([1, 2]);
        preview.snapshot.frame_finding = None;
        if preview.caption() != "Partial blend · 1/2 groups" {
            return Err(preview.caption());
        }
        Ok(())
    }
}
