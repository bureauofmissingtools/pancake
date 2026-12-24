//! Combined source queue scheduling, cache reuse and invalidation contracts.

use std::path::{Path, PathBuf};

use super::{ImageKey, Mailbox, PreviewRaster, Target};

/// Moving the strip must keep a valid in-flight decode, and replacing files revokes it.
/// # Errors
/// Returns synchronization or stale-queue errors.
#[test]
fn movement_preserves_an_in_flight_decode_for_the_current_catalog() -> Result<(), &'static str> {
    let mailbox = Mailbox::default();
    mailbox.tiles([0..4, 8..12], vec![(3, PathBuf::from("frame3.tif"))])?;
    let current = mailbox
        .receive(false)
        .ok_or("No initial filmstrip request.")?;
    if mailbox.tile(&current) != Some(3) {
        return Err("Wrong first thumbnail.");
    }
    mailbox.tiles([2..6, 10..15], vec![(10, PathBuf::from("frame10.tif"))])?;
    if !mailbox.accepts(current.revision, 3) || mailbox.accepts(current.revision, 0) {
        return Err("Moving the strip rejected a useful thumbnail or accepted an evicted one.");
    }
    let next = mailbox
        .receive(false)
        .ok_or("No current filmstrip request.")?;
    if mailbox.tile(&next) != Some(10) || next.revision != current.revision {
        return Err("Scrolling must keep the source catalog and prioritize the new band.");
    }
    mailbox.reset()?;
    mailbox.tiles([0..4, 0..0], vec![(3, PathBuf::from("replacement.tif"))])?;
    if mailbox.accepts(current.revision, 3) {
        return Err("A thumbnail from a replaced catalog was accepted for a reused ordinal.");
    }
    mailbox.close();
    if mailbox.receive(false).is_some() {
        return Err("Closing a filmstrip must invalidate undelivered work.");
    }
    Ok(())
}

/// Preparing a short stack must not block cached reversals on speculative decodes.
/// # Errors
/// Returns any failed source, queue or stale-revision invariant.
#[test]
fn ready_reversal_bypasses_busy_prefetch() -> Result<(), Box<dyn std::error::Error>> {
    let queue = Mailbox::default();
    let directory = tempfile::tempdir()?;
    let viewport = [1200, 800];
    let paths = (0_usize..12)
        .map(|i| directory.path().join(format!("{i}.png")))
        .collect::<Vec<_>>();
    let first = paths.first().ok_or("Empty source fixture")?;
    std::fs::write(first, b"original")?;
    let key = ImageKey::source(first)?;
    let sample = PreviewRaster::cached(1, 1, &[7, 8, 9, 255]).ok_or("Invalid raster")?;
    queue.remember(0, key, sample.clone());
    queue.warm(&paths, 0, viewport, false)?;
    let job = queue.receive(false).ok_or("No prefetch work")?;
    if Some(&job.path) != paths.get(1) {
        return Err("Wrong prefetch direction".into());
    }
    queue.submit(Target::Selected, Some((0_i32, first)), viewport)?;
    let ready = queue
        .state
        .lock()
        .map_err(|_| "Queue unavailable")?
        .claim(0, true)
        .ok_or("Ready reversal was blocked")?;
    if queue
        .cached(&ready, &ImageKey::source(first)?)
        .is_none_or(|r| r.samples().2 != [7, 8, 9, 255])
    {
        return Err("Ready reversal failed".into());
    }
    std::fs::write(first, b"modified source")?;
    if queue.cached(&ready, &ImageKey::source(first)?).is_some() {
        return Err("Reused obsolete source pixels".into());
    }
    queue.reset()?;
    queue.remember(ready.revision, ImageKey::source(first)?, sample);
    if queue
        .state
        .lock()
        .map_err(|_| "Queue unavailable")?
        .cache
        .prepared(first, |_| true)
    {
        return Err("Previous catalog remained cached or accepted a stale publication".into());
    }
    Ok(())
}

