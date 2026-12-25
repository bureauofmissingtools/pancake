//! Interact with both retouch panes through real Slint pointer and keyboard events.

use std::cell::RefCell;
use std::error::Error;
use std::rc::Rc;

use num_traits::ToPrimitive as _;
use slint::platform::software_renderer::MinimalSoftwareWindow;
use slint::platform::{Key, PointerEventButton, WindowEvent};
use slint::{LogicalPosition, ModelRc, SharedString, VecModel};
use slint_interpreter::{ComponentInstance, Value};

use super::{
    RESULT, SOURCE, WIDTH, brush_cursor_span, check_pixel, exercise_viewer, render,
    run_offscreen_test, solid,
};

/// Coordinates of corresponding pixels in the rendered source and result.
struct Pair {
    /// Source probe.
    left: usize,
    /// Result probe.
    right: usize,
    /// Shared scanline.
    row: usize,
}

/// Find matching probes from actual image bounds, independent of toolbar and sidebar sizes.
///
/// # Errors
/// Returns a missing binding or a missing photo.
fn paired(
    workspace: &ComponentInstance,
    adapter: &MinimalSoftwareWindow,
) -> Result<Pair, Box<dyn Error>> {
    workspace.set_property("retouch-active", true.into())?;
    workspace.set_property("retouch-ready", true.into())?;
    workspace.set_property("retouch-picture", solid(RESULT).into())?;
    workspace.set_property("retouch-compare-picture", solid(SOURCE).into())?;
    workspace.set_property("retouch-before-picture", solid(SOURCE).into())?;
    workspace.set_property("retouch-pinned-donor", Value::String("Test".into()))?;
    workspace.set_property("base-height", 180_i32.into())?;
    workspace.set_property("retouch-width", 180_i32.into())?;
    workspace.set_property("retouch-height", 180_i32.into())?;
    let pixels = render(adapter)?;
    let rows = pixels.as_chunks::<WIDTH>().0;
    let top = rows
        .iter()
        .position(|r| r.contains(&RESULT))
        .ok_or("No result")?;
    let row = top.saturating_add(90);
    let line = rows.get(row).ok_or("No image center")?;
    let x = |color| {
        line.iter()
            .position(|&pixel| pixel == color)
            .map(|p| p.saturating_add(75))
    };
    Ok(Pair {
        left: x(SOURCE).ok_or("No source")?,
        right: x(RESULT).ok_or("No stack")?,
        row,
    })
}

impl Pair {
    /// Resolve one pane's pointer position.
    ///
    /// # Errors
    /// Rejects a coordinate outside logical limits.
    fn at(&self, x: usize) -> Result<LogicalPosition, &'static str> {
        Ok(LogicalPosition::new(
            x.to_f32().ok_or("Invalid column")?,
            self.row.to_f32().ok_or("Invalid row")?,
        ))
    }

    /// Require the brush to appear with matching diameters on the two photos.
    ///
    /// # Errors
    /// Returns an absent outline or a size mismatch.
    fn outline(&self, adapter: &MinimalSoftwareWindow) -> Result<usize, Box<dyn Error>> {
        let pixels = render(adapter)?;
        let left = brush_cursor_span(&pixels, self.left, self.row)?;
        let right = brush_cursor_span(&pixels, self.right, self.row)?;
        if left.abs_diff(right) > 1 {
            return Err(format!("Unequal brush outlines {left}, {right}").into());
        }
        Ok(left)
    }
}

