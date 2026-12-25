//! One launch check, explicit user actions and a handoff after workspace shutdown.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};

use pancake_updater::{Release, Session, Settings};
use pancake_workspace::presentation::{UiResult, text, value};
use slint::ComponentHandle as _;
use slint_interpreter::{ComponentInstance, Value};

/// One worker at a time. No Slint object crosses the thread boundary.
#[derive(Clone, Debug, Default)]
pub struct Updates {
    /// A verified candidate held until the selected channel changes.
    release: Arc<Mutex<Option<Release>>>,
    /// Checked at each block of a download.
    cancelled: Arc<AtomicBool>,
}

/// Display asynchronous failures in preferences without taking focus.
fn feedback(window: &ComponentInstance, result: UiResult) {
    if let Err(error) = result {
        let _idle = window.set_property("update-busy", false.into());
        let _status = text(window, "update-status", &error.to_string());
    }
}

impl Updates {
    /// Connect the packaged native build to the shared preferences controls.
    /// # Errors
    /// Returns Slint binding failures.
    pub(super) fn bind(window: &ComponentInstance) -> UiResult<Self> {
        let state = Self::default();
        if !pancake_updater::DISTRIBUTION {
            return Ok(state);
        }
        let settings = Settings::load();
        window.set_property("updates-enabled", true.into())?;
        window.set_property(
            "update-mode",
            Value::Number(if settings.manual {
                2.0
            } else {
                f64::from(u8::from(settings.automatic))
            }),
        )?;
        window.set_property(
            "update-channel",
            Value::Number(f64::from(u8::from(settings.preview))),
        )?;
        text(
            window,
            "update-status",
            concat!("Installed version ", env!("CARGO_PKG_VERSION")),
        )?;
        let weak = window.as_weak();
        let controller = state.clone();
        window.set_callback("update-action", move |args| {
            if let (Some(window), Some(Value::String(action))) = (weak.upgrade(), args.first()) {
                feedback(&window, controller.action(&window, action.as_str()));
            }
            Value::Void
        })?;
        if settings.due() {
            feedback(window, state.action(window, "check"));
        }
        Ok(state)
    }

    /// React to settings and explicit actions on the UI thread.
    /// # Errors
    /// Returns configuration, selection or worker creation failures.
    fn action(&self, window: &ComponentInstance, action: &str) -> UiResult {
        if action == "cancel" {
            self.cancelled.store(true, Ordering::Release);
            return text(window, "update-status", "Cancelling download…");
        }
        if value::<bool>(window, "update-busy")? {
            return Ok(());
        }
        let mut settings = Settings::load();
        if matches!(action, "save" | "channel") {
            let mode: i32 = value(window, "update-mode")?;
            settings.manual = mode == 2_i32;
            settings.automatic = mode == 1_i32;
            settings.preview = value::<i32>(window, "update-channel")? == 1_i32;
            if action == "channel" {
                settings.checked = 0;
            }
            settings.save().map_err(|e| e.to_string())?;
            if action == "save" {
                return Ok(());
            }
        }
        let download = action == "download";
        if !download {
            *self
                .release
                .lock()
                .map_err(|_| "Update state unavailable")? = None;
            for property in ["update-notice", "update-ready", "update-available"] {
                window.set_property(property, false.into())?;
            }
            text(window, "update-notes", "")?;
            if settings.manual && action == "channel" {
                return text(
                    window,
                    "update-status",
                    "Check for updates to use this channel.",
                );
            }
        }
        text(
            window,
            "update-status",
            if download {
                "Downloading update…"
            } else {
                "Checking for updates…"
            },
        )?;
        window.set_property("update-busy", true.into())?;
        self.cancelled.store(false, Ordering::Release);
        let state = self.clone();
        let weak = window.as_weak();
        let _worker = std::thread::Builder::new()
            .name("pancake-updates".into())
            .spawn(move || {
                let result = state
                    .work(&weak, settings, download)
                    .map_err(|e| e.to_string());
                drop(weak.upgrade_in_event_loop(move |window| {
                    feedback(&window, state.complete(&window, result, download));
                }));
            })?;
        Ok(())
    }

    /// Download only the candidate displayed by the user interface.
    /// # Errors
    /// Returns verification, network or cancellation errors.
    fn work(
        &self,
        weak: &slint::Weak<ComponentInstance>,
        settings: Settings,
        download: bool,
    ) -> pancake_updater::Result<Option<Release>> {
        if !download {
            return pancake_updater::check(env!("CARGO_PKG_VERSION"), settings.preview);
        }
        let release = self
            .release
            .lock()
            .map_err(|_| "Missing update state")?
            .clone()
            .ok_or("Check for updates first.")?;
        let mut last = None;
        release.download(|bytes, total| {
            let percent = bytes.saturating_mul(100).checked_div(total);
            if percent != last {
                last = percent;
                drop(weak.upgrade_in_event_loop(move |window| {
                    feedback(
                        &window,
                        text(
                            &window,
                            "update-status",
                            &format!("Downloading update… {}%", percent.unwrap_or_default()),
                        ),
                    );
                }));
            }
            !self.cancelled.load(Ordering::Acquire)
        })?;
        Ok(Some(release))
    }

    /// Publish a finished check or download, optionally starting the next operation.
    /// # Errors
    /// Returns view or settings errors.
    fn complete(
        &self,
        window: &ComponentInstance,
        result: Result<Option<Release>, String>,
        download: bool,
    ) -> UiResult {
        window.set_property("update-busy", false.into())?;
        let result = result?;
        let mut settings = Settings::load();
        if !download {
            settings.record();
            settings.save().map_err(|e| e.to_string())?;
        }
        let Some(release) = result else {
            return text(window, "update-status", "Pancake is up to date.");
        };
        let status = if download && settings.automatic {
            "will install on quit"
        } else if download {
            "is ready to install"
        } else {
            "is available"
        };
        text(
            window,
            "update-status",
            &format!("Pancake {} {status}.", release.version),
        )?;
        text(window, "update-notes", &release.notes)?;
        *self
            .release
            .lock()
            .map_err(|_| "Update state unavailable")? = Some(release);
        window.set_property("update-available", true.into())?;
        window.set_property("update-ready", download.into())?;
        if !download {
            window.set_property("update-notice", true.into())?;
            if settings.automatic {
                self.action(window, "download")?;
            }
        }
        Ok(())
    }

    /// Called only after normal close, including the existing save/discard flow.
    /// # Errors
    /// Returns a failed installer handoff, preserving the current installation.
    pub(super) fn finish(&self, window: &ComponentInstance, session: Session) -> UiResult {
        self.cancelled.store(true, Ordering::Release);
        let restart = value::<bool>(window, "update-restart")?;
        if value::<bool>(window, "update-ready")? && (restart || Settings::load().automatic) {
            for busy in [
                "stacks-busy",
                "batch-busy",
                "delivery-busy",
                "retouch-busy",
                "host-busy",
            ] {
                if value::<bool>(window, busy)? {
                    return Ok(());
                }
            }
            if let Some(release) = self
                .release
                .lock()
                .map_err(|_| "Update state unavailable")?
                .as_ref()
            {
                session
                    .install(release, restart)
                    .map_err(|e| e.to_string())?;
            }
        }
        Ok(())
    }
}
