//! Combined source queue scheduling, cache reuse and invalidation contracts.

use std::path::{Path, PathBuf};

use super::{ImageKey, Mailbox, PreviewRaster, Target, Worker, helpers};

/// Moving the strip must keep a valid in-flight decode, and replacing files revokes it.
/// # Errors
/// Returns synchronization or stale-queue errors.
#[test]
fn movement_preserves_an_in_flight_decode_for_the_current_catalog() -> Result<(), &'static str> {
    let mailbox = Mailbox::default();
    mailbox.tiles([0..4, 8..12], vec![(3, PathBuf::from("frame3.tif"))])?;
    let current = mailbox
        .receive(Worker::Standard)
        .ok_or("No initial filmstrip request.")?;
    if mailbox.tile(&current) != Some(3) {
        return Err("Wrong first thumbnail.");
    }
    mailbox.tiles([2..6, 10..15], vec![(10, PathBuf::from("frame10.tif"))])?;
    if !mailbox.accepts(current.revision, 3) || mailbox.accepts(current.revision, 0) {
        return Err("Moving the strip rejected a useful thumbnail or accepted an evicted one.");
    }
    let next = mailbox
        .receive(Worker::Standard)
        .ok_or("No current filmstrip request.")?;
    if mailbox.tile(&next) != Some(10) || next.revision != current.revision {
        return Err("Scrolling must keep the source catalog and prioritize the new band.");
    }
    mailbox.reset(super::Opening::default())?;
    mailbox.tiles([0..4, 0..0], vec![(3, PathBuf::from("replacement.tif"))])?;
    if mailbox.accepts(current.revision, 3) {
        return Err("A thumbnail from a replaced catalog was accepted for a reused ordinal.");
    }
    mailbox.close();
    if mailbox.receive(Worker::Standard).is_some() {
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
    let sample = PreviewRaster::cached(1, 1, &[7, 8, 9, 255])
        .ok_or("Invalid raster")?
        .prepare(None);
    queue.remember(0, key, sample.clone());
    queue.warm(&paths, 0, viewport, false)?;
    let job = queue.receive(Worker::Standard).ok_or("No prefetch work")?;
    if Some(&job.path) != paths.get(1) {
        return Err("Wrong prefetch direction".into());
    }
    queue.submit(Target::Selected, Some((0_i32, first)), viewport)?;
    let ready = queue
        .state
        .lock()
        .map_err(|_| "Queue unavailable")?
        .claim(0, Worker::Ready)
        .ok_or("Ready reversal was blocked")?;
    if queue
        .cached(&ready, &ImageKey::source(first)?)
        .and_then(|r| r.into_preview().ok()?.picture.to_rgba8())
        .is_none_or(|r| r.as_bytes() != [7, 8, 9, 255])
    {
        return Err("Ready reversal failed".into());
    }
    std::fs::write(first, b"modified source")?;
    if queue.cached(&ready, &ImageKey::source(first)?).is_some() {
        return Err("Reused obsolete source pixels".into());
    }
    queue.reset(super::Opening::default())?;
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
    let Some(clicked) = mailbox.receive(Worker::Standard) else {
        return Err("Click was not queued.");
    };
    let Some(hovered) = mailbox.receive(Worker::Standard) else {
        return Err("Latest hover was not queued.");
    };
    if clicked.index != 0_i32 || hovered.index != 2_i32 {
        return Err("Hover traffic delayed a click or retained a superseded frame.");
    }
    let neighbor = mailbox
        .receive(Worker::Standard)
        .ok_or("No neighboring request.")?;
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
    mailbox.reset(super::Opening::default())?;
    mailbox.submit(
        Target::Selected,
        Some((0_i32, Path::new("replacement.png"))),
        size,
    )?;
    let Some(replacement) = mailbox.receive(Worker::Standard) else {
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
    let mut job = mailbox
        .receive(Worker::Standard)
        .ok_or("No initial tile.")?;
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
    mailbox.reset(super::Opening::default())?;
    mailbox.submit(Target::Selected, Some((1_i32, path)), large)?;
    if mailbox.promote(&mut job) {
        return Err("A stale decode was promoted across catalogs.");
    }
    let replacement = mailbox
        .receive(Worker::Standard)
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
        let next = state
            .claim(0, Worker::Standard)
            .ok_or("Missing nearby preview")?;
        if next.path != *expected {
            return Err("Scrub neighbors lost priority.");
        }
    }
    if state
        .claim(0, Worker::Standard)
        .is_none_or(|next| next.path != *tile)
    {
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
    let raster = PreviewRaster::cached(1, 1, &[0; 4])
        .ok_or("Invalid sample")?
        .prepare(None);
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
        .claim(0, Worker::Ready)
        .is_none()
    {
        return Err("Speculation evicted the committed preview.");
    }
    Ok(())
}

/// A cold sweep needs the upcoming frames concurrently, even while both
/// general decoders are busy. Failed admission leaves ordinary work intact.
/// # Errors
/// Returns a queue, priority, or bounded admission failure.
#[test]
fn cold_neighbors_are_distinct_promotable_and_recoverable() -> Result<(), &'static str> {
    if helpers(2) != 0 || helpers(8) == 0 || helpers(usize::MAX) > 5 {
        return Err("Cold prefetch must respect the CPU and scratch bounds.");
    }
    if super::launch_readers(2, 12 << 20) != 0
        || super::launch_readers(32, 12 << 20) != 7
        || super::launch_readers(32, 128 << 10) != 0
        || super::launch_readers(32, 69 << 20) != 5
        || super::launch_readers(32, 97 << 20) != 0
    {
        return Err("Launch work exceeded the interactive reader budget.");
    }
    let paths = (0_usize..20)
        .map(|i| PathBuf::from(format!("{i}.jpg")))
        .collect::<Vec<_>>();
    let queue = Mailbox::default();
    queue.warm(&paths, 0, [960, 540], false)?;
    let first = queue.receive(Worker::Standard).ok_or("No regular work")?;
    let next = queue.receive(Worker::Compact).ok_or("No parallel work")?;
    let mut third = queue
        .receive(Worker::Compact)
        .ok_or("Missing second neighbor")?;
    if [
        first.path.as_path(),
        next.path.as_path(),
        third.path.as_path(),
    ] != [Path::new("1.jpg"), Path::new("2.jpg"), Path::new("3.jpg")]
    {
        return Err("Concurrent readers must claim distinct upcoming frames.");
    }
    queue.finished(&next);
    let retry = queue
        .receive(Worker::Standard)
        .ok_or("Lost unadmitted work")?;
    if retry.path != next.path {
        return Err("Ordinary decoder lost oversized neighbor.");
    }
    queue.submit(
        Target::Selected,
        Some((3_i32, Path::new("3.jpg"))),
        [1920, 1080],
    )?;
    if !queue.promote(&mut third)
        || !matches!(third.target, Target::Selected)
        || third.viewport != [1920, 1080]
    {
        return Err("Cold decode was repeated after selection or resize.");
    }
    queue.reset(super::Opening::default())?;
    if queue.promote(&mut third) {
        return Err("Old cold work survived a catalog change.");
    }
    Ok(())
}