/// Confirm that a stroke in either pane sends identical image-space coordinates, and
/// that the Before key suppresses both pointer and keyboard edits.
///
/// # Errors
/// Returns a missing event, incorrect coordinate or unexpected edit.
#[test]
fn retouch_strokes_share_coordinates_and_respect_before() -> Result<(), Box<dyn Error>> {
    run_offscreen_test(|| {
        exercise_viewer(|workspace, adapter| {
            let pair = paired(workspace, adapter)?;
            let events = Rc::new(RefCell::new(Vec::new()));
            let recorded = Rc::clone(&events);
            workspace.set_callback("retouch-input", move |args| {
                if let [
                    Value::String(name),
                    _,
                    Value::Number(x),
                    Value::Number(y),
                    ..,
                ] = args
                {
                    recorded.borrow_mut().push((name.clone(), *x, *y));
                }
                Value::Void
            })?;
            let stroke = |position| {
                let button = PointerEventButton::Left;
                adapter.dispatch_event(WindowEvent::PointerPressed { position, button });
                adapter.dispatch_event(WindowEvent::PointerMoved {
                    position: LogicalPosition::new(position.x + 4.0, position.y + 7.0),
                });
                adapter.dispatch_event(WindowEvent::PointerReleased { position, button });
            };
            for pane in [pair.left, pair.right] {
                let position = pair.at(pane)?;
                adapter.dispatch_event(WindowEvent::PointerMoved { position });
                let _span = pair.outline(adapter)?;
                stroke(position);
            }
            {
                let events = events.borrow();
                let [down, drag, up, second, second_drag, finish] = events.as_slice() else {
                    return Err(format!("Unexpected strokes {events:?}").into());
                };
                if down.0 != "down"
                    || drag.0 != "move"
                    || up.0 != "up"
                    || down != second
                    || drag != second_drag
                    || up != finish
                {
                    return Err(format!("Unequal stroke positions {events:?}").into());
                }
            }
            events.borrow_mut().clear();
            adapter.dispatch_event(WindowEvent::KeyPressed { text: ".".into() });
            check_pixel(&render(adapter)?, pair.right, pair.row, SOURCE, "Before")?;
            stroke(pair.at(pair.left)?);
            stroke(pair.at(pair.right)?);
            adapter.dispatch_event(WindowEvent::KeyPressed {
                text: Key::Return.into(),
            });
            adapter.dispatch_event(WindowEvent::KeyReleased {
                text: Key::Return.into(),
            });
            adapter.dispatch_event(WindowEvent::KeyPressed {
                text: Key::Escape.into(),
            });
            adapter.dispatch_event(WindowEvent::KeyReleased {
                text: Key::Escape.into(),
            });
            if !events.borrow().is_empty() {
                return Err("Before must reject strokes in both panes".into());
            }
            adapter.dispatch_event(WindowEvent::KeyReleased { text: ".".into() });
            check_pixel(&render(adapter)?, pair.right, pair.row, RESULT, "Edited")?;
            stroke(pair.at(pair.right)?);
            if events.borrow().len() != 3 {
                return Err("Releasing Before must restore editing".into());
            }
            Ok(())
        })
    })
}

/// Test fractional travel, zero-delta gesture endings, and stationary navigation.
///
/// # Errors
/// Returns a stale pointer, brush or zoom.
#[test]
fn retouch_wheel_keeps_the_linked_cursor() -> Result<(), Box<dyn Error>> {
    run_offscreen_test(|| {
        exercise_viewer(|workspace, adapter| {
            let pair = paired(workspace, adapter)?;
            let position = pair.at(pair.left)?;
            let wheel = |delta_y| {
                adapter.dispatch_event(WindowEvent::PointerScrolled {
                    position,
                    delta_x: 0.0,
                    delta_y,
                });
            };
            adapter.dispatch_event(WindowEvent::PointerMoved { position });
            let start = pair.outline(adapter)?;
            for _ in 0..4_u8 {
                wheel(7.5);
            }
            wheel(0.0);
            let resized = pair.outline(adapter)?;
            if resized <= start || resized >= start.saturating_add(8) {
                return Err(format!("Rough half-step resize {start} to {resized}").into());
            }
            for key in [Key::Space, Key::Control, Key::Meta] {
                let text: SharedString = key.into();
                let diameter = workspace.get_property("retouch-brush-size")?;
                adapter.dispatch_event(WindowEvent::KeyPressed { text: text.clone() });
                let navigation = render(adapter)?;
                if brush_cursor_span(&navigation, pair.left, pair.row).is_ok() {
                    return Err("Navigation did not hide the stationary outline".into());
                }
                wheel(30.0);
                adapter.dispatch_event(WindowEvent::KeyReleased { text });
                if workspace.get_property("retouch-brush-size")? != diameter
                    || pair.outline(adapter)? <= resized
                {
                    return Err("Navigation wheel must zoom both panes instead of resizing".into());
                }
            }
            Ok(())
        })
    })
}

