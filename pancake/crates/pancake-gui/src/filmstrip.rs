//! Asynchronous, bounded source previews for the desktop filmstrip.

use std::error::Error;
use std::fmt;
use std::ops::Range;
use std::path::{Path, PathBuf};
use std::rc::Rc;

use pancake_workspace::presentation::{thumbnail_bands, thumbnail_rows};
use slint::{Model as _, ModelRc, VecModel};
use slint_interpreter::{ComponentInstance, Value};

use super::preview::{Preview, viewport};
pub use viewer::Opening;
use viewer::SourceViewer;

#[cfg(test)]
mod tests;
mod viewer;

/// Visible thumbnail model and shared source workers.
pub struct Filmstrip {
    /// Indexed placeholders and current downsampled images on the UI thread.
    model: Rc<VecModel<Value>>,
    /// Exact sources behind the current model's ordinals.
    paths: Vec<PathBuf>,
    /// Current viewport and the prewarmed band following the stack.
    bands: [Range<usize>; 2],
    /// Recently requested rows in order of retention priority.
    resident: Vec<usize>,
    /// Priority decoder for clicks and hover previews.
    viewer: SourceViewer,
    /// Handed to the workers on the first catalog installation only.
    opening: Opening,
    /// Last nonempty physical extent of the image viewer.
    viewport: [u32; 2],
}

impl Filmstrip {
    /// Attach the indexed model and start event-driven decoders.
    /// # Errors
    /// Returns a dynamic view binding or thread startup error.
    pub(crate) fn new(
        window: &ComponentInstance,
        opening: Opening,
        device: Option<crate::preview::PreviewDevice>,
    ) -> Result<Self, Box<dyn Error>> {
        let model = Rc::new(VecModel::default());
        window.set_property("thumbnails", ModelRc::from(Rc::clone(&model)).into())?;
        let viewer = SourceViewer::new(window, device)?;
        Ok(Self {
            model,
            paths: Vec::new(),
            bands: [0..0, 0..0],
            resident: Vec::new(),
            viewer,
            opening,
            viewport: viewport(window)?,
        })
    }

    /// Drain already validated source previews at the start of a native redraw.
    pub(super) fn before_draw(&self) -> impl Fn(&ComponentInstance) + use<> {
        self.viewer.before_draw()
    }

    /// Change the thumbnail ordinals only when actual inputs have changed.
    /// # Errors
    /// Returns a worker coordination error.
    pub fn update_sources(
        &mut self,
        window: &ComponentInstance,
        paths: &[PathBuf],
    ) -> Result<bool, Box<dyn Error>> {
        if paths == self.paths {
            return Ok(false);
        }
        self.reset(window)?;
        self.paths = paths.to_vec();
        self.model
            .set_vec(vec![Preview::default().into_source(); paths.len()]);
        Ok(true)
    }

    /// Invalidate in-flight images when the current workspace is replaced.
    /// # Errors
    /// Returns a worker coordination error.
    pub fn reset(&mut self, window: &ComponentInstance) -> Result<(), Box<dyn Error>> {
        self.viewer
            .reset(window, std::mem::take(&mut self.opening))?;
        self.paths.clear();
        self.bands = [0..0, 0..0];
        self.resident.clear();
        self.model.set_vec(Vec::new());
        Ok(())
    }

    /// Commit an active frame and warm its neighboring full previews.
    /// # Errors
    /// Returns a worker coordination error.
    pub fn focus(
        &mut self,
        window: &ComponentInstance,
        index: usize,
    ) -> Result<(), Box<dyn Error>> {
        let path = self.paths.get(index).ok_or("Source no longer exists.")?;
        let previous = i32::try_from(window.get_property("selected-source")?)
            .map_err(|_| "Invalid selection ordinal.")?;
        let ordinal = i32::try_from(index)?;
        self.viewer.select(window, ordinal, path, self.viewport)?;
        self.viewer
            .warm(&self.paths, index, self.viewport, ordinal < previous)?;
        Ok(())
    }

    /// Show or restore a temporary image without changing source membership.
    /// # Errors
    /// Returns a workspace binding or preview queue error.
    pub(super) fn hover(
        &self,
        window: &ComponentInstance,
        index: i32,
    ) -> Result<(), Box<dyn Error>> {
        self.viewer.hover(window, index, &self.paths, self.viewport)
    }

    /// Decode the currently inspected original, coalescing superseded hover requests.
    /// # Errors
    /// Returns a preview queue error.
    pub(super) fn inspect(
        &self,
        result: i32,
        frame: Option<(i32, &Path)>,
    ) -> Result<(), &'static str> {
        self.viewer.inspect(result, frame, self.viewport)
    }

    /// Physical canvas size shared by source and result previews.
    pub(super) const fn viewport(&self) -> [u32; 2] {
        self.viewport
    }

    /// Revalidate active source previews after a layout or display scale change.
    /// # Errors
    /// Returns a workspace binding or preview queue error.
    pub(super) fn resize(&mut self, window: &ComponentInstance) -> Result<bool, Box<dyn Error>> {
        let size = viewport(window)?;
        if size.contains(&0) || size == self.viewport {
            return Ok(false);
        }
        self.viewer.resize(window, &self.paths, size)?;
        self.viewport = size;
        Ok(true)
    }

    /// Leave the source viewer when showing a retained result.
    /// # Errors
    /// Returns a workspace binding or preview queue error.
    pub(super) fn clear_view(&self, window: &ComponentInstance) -> Result<(), Box<dyn Error>> {
        self.viewer.clear(window)
    }

    /// Request the current viewport and working bands, retaining their decoded images.
    /// # Errors
    /// Returns a viewport binding or worker coordination error.
    pub fn request(&mut self, window: &ComponentInstance) -> Result<(), Box<dyn Error>> {
        let bands = thumbnail_bands(window, self.paths.len())?;
        if bands == self.bands {
            return Ok(());
        }
        let empty = Preview::default().into_source();
        let resident = pancake_workspace::presentation::resident_thumbnails(&bands, &self.resident);
        for &ordinal in &self.resident {
            if !resident.contains(&ordinal) {
                self.model.set_row_data(ordinal, empty.clone());
            }
        }
        let missing = thumbnail_rows(&bands)
            .filter(|&ordinal| {
                self.model
                    .row_data(ordinal)
                    .is_none_or(|item| item == empty)
            })
            .filter_map(|ordinal| self.paths.get(ordinal).map(|path| (ordinal, path.clone())))
            .collect();
        self.viewer.thumbnails(bands.clone(), missing)?;
        self.resident = resident;
        self.bands = bands;
        Ok(())
    }
}

impl fmt::Debug for Filmstrip {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter
            .debug_struct("Filmstrip")
            .field("paths", &self.paths)
            .field("bands", &self.bands)
            .finish_non_exhaustive()
    }
}
