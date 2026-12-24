//! Latest visible source crop, independent of the fitted preview cache.

use std::cell::RefCell;
use std::path::PathBuf;
use std::rc::Rc;
use std::sync::{Arc, Mutex, Weak, mpsc};

use pancake::preview::Source;
use pancake_workspace::presentation::{SourceDetail, UiResult};
use slint::{ComponentHandle as _, Image};
use slint_interpreter::{ComponentInstance, Value};

use super::Session;
use crate::preview::{ImageKey, effect_raster};
use crate::show_error;

/// A fresh token also distinguishes two documents at the same ordinal and zoom.
struct Request {
    /// Source at the displayed ordinal.
    path: PathBuf,
    /// Physical region requested by the shared canvas.
    detail: SourceDetail,
    /// The window retains only the latest token.
    current: Weak<()>,
}

/// Bind one bounded, replaceable crop request to this workspace.
/// # Errors
/// Returns thread creation or callback registration failures.
pub(super) fn bind(window: &ComponentInstance, session: &Rc<RefCell<Session>>) -> UiResult {
    let (wake, events) = mpsc::sync_channel(1);
    let pending = Arc::new(Mutex::new(None::<Request>));
    let slot = Arc::clone(&pending);
    let target = window.as_weak();
    let _worker = std::thread::Builder::new()
        .name("source-detail".into())
        .spawn(move || {
            while events.recv().is_ok() {
                let Some(Request {
                    path,
                    detail,
                    current,
                }) = slot.lock().ok().and_then(|mut slot| slot.take())
                else {
                    continue;
                };
                let Ok(key) = ImageKey::source(&path) else {
                    continue;
                };
                let Ok(source) = Source::open(&path) else {
                    continue;
                };
                if current.strong_count() == 0 || ImageKey::source(&path).as_ref() != Ok(&key) {
                    continue;
                }
                // A missing or changed source leaves the already displayed Fit layer intact.
                let Ok(pixels) = source
                    .region(detail.region, detail.size)
                    .and_then(|raster| effect_raster(raster.size, &raster.pixels))
                else {
                    continue;
                };
                if target
                    .upgrade_in_event_loop(move |window| {
                        if current.strong_count() > 0
                            && let Err(error) = detail.publish(&window, Image::from_rgba8(pixels))
                        {
                            show_error(&window, &error.to_string());
                        }
                    })
                    .is_err()
                {
                    break;
                }
            }
        })?;
    let weak = window.as_weak();
    let session = Rc::clone(session);
    let token = RefCell::new(Arc::new(()));
    window.set_callback("request-source-detail", move |_| {
        let Some(window) = weak.upgrade() else {
            return Value::Void;
        };
        let submit = || -> UiResult {
            let fresh = Arc::new(());
            let current = Arc::downgrade(&fresh);
            drop(token.replace(fresh));
            let Some(detail) = SourceDetail::requested(&window)? else {
                return SourceDetail::clear(&window);
            };
            let path = session
                .try_borrow()?
                .sources
                .paths()
                .get(detail.index)
                .ok_or("Source no longer exists.")?
                .clone();
            *pending.lock().map_err(|_| "Source preview unavailable.")? = Some(Request {
                path,
                detail,
                current,
            });
            if wake.try_send(()) == Err(mpsc::TrySendError::Disconnected(())) {
                return Err("Source preview stopped.".into());
            }
            Ok(())
        };
        if let Err(error) = submit() {
            show_error(&window, &error.to_string());
        }
        Value::Void
    })?;
    Ok(())
}