/// Early photographs must have the same path, stamp and one-shot ownership as normal reads.
/// # Errors
/// Returns fixture or startup handoff failures.
#[test]
fn opening_reuses_only_unchanged_sources_once() -> Result<(), Box<dyn std::error::Error>> {
    let directory = tempfile::tempdir()?;
    let path = directory.path().join("frame.jpg");
    image::RgbImage::new(12, 10).save(&path)?;
    let key = ImageKey::source(&path)?;
    let queue = Mailbox::default();
    queue.reset(super::Opening::start(std::slice::from_ref(&path), 1))?;
    queue.submit(Target::Selected, Some((0_i32, &path)), [12, 10])?;
    if queue
        .state
        .lock()
        .map_err(|_| "Poisoned")?
        .claim(1, Worker::Standard)
        .is_some()
    {
        return Err("Consumed startup pixels before window layout".into());
    }
    queue.submit(Target::Selected, Some((0_i32, &path)), [140, 100])?;
    queue.laid_out();
    let request = queue.receive(Worker::Standard).ok_or("No first demand")?;
    if request.viewport != [140, 100] {
        return Err("Sampled for the provisional layout".into());
    }
    if queue.opening(&request, &key).is_none() || queue.opening(&request, &key).is_some() {
        return Err("Expected one early decode".into());
    }
    queue.reset(super::Opening::start(std::slice::from_ref(&path), 1))?;
    if queue.opening(&request, &key).is_some() {
        return Err("Old catalog took a launch decode".into());
    }
    queue.submit(Target::Selected, Some((0_i32, &path)), [12, 10])?;
    queue.laid_out();
    let request = queue
        .receive(Worker::Standard)
        .ok_or("No replacement demand")?;
    std::fs::write(&path, b"changed")?;
    if queue.opening(&request, &ImageKey::source(&path)?).is_some() {
        return Err("Reused changed startup source".into());
    }
    Ok(())
}

