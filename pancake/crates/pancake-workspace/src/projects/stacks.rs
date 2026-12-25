//! Interactive stacks share one worker. Only the front request owns its controls.

use std::collections::{BTreeMap, VecDeque};
use std::time::Duration;
#[cfg(not(target_family = "wasm"))]
use std::time::Instant;
#[cfg(target_family = "wasm")]
use web_time::Instant;

use serde_json::{Value as Json, json};
use slint_interpreter::ComponentInstance;

use crate::presentation::{self as view, UiResult, text};

/// Frozen manual submissions, bounded by one per open tab and separate from saved Batch work.
#[derive(Debug)]
pub struct TabStacks<T> {
    /// Front is dispatched immediately, successors only after terminal delivery.
    requests: VecDeque<(u32, T)>,
    /// Time belongs to the computation, even when another tab owns the viewport.
    started: Instant,
    /// Last acknowledged state, including pause and cancellation availability.
    snapshot: Json,
    /// Failures from hidden projects wait until the user visits them.
    failures: BTreeMap<u32, String>,
}

impl<T> Default for TabStacks<T> {
    fn default() -> Self {
        Self {
            requests: VecDeque::new(),
            started: Instant::now(),
            snapshot: Json::Null,
            failures: BTreeMap::new(),
        }
    }
}

impl<T> TabStacks<T> {
    /// Freeze one request per project. Return true when the worker is available now.
    /// # Errors
    /// Returns a duplicate submission.
    pub fn submit(&mut self, project: u32, request: T) -> Result<bool, String> {
        if self.contains(project) {
            return Err("This project already has a pending stack.".into());
        }
        self.requests.push_back((project, request));
        Ok(self.requests.len() == 1)
    }

    /// The sole request entitled to receive worker replies.
    #[must_use]
    pub fn current(&self) -> Option<&(u32, T)> {
        self.requests.front()
    }

    /// Whether this tab owns the active worker.
    #[must_use]
    pub fn running(&self, project: u32) -> bool {
        self.current().is_some_and(|(id, _)| *id == project)
    }

    /// Running and waiting projects must stay open until their work settles.
    #[must_use]
    pub fn contains(&self, project: u32) -> bool {
        self.requests.iter().any(|(id, _)| *id == project)
    }

    /// Withdraw a waiting request without sending a control to the running worker.
    pub fn cancel_waiting(&mut self, project: u32) -> bool {
        if let Some(index) = self.requests.iter().position(|(id, _)| *id == project)
            && index != 0
        {
            return self.requests.remove(index).is_some();
        }
        false
    }

    /// Release the worker only after its result, failure or cancellation arrives.
    pub fn finish(&mut self) -> Option<(u32, T)> {
        self.snapshot = Json::Null;
        self.requests.pop_front()
    }

    /// Remember a failure without opening a dialog over another project.
    pub fn failed(&mut self, project: u32, message: String) {
        let _previous = self.failures.insert(project, message);
    }

    /// Forget undelivered notices when the user closes their project.
    pub fn discard(&mut self, project: u32) {
        let _removed = self.failures.remove(&project);
    }

    /// Launch only the front request. A rejected launch must not strand later projects.
    /// # Errors
    /// Returns a failed workspace binding.
    pub fn dispatch(
        &mut self,
        window: &ComponentInstance,
        active: u32,
        mut launch: impl FnMut(&T) -> UiResult,
    ) -> UiResult {
        while let Some((owner, work)) = self.current() {
            let id = *owner;
            match launch(work) {
                Ok(()) => {
                    self.started = Instant::now();
                    break;
                }
                Err(error) => {
                    let _failed = self.finish();
                    if id == active {
                        view::settle(window)?;
                        text(window, "stack-status", "Stack failed")?;
                        text(window, "error-message", &error.to_string())?;
                    } else {
                        self.failed(id, error.to_string());
                    }
                }
            }
        }
        Ok(())
    }

    /// Remap the worker frame to its original row before saving a progress notification.
    pub fn progress(&mut self, mut snapshot: Json, indices: impl FnOnce(&T) -> &[usize]) {
        // Compare against the worker's own checkpoint, including while the tab is hidden.
        // Equal progress may acknowledge pause, resume or a new operation.
        if let Some(incoming) = snapshot.get("progress_bps").and_then(Json::as_u64)
            && let Some(previous) = self.snapshot.get("progress_bps").and_then(Json::as_u64)
            && incoming < previous
        {
            return;
        }
        if let Some(field) = snapshot.get_mut("frame")
            && let Some(frame) = field.as_u64()
            && let Some((_, work)) = self.current()
        {
            *field = usize::try_from(frame)
                .ok()
                .and_then(|index| indices(work).get(index))
                .and_then(|index| i32::try_from(*index).ok())
                .into();
        }
        self.snapshot = snapshot;
    }

    /// Restore the appropriate status, including immediately cancellable waiting jobs.
    /// # Errors
    /// Returns a failed workspace binding.
    pub fn present(&mut self, window: &ComponentInstance, project: u32) -> UiResult {
        if self.running(project) {
            if self.snapshot.is_null() {
                self.snapshot = json!({"status": pancake::job::JobSnapshot::STARTING_LABEL, "can_cancel": true});
            }
            view::job_status(window, &self.snapshot, self.started.elapsed())?;
        } else if self.contains(project) {
            view::job_status(
                window,
                &json!({"status": "Waiting for worker", "can_cancel": true}),
                Duration::ZERO,
            )?;
        } else {
            if let Some(message) = self.failures.remove(&project) {
                text(window, "stack-status", "Stack failed")?;
                text(window, "error-message", &message)?;
            }
            return Ok(());
        }
        window.set_property("running", true.into())?;
        Ok(())
    }

    /// Short status for both visible and accessible project titles.
    pub(super) fn label(&self, project: u32) -> &'static str {
        if self.running(project) {
            "Stacking"
        } else if self.contains(project) {
            "Waiting"
        } else if self.failures.contains_key(&project) {
            "Failed"
        } else {
            ""
        }
    }
}
