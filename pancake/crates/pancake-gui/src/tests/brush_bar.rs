//! Exercise the shared brush toolbar through the desktop pointer path.

use std::cell::RefCell;
use std::error::Error;
use std::rc::Rc;

use slint::LogicalPosition;
use slint::platform::software_renderer::MinimalSoftwareWindow;
use slint::platform::{PointerEventButton, WindowEvent};
use slint_interpreter::{ComponentInstance, Value};

use super::{exercise_viewer, render, run_offscreen_test};

/// Every brush mode has a direct action and history stays on the right.
/// # Errors
/// Returns setup, dispatch or misrouted action errors.
#[test]
fn retouch_brush_bar_routes_modes_and_history() -> Result<(), Box<dyn Error>> {
    run_offscreen_test(|| exercise_viewer(exercise_brush_bar))
}

/// Click the desktop toolbar at the fixture's preferred width.
/// # Errors
/// Returns rendering or input failures.
fn exercise_brush_bar(
    workspace: &ComponentInstance,
    adapter: &MinimalSoftwareWindow,
) -> Result<(), Box<dyn Error>> {
    let events = Rc::new(RefCell::new(Vec::new()));
    let recorded = Rc::clone(&events);
    workspace.set_callback("retouch-input", move |args| {
        if let [Value::String(action), Value::String(name), ..] = args {
            recorded.borrow_mut().push(format!("{action}/{name}"));
        }
        Value::Void
    })?;
    for property in [
        "retouch-active",
        "retouch-ready",
        "retouch-undo",
        "retouch-redo",
    ] {
        workspace.set_property(property, true.into())?;
    }
    let _pixels = render(adapter)?;
    let click = |x| {
        let position = LogicalPosition::new(x, 66.0);
        let button = PointerEventButton::Left;
        adapter.dispatch_event(WindowEvent::PointerMoved { position });
        adapter.dispatch_event(WindowEvent::PointerPressed { position, button });
        adapter.dispatch_event(WindowEvent::PointerReleased { position, button });
    };
    for (x, action) in [
        (106.0, "mode/selective_detail"),
        (143.0, "mode/pixels"),
        (180.0, "mode/seamless"),
        (217.0, "mode/detail"),
        (254.0, "mode/lighten"),
        (291.0, "mode/darken"),
        (328.0, "mode/luminance"),
        (365.0, "mode/color"),
        (1108.0, "history/undo"),
        (1145.0, "history/redo"),
    ] {
        click(x);
        let received = events.take();
        if received != [action] {
            return Err(format!("Expected {action} at {x}, got {received:?}").into());
        }
    }
    workspace.set_property("retouch-busy", true.into())?;
    let _busy = render(adapter)?;
    for x in [106.0, 1108.0, 1145.0] {
        click(x);
    }
    if !events.borrow().is_empty() {
        return Err("Busy workspace dispatched a brush or history command.".into());
    }
    Ok(())
}
