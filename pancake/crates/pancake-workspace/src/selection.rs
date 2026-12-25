//! Publish shared source membership through Slint's row model.

use std::collections::BTreeSet;
use std::error::Error;
use std::fmt;
use std::rc::Rc;

use pancake_ui::SourceSelection;
use slint::{Model as _, ModelRc, VecModel};
use slint_interpreter::ComponentInstance;

/// Filmstrip selection, independent of the viewer.
pub struct Selection {
    /// Stable rows update only when their membership changes.
    model: Rc<VecModel<bool>>,
    /// Source ordinals and modifier range state.
    state: SourceSelection,
}

impl fmt::Debug for Selection {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter
            .debug_struct("Selection")
            .field("state", &self.state)
            .finish_non_exhaustive()
    }
}

impl Selection {
    /// Attach the shared membership model.
    /// # Errors
    /// Returns a workspace binding error.
    pub fn new(window: &ComponentInstance) -> Result<Self, Box<dyn Error>> {
        let model = Rc::new(VecModel::default());
        window.set_property("selected-frames", ModelRc::from(Rc::clone(&model)).into())?;
        Ok(Self {
            model,
            state: SourceSelection::new(),
        })
    }

    /// Clear ordinal state when the source list changes.
    /// # Errors
    /// Returns a workspace binding error.
    pub fn reset(&mut self, window: &ComponentInstance, len: usize) -> Result<(), Box<dyn Error>> {
        self.state.reset(len);
        self.model.set_vec(vec![false; len]);
        self.publish(window, &BTreeSet::new())
    }

    /// Source ordinals selected for stacking.
    #[must_use]
    pub const fn indices(&self) -> &BTreeSet<usize> {
        self.state.indices()
    }

    /// Observe a pointer or keyboard activation.
    /// # Errors
    /// Returns a stale ordinal or workspace binding error.
    pub fn activate(
        &mut self,
        window: &ComponentInstance,
        index: usize,
        shift: bool,
        toggle: bool,
    ) -> Result<(), Box<dyn Error>> {
        let previous = self.state.indices().clone();
        self.state.activate(index, shift, toggle)?;
        self.publish(window, &previous)
    }

    /// Notify only tiles whose membership changed.
    /// # Errors
    /// Returns a selection count or workspace binding error.
    fn publish(
        &self,
        window: &ComponentInstance,
        previous: &BTreeSet<usize>,
    ) -> Result<(), Box<dyn Error>> {
        for &index in previous.symmetric_difference(self.state.indices()) {
            self.model.set_row_data(index, self.state.contains(index));
        }
        window.set_property("selection-count", i32::try_from(self.state.count())?.into())?;
        Ok(())
    }
}
