//! Adapt native window key events to the shared workspace shortcuts.

use pancake_workspace::shortcuts::{self, Modifiers};
use slint::winit_030::{
    EventResult, WinitWindowAccessor as _,
    winit::{
        event::{ElementState, WindowEvent},
        keyboard::{Key, ModifiersState, NamedKey},
    },
};
use slint::{ComponentHandle as _, Window};
use slint_interpreter::ComponentInstance;

/// Use Slint's single Winit event hook for shortcuts and other platform input.
pub fn install(
    owner: &ComponentInstance,
    before_draw: impl Fn(&ComponentInstance) + 'static,
    mut forward: impl FnMut(&Window, &WindowEvent) -> EventResult + 'static,
) {
    let weak = owner.as_weak();
    let mut modifiers = ModifiersState::empty();
    owner.window().on_winit_window_event(move |window, event| {
        match event {
            WindowEvent::RedrawRequested => {
                if let Some(owner) = weak.upgrade() {
                    before_draw(&owner);
                }
            }
            WindowEvent::Touch(touch) => {
                if let Some(owner) = weak.upgrade() {
                    let _pressure =
                        owner.set_property("retouch-pressure", brush_pressure(touch.force).into());
                }
            }
            WindowEvent::MouseInput {
                state: ElementState::Pressed,
                ..
            } => {
                if let Some(owner) = weak.upgrade() {
                    let _pressure = owner.set_property("retouch-pressure", 1.0_f64.into());
                }
            }
            WindowEvent::ModifiersChanged(state) => modifiers = state.state(),
            WindowEvent::Focused(true) => {
                if let Some(owner) = weak.upgrade() {
                    let _refreshed = owner.invoke("refresh-recents", &[]);
                }
            }
            WindowEvent::Focused(false) => modifiers = ModifiersState::empty(),
            WindowEvent::KeyboardInput {
                event: key,
                is_synthetic: false,
                ..
            } if key.state == ElementState::Pressed => {
                let name = match &key.logical_key {
                    Key::Character(text) => text.as_str(),
                    Key::Named(NamedKey::Tab) => "Tab",
                    Key::Named(NamedKey::Enter) => "Enter",
                    Key::Named(NamedKey::Escape) => "Escape",
                    _ => return forward(window, event),
                };
                if let Some(owner) = weak.upgrade()
                    && shortcuts::pressed(
                        &owner,
                        name,
                        shared_modifiers(modifiers),
                        key.repeat,
                        None,
                    )
                {
                    return EventResult::PreventDefault;
                }
            }
            _ => {}
        }
        forward(window, event)
    });
}

/// Translate actual modifier positions before Slint applies its Apple key mapping.
fn shared_modifiers(state: ModifiersState) -> Modifiers {
    let mut modifiers = Modifiers::empty();
    modifiers.set(Modifiers::CONTROL, state.control_key());
    modifiers.set(Modifiers::META, state.super_key());
    modifiers.set(Modifiers::ALT, state.alt_key());
    modifiers.set(Modifiers::SHIFT, state.shift_key());
    modifiers
}

/// Match the browser adapter when the native driver supplies no usable force.
fn brush_pressure(force: Option<slint::winit_030::winit::event::Force>) -> f64 {
    force
        .map(|sample| sample.normalized())
        .filter(|value| value.is_finite() && *value > 0.0_f64)
        .unwrap_or(1.0)
        .min(1.0)
}

/// A pressureless device and pen release both restore full brush diameter.
/// # Errors
/// Returns an unbounded or missing pressure sample.
#[test]
fn native_retouch_pressure() -> Result<(), String> {
    use slint::winit_030::winit::event::Force;
    for (sample, expected) in [
        (None, 1.0_f64),
        (Some(0.0_f64), 1.0_f64),
        (Some(0.5_f64), 0.5_f64),
        (Some(1.4_f64), 1.0_f64),
        (Some(f64::NAN), 1.0_f64),
    ] {
        if (brush_pressure(sample.map(Force::Normalized)) - expected).abs() > f64::EPSILON {
            return Err("Invalid native brush pressure".into());
        }
    }
    Ok(())
}