/// Clicks take priority over the latest hover and catalog changes revoke both work slots.
/// # Errors
/// Returns a synchronization error or a stale delivery contract violation.
#[test]
fn preview_requests_prioritize_clicks_and_invalidate_old_ordinals() -> Result<(), &'static str> {
    let mailbox = Mailbox::default();
    let size = [1200, 1000];
    mailbox.warm(
        &[PathBuf::from("primary.png"), PathBuf::from("neighbor.png")],
        0,
        size,
        false,
    )?;
    mailbox.submit(Target::Hover, Some((1_i32, Path::new("first.png"))), size)?;
    mailbox.submit(Target::Hover, Some((2_i32, Path::new("latest.png"))), size)?;
    mailbox.submit(
        Target::Selected,
        Some((0_i32, Path::new("clicked.png"))),
        size,
    )?;
    let Some(clicked) = mailbox.receive(false) else {
        return Err("Click was not queued.");
    };
    let Some(hovered) = mailbox.receive(false) else {
        return Err("Latest hover was not queued.");
    };
    if clicked.index != 0_i32 || hovered.index != 2_i32 {
        return Err("Hover traffic delayed a click or retained a superseded frame.");
    }
    let neighbor = mailbox.receive(false).ok_or("No neighboring request.")?;
    if !matches!(neighbor.target, Target::Warm)
        || neighbor.path != Path::new("neighbor.png")
        || neighbor.viewport != size
    {
        return Err("The neighboring preview must follow the interactive requests.");
    }
    mailbox.warm(
        &[
            PathBuf::from("primary.png"),
            PathBuf::from("old-neighbor.png"),
        ],
        0,
        size,
        false,
    )?;
    mailbox.submit(Target::Hover, Some((3_i32, Path::new("old.png"))), size)?;
    mailbox.reset()?;
    mailbox.submit(
        Target::Selected,
        Some((0_i32, Path::new("replacement.png"))),
        size,
    )?;
    let Some(replacement) = mailbox.receive(false) else {
        return Err("Replacement was not queued.");
    };
    if replacement.revision == clicked.revision || replacement.path != Path::new("replacement.png")
    {
        return Err("A reused ordinal still belongs to the previous source catalog.");
    }
    if !mailbox
        .state
        .lock()
        .map_err(|_| "The preview queue is unavailable.")?
        .neighbors
        .is_empty()
    {
        return Err("A replaced catalog retained a neighboring preview request.");
    }
    Ok(())
}

/// Promote a tile in progress rather than reading the same original for the viewer again.
/// # Errors
/// Returns an unavailable tile or a stale publication.
#[test]
fn tile_can_become_a_demand_during_decode() -> Result<(), &'static str> {
    let mailbox = Mailbox::default();
    let path = Path::new("first.tif");
    mailbox.tiles([0..4, 8..12], vec![(1, path.to_path_buf())])?;
    let mut job = mailbox.receive(false).ok_or("No initial tile.")?;
    let small = [160, 120];
    let large = [1600, 1200];
    mailbox.submit(Target::Hover, Some((1_i32, path)), small)?;
    mailbox.submit(Target::Selected, Some((1_i32, path)), large)?;
    if !mailbox.promote(&mut job)
        || !matches!(job.target, Target::Selected)
        || job.viewport != large
        || mailbox.tile(&job) != Some(1)
    {
        return Err("An active tile failed to adopt the new viewer extent and selected target.");
    }
    mailbox.reset()?;
    mailbox.submit(Target::Selected, Some((1_i32, path)), large)?;
    if mailbox.promote(&mut job) {
        return Err("A stale decode was promoted across catalogs.");
    }
    let replacement = mailbox
        .receive(false)
        .ok_or("Missing replacement demand.")?;
    if replacement.revision == job.revision || !matches!(replacement.target, Target::Selected) {
        return Err("A stale decode stole the new catalog's demand.");
    }
    Ok(())
}

/// Keep the next few scrubbing steps ahead of a distant scroll, then fill visible tiles.
/// # Errors
/// Returns a scheduling failure.
#[test]
fn scrolling_does_not_wait_for_all_distant_previews() -> Result<(), &'static str> {
    let paths = (0_usize..120)
        .map(|i| PathBuf::from(format!("frame-{i}.jpg")))
        .collect::<Vec<_>>();
    let mailbox = Mailbox::default();
    mailbox.warm(&paths, 0, [900, 500], false)?;
    let tile = paths.get(99).ok_or("Missing tile")?;
    mailbox.tiles([96..120, 0..0], vec![(99, tile.clone())])?;
    let mut state = mailbox.state.lock().map_err(|_| "Queue unavailable")?;
    for expected in paths.iter().skip(1).take(3) {
        let next = state.claim(0, false).ok_or("Missing nearby preview")?;
        if next.path != *expected {
            return Err("Scrub neighbors lost priority.");
        }
    }
    if state.claim(0, false).is_none_or(|next| next.path != *tile) {
        return Err("Visible thumbnail blocked behind distant previews.");
    }
    drop(state);
    Ok(())
}

/// Even stale speculative decodes completing after a reversal must leave the primary resident.
/// # Errors
/// Returns a violated cache eviction contract.
#[test]
fn speculative_admissions_protect_current_selection() -> Result<(), &'static str> {
    let queue = Mailbox::default();
    let path = Path::new("committed.png");
    queue.submit(Target::Selected, Some((0_i32, path)), [800, 600])?;
    let key = |path: PathBuf| ImageKey::Source {
        path,
        modified: std::time::UNIX_EPOCH,
        bytes: 8,
    };
    let raster = PreviewRaster::cached(1, 1, &[0; 4]).ok_or("Invalid sample")?;
    queue.remember(0, key(path.to_path_buf()), raster.clone());
    for index in 0..pancake_ui::PREVIEW_CACHE_ENTRIES {
        queue.remember(
            0,
            key(PathBuf::from(format!("{index}.png"))),
            raster.clone(),
        );
    }
    if queue
        .state
        .lock()
        .map_err(|_| "Unavailable queue")?
        .claim(0, true)
        .is_none()
    {
        return Err("Speculation evicted the committed preview.");
    }
    Ok(())
}