/// Moving the pointer with G held follows the current pixel. Shift-scroll must
/// accumulate small deltas before advancing a single original.
///
/// # Errors
/// Returns an extra request or missing source selection.
#[test]
fn retouch_sources_follow_held_keys() -> Result<(), Box<dyn Error>> {
    run_offscreen_test(|| {
        exercise_viewer(|workspace, adapter| {
            let pair = paired(workspace, adapter)?;
            workspace.set_property("retouch-active-capture", 0_i32.into())?;
            workspace.set_property(
                "retouch-captures",
                Value::Model(ModelRc::new(VecModel::from(vec![
                    Value::String("A".into()),
                    Value::String("B".into()),
                ]))),
            )?;
            let events = Rc::new(RefCell::new(Vec::new()));
            let recorded = Rc::clone(&events);
            workspace.set_callback("retouch-input", move |args| {
                if let [Value::String(name), _, Value::Number(x), ..] = args {
                    recorded.borrow_mut().push((name.clone(), *x));
                }
                Value::Void
            })?;
            let position = pair.at(pair.left)?;
            adapter.dispatch_event(WindowEvent::PointerMoved { position });
            adapter.dispatch_event(WindowEvent::KeyPressed { text: "g".into() });
            adapter.dispatch_event(WindowEvent::PointerMoved {
                position: pair.at(pair.right.saturating_add(10))?,
            });
            adapter.dispatch_event(WindowEvent::KeyReleased { text: "g".into() });
            adapter.dispatch_event(WindowEvent::PointerMoved { position });
            if !matches!(events.borrow().as_slice(), [(a,x),(b,y)] if a == "suggest" && b == "suggest" && (*y - *x - 10.0).abs() < 0.01_f64)
            {
                return Err(format!("Unexpected source requests {:?}", events.borrow()).into());
            }
            events.borrow_mut().clear();
            adapter.dispatch_event(WindowEvent::KeyPressed {
                text: Key::Shift.into(),
            });
            let step = || {
                adapter.dispatch_event(WindowEvent::PointerScrolled {
                    position,
                    delta_x: -10.0,
                    delta_y: 0.0,
                });
            };
            for _ in 0..5_u8 {
                step();
            }
            if !events.borrow().is_empty() {
                return Err("Sub-line Shift travel changed source".into());
            }
            step();
            adapter.dispatch_event(WindowEvent::KeyReleased {
                text: Key::Shift.into(),
            });
            if !matches!(events.borrow().as_slice(), [(action, 1.0_f64)] if action == "capture") {
                return Err(
                    format!("Expected one frame advance, got {:?}", events.borrow()).into(),
                );
            }
            Ok(())
        })
    })
}

/// Plain arrows browse captures in either direction without moving the brush.
/// # Errors
/// Returns a lost key, unexpected edit, or wrong filmstrip index.
#[test]
fn retouch_arrows_browse_the_filmstrip() -> Result<(), Box<dyn Error>> {
    run_offscreen_test(|| {
        exercise_viewer(|workspace, adapter| {
            let pair = paired(workspace, adapter)?;
            workspace.set_property("retouch-active-capture", 0_i32.into())?;
            workspace.set_property(
                "retouch-captures",
                Value::Model(ModelRc::new(VecModel::from(vec![
                    Value::String("A".into()),
                    Value::String("B".into()),
                ]))),
            )?;
            let events = Rc::new(RefCell::new(Vec::new()));
            let recorded = Rc::clone(&events);
            workspace.set_callback("retouch-input", move |args| {
                if let [Value::String(name), _, Value::Number(x), ..] = args {
                    recorded.borrow_mut().push((name.clone(), *x));
                }
                Value::Void
            })?;
            adapter.dispatch_event(WindowEvent::PointerMoved {
                position: pair.at(pair.left)?,
            });
            let press = |key: Key| {
                let text: SharedString = key.into();
                adapter.dispatch_event(WindowEvent::KeyPressed { text: text.clone() });
                adapter.dispatch_event(WindowEvent::KeyReleased { text });
            };
            press(Key::LeftArrow);
            for (key, index) in [
                (Key::RightArrow, 1_i32),
                (Key::UpArrow, 0_i32),
                (Key::DownArrow, 1_i32),
                (Key::LeftArrow, 0_i32),
            ] {
                press(key);
                if !matches!(events.borrow().as_slice(), [(action, value)] if action == "capture" && value.to_bits() == f64::from(index).to_bits())
                {
                    return Err(format!("Unexpected frame change {:?}", events.borrow()).into());
                }
                workspace.set_property("retouch-active-capture", index.into())?;
                pancake_workspace::retouch::capture_finished(workspace, index)?;
                events.borrow_mut().clear();
            }
            press(Key::Return);
            press(Key::RightArrow);
            press(Key::Return);
            if !matches!(events.borrow().as_slice(), [(down, start), (drag, end), (up, _)] if down == "down" && drag == "move" && up == "up" && end > start)
            {
                return Err("Lost the keyboard stroke".into());
            }
            Ok(())
        })
    })
}
