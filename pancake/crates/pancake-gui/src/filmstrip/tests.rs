//! Bounded filmstrip request contracts independent of native event dispatch.

use pancake_ui::thumbnail_band as view_band;

/// Long stacks keep only an active band, and an empty strip has no request.
/// # Errors
/// Returns a violated selection bound.
#[test]
fn visible_band_is_bounded_and_contains_the_first_visible_frame() -> Result<(), &'static str> {
    let at_start = view_band(0, 4_096, 0);
    let middle = view_band(2_047, 4_096, 12);
    let wide = view_band(43, 4_096, 74);
    let capped = view_band(0, 4_096, 4_096);
    let last = view_band(4_096, 4_096, 12);
    if at_start != (0..24)
        || !middle.contains(&2_047)
        || middle.len() > 24
        || !wide.contains(&116)
        || capped.len() != 96
        || !last.contains(&4_095)
        || last.end != 4_096
        || !view_band(0, 0, 0).is_empty()
    {
        return Err("Filmstrip request escaped its visible resource bound.");
    }
    Ok(())
}