/// A native redraw can consume a checked preview before its posted UI event.
/// # Errors
/// Returns a stale, duplicate or missed publication.
#[test]
fn frame_and_event_share_one_delivery() -> Result<(), &'static str> {
    let queue = Mailbox::default();
    let request = || super::Request {
        index: 2,
        target: Target::Hover,
        path: PathBuf::from("photo.jpg"),
        viewport: [1826, 960],
        revision: 0,
    };
    let raster = PreviewRaster::cached(1, 1, &[17, 23, 57, 255])
        .ok_or("Invalid pixels")?
        .prepare(None);
    if !queue.stage(request(), Ok(raster.clone())) || queue.stage(request(), Err("changed".into()))
    {
        return Err("Expected one UI wake for both completions");
    }
    let batch = queue.take_ready();
    if batch.len() != 2 || !queue.take_ready().is_empty() {
        return Err("Frame and wake must never both apply the same preview");
    }
    if !queue.stage(request(), Ok(raster.clone())) {
        return Err("A new batch needs a fresh wake");
    }
    queue.reset(super::Opening::default())?;
    if queue.stage(request(), Ok(raster)) || !queue.take_ready().is_empty() {
        return Err("A replaced catalog leaked into a later draw");
    }
    Ok(())
}

/// Only unused launch pixels can fund a follow-up decode. A viewer that
/// claims a deferred path before admission must never wait on unrelated I/O.
/// # Errors
/// Returns an exceeded launch budget or duplicated read.
#[test]
fn follow_up_only_spends_released_capacity() -> Result<(), &'static str> {
    let first = PathBuf::from("next.jpg");
    let second = PathBuf::from("last.jpg");
    let mut spare = super::Spare::default();
    spare.pending.extend([first.clone(), second.clone()]);
    for _ in 0_usize..2 {
        if spare.claim([6000, 4000]).is_some() {
            return Err("Used reserved pixels");
        }
    }
    let (path, limit, sender) = spare
        .claim([6000, 4000])
        .ok_or("Unused capacity was lost")?;
    if path != first || limit != 24_000_000 || spare.take(&first).is_none() {
        return Err("Wrong deferred source or pixel budget");
    }
    drop(sender);
    if spare.take(&second).is_some() || spare.claim([1, 1]).is_some() {
        return Err("Extra reader duplicated a claimed source");
    }
    Ok(())
}

/// GPU setup can overlap the entire first batch. Keep optional follow-ups
/// out of memory until a fast renderer has opted into the additional work.
/// # Errors
/// Returns an unexpected launch reservation.
#[test]
fn launch_uses_only_the_initial_batch_until_renderer_selection() -> Result<(), &'static str> {
    let paths = (0_usize..12)
        .map(|n| PathBuf::from(format!("{n}.jpg")))
        .collect::<Vec<_>>();
    let mut opening = super::Opening::start(&paths, 7);
    let shared = std::sync::Arc::clone(&opening.spare);
    let pending = || {
        shared
            .lock()
            .map(|spare| spare.pending.len())
            .map_err(|_| "Unavailable launch budget")
    };
    if pending()? != 0 {
        return Err("Unneeded decodes overlapped GPU initialization");
    }
    opening.enable_followups();
    if pending()? != 2 {
        return Err("Expected two additional candidates within the launch budget");
    }
    Ok(())
}

/// The filmstrip can make progress while the full precision readers are occupied.
/// A declined strip must stay available for the ordinary decoder.
/// # Errors
/// Returns an unavailable queue or lost request.
#[test]
fn sparse_reader_preserves_demand_and_fallback() -> Result<(), &'static str> {
    let queue = Mailbox::default();
    let path = Path::new("second.TIFF");
    queue.tiles(
        [0..2, 0..0],
        vec![(0, "first.jpg".into()), (1, path.into())],
    )?;
    let next = queue
        .state
        .lock()
        .map_err(|_| "Unavailable")?
        .claim(0, Worker::Sparse)
        .ok_or("No independent TIFF read")?;
    if next.path != path {
        return Err("Sparse reader attempted an unrelated format");
    }
    queue.submit(Target::Hover, Some((1_i32, path)), [800, 600])?;
    let mut state = queue.state.lock().map_err(|_| "Unavailable")?;
    if state.claim(0, Worker::Sparse).is_some()
        || !matches!(
            state.claim(0, Worker::Standard).map(|job| job.target),
            Some(Target::Hover)
        )
        || state.frames.len() != 2
    {
        return Err("A sparse miss retried or consumed the viewer or tile request");
    }
    drop(state);
    Ok(())
}

/// A cold hover has a reader even when the prefetch window is full of large TIFFs.
/// # Errors
/// Returns an unavailable reader or priority inversion.
#[test]
fn cold_hover_bypasses_speculative_reads() -> Result<(), &'static str> {
    let queue = Mailbox::default();
    let paths = [PathBuf::from("first.tif"), PathBuf::from("second.tif")];
    queue.warm(&paths, 0, [900, 600], false)?;
    if queue
        .state
        .lock()
        .map_err(|_| "Unavailable")?
        .claim(0, Worker::Interactive)
        .is_some()
    {
        return Err("Background work occupied the interactive reader");
    }
    queue.submit(
        Target::Hover,
        Some((6_i32, Path::new("seventh.tif"))),
        [900, 600],
    )?;
    if queue
        .state
        .lock()
        .map_err(|_| "Unavailable")?
        .claim(0, Worker::Interactive)
        .is_none_or(|job| job.index != 6_i32)
    {
        return Err("The cold hover did not reach the interactive reader");
    }
    Ok(())
}

/// JPEG and compressed TIFF catalogs keep both existing full readers.
/// # Errors
/// Returns a lost full decode after sparse admission failed.
#[test]
fn ordinary_catalogs_keep_parallel_decoding() -> Result<(), &'static str> {
    for path in ["image.jpg", "compressed.tif"] {
        let queue = Mailbox::default();
        let paths = [PathBuf::from("first"), PathBuf::from(path)];
        queue.warm(&paths, 0, [900, 600], false)?;
        if path.ends_with("tif") {
            queue.sparse_miss(0);
        }
        if queue
            .state
            .lock()
            .map_err(|_| "Unavailable")?
            .claim(0, Worker::Interactive)
            .is_none()
        {
            return Err("A full decoder stayed idle without a strip reader");
        }
    }
    Ok(())
}
