//! Share file decodes between the filmstrip and viewer without blocking prepared previews.

use std::collections::{BTreeMap, BTreeSet, VecDeque};
use std::error::Error;
use std::ops::Range;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Condvar, Mutex, mpsc};
use std::thread;

use pancake::preview::{Quality, Source};
use slint::winit_030::WinitWindowAccessor as _;
use slint::{ComponentHandle as _, Image, Model as _, Weak};
use slint_interpreter::{ComponentInstance, Value};

use crate::preview::{ImageKey, Prepared, Preview, PreviewDevice, PreviewRaster, Recent, viewport};
use crate::show_error;

/// Reserve two general readers for any supported format and one for ready hits.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Worker {
    /// All requests, including full precision originals.
    Standard,
    /// Reserve for demand while the strip reader supplies thumbnails.
    Interactive,
    /// Independently revalidate prepared rasters.
    Ready,
    /// Read just the sampled TIFF rows independently of full-raster work.
    Sparse,
    /// Extra speculative capacity restricted to compact photographs.
    Compact,
}

/// Leave cores available for filtering and UI work. At most five extra
/// readers can each hold a 32 MP RGB8 plane, even on very large machines.
fn helpers(threads: usize) -> usize {
    (threads / 2).saturating_sub(1).min(5)
}

/// Only file types eligible for direct strip sampling.
fn tiff(path: &Path) -> bool {
    path.extension()
        .is_some_and(|ext| ext.eq_ignore_ascii_case("tif") || ext.eq_ignore_ascii_case("tiff"))
}

/// Reject individually costly files before decoding on a speculative reader.
const MAX_COMPACT_BYTES: u64 = 96 * 1024 * 1024;

/// Decode reservation per launch reader and per compact worker.
const COMPACT_PIXELS: usize = 32_000_000;

/// Keep the entire launch batch within an estimated 384 MiB read budget.
fn launch_limit(first_bytes: u64) -> usize {
    (384_u64 * 1024 * 1024)
        .checked_div(first_bytes)
        .and_then(|limit| usize::try_from(limit).ok())
        .unwrap_or_default()
}

/// Estimate launch bandwidth from the first validated file.
///
/// Tiny files can finish during layout. Large files share an estimated
/// 384 MiB read budget.
/// Every file still has independent encoded and decoded bounds.
fn launch_readers(threads: usize, first_bytes: u64) -> usize {
    if threads < 4 || !(1_048_576..=MAX_COMPACT_BYTES).contains(&first_bytes) {
        return 0;
    }
    helpers(threads)
        .saturating_add(2)
        .min(threads / 2)
        .min(launch_limit(first_bytes))
}

/// Shared limits for early and interactive speculation.
fn compact(path: &Path) -> Option<Source> {
    Source::open_compact(path, MAX_COMPACT_BYTES, COMPACT_PIXELS)
        .ok()
        .flatten()
}

/// A one-shot launch handoff, closed without a value for unsupported files.
type Decode = mpsc::Receiver<(ImageKey, Source)>;

/// One optional follow-up with a hard pixel limit and a single recipient.
type FollowUp = (PathBuf, usize, mpsc::Sender<(ImageKey, Source)>);

/// Reuse otherwise idle readers while the native window is still opening.
#[derive(Debug, Default)]
struct Spare {
    /// Unused portion of the original readers' RGB8 reservations.
    pixels: usize,
    /// Additional neighbors in stack order, up to one per three readers.
    pending: VecDeque<PathBuf>,
    /// Only jobs already underway may delay a viewer request.
    started: BTreeMap<PathBuf, Decode>,
}

impl Spare {
    /// Use the last successful frame as an estimate. The decoder enforces
    /// the actual remaining pixel budget even for mixed-size stacks.
    fn claim(&mut self, [width, height]: [u32; 2]) -> Option<FollowUp> {
        let used = usize::try_from(width.checked_mul(height)?).ok()?;
        self.pixels = self
            .pixels
            .saturating_add(COMPACT_PIXELS.checked_sub(used)?);
        if self.pixels < used {
            return None;
        }
        let path = self.pending.pop_front()?;
        let limit = self.pixels.min(COMPACT_PIXELS);
        self.pixels = self.pixels.saturating_sub(limit);
        let (sender, result) = mpsc::channel();
        let _previous = self.started.insert(path.clone(), result);
        Some((path, limit, sender))
    }

    /// Ordinary demand owns any work not yet started.
    fn take(&mut self, path: &Path) -> Option<Decode> {
        self.pending.retain(|other| other != path);
        self.started.remove(path)
    }
}

/// First photos can decode before the renderer knows the canvas dimensions.
#[derive(Debug, Default)]
pub struct Opening {
    /// Initial decodes, each bounded independently.
    jobs: BTreeMap<PathBuf, Decode>,
    /// Within the estimated read budget, but deferred until backend selection.
    deferred: VecDeque<PathBuf>,
    /// Freed capacity is useful only while the catalog still exists.
    spare: Arc<Mutex<Spare>>,
}

impl Opening {
    /// Keep the launch set within the interactive reader budget.
    #[must_use]
    pub fn new(paths: &[PathBuf]) -> Self {
        let Some(first) = paths.first() else {
            return Self::default();
        };
        let threads = thread::available_parallelism().map_or(1, usize::from);
        let bytes = first.metadata().map_or(0, |file| file.len());
        let limited = paths.get(..launch_limit(bytes)).unwrap_or(paths);
        Self::start(limited, launch_readers(threads, bytes))
    }

    /// Any failed thread or unsupported file stays on the ordinary queue.
    fn start(paths: &[PathBuf], count: usize) -> Self {
        let mut opening = Self {
            deferred: paths.iter().skip(count).take(count / 3).cloned().collect(),
            ..Self::default()
        };
        for path in paths.iter().take(count) {
            let input = path.clone();
            let spare = Arc::downgrade(&opening.spare);
            let (sender, result) = mpsc::channel();
            if thread::Builder::new()
                .name("pancake-opening".into())
                .spawn(move || {
                    let stamp = ImageKey::source(&input).ok()?;
                    let source = compact(&input)?;
                    let size = source.dimensions();
                    sender.send((stamp, source)).ok()?;
                    drop(sender);
                    let (next, limit, reply) = spare.upgrade()?.lock().ok()?.claim(size)?;
                    let key = ImageKey::source(&next).ok()?;
                    let extra = Source::open_compact(&next, MAX_COMPACT_BYTES, limit).ok()??;
                    reply.send((key, extra)).ok()
                })
                .is_ok()
            {
                let _previous = opening.jobs.insert(path.clone(), result);
            }
        }
        opening
    }

    /// A software window can open before the next decodes would finish.
    /// With a shared GPU, leave that memory available for device setup.
    pub(crate) fn enable_followups(&mut self) {
        if let Ok(mut spare) = self.spare.lock() {
            spare.pending.append(&mut self.deferred);
        }
    }

    /// Never wait for a decode under the queue lock.
    fn take(&mut self, path: &Path) -> Option<Decode> {
        self.jobs
            .remove(path)
            .or_else(|| self.spare.lock().ok()?.take(path))
    }
}

/// Viewer selections and transient mouse previews share a priority decoder.
#[derive(Debug)]
pub(super) struct SourceViewer(Arc<Mailbox>);

impl SourceViewer {
    /// Start the event-driven decoder before accepting input.
    /// # Errors
    /// Returns a thread startup error.
    pub(super) fn new(
        window: &ComponentInstance,
        device: Option<PreviewDevice>,
    ) -> Result<Self, Box<dyn Error>> {
        let viewer = Self(Arc::new(Mailbox {
            device,
            ..Mailbox::default()
        }));
        let extra = helpers(thread::available_parallelism().map_or(1, usize::from));
        for (name, worker) in [
            ("pancake-source-preview", Worker::Interactive),
            ("pancake-filmstrip", Worker::Standard),
            ("pancake-ready-preview", Worker::Ready),
            ("pancake-tiff-tiles", Worker::Sparse),
        ]
        .into_iter()
        .chain(std::iter::repeat_n(
            ("pancake-neighbor", Worker::Compact),
            extra,
        )) {
            let receiver = Arc::clone(&viewer.0);
            let weak = window.as_weak();
            let started = thread::Builder::new()
                .name(name.into())
                .spawn(move || decode_requests(&receiver, &weak, worker));
            if let Err(error) = started {
                if worker == Worker::Compact {
                    break;
                }
                return Err(error.into());
            }
        }
        Ok(viewer)
    }

    /// Pick up completed work before Winit renders selection feedback, even
    /// when its posted wake is still behind this draw in the event queue.
    pub(super) fn before_draw(&self) -> impl Fn(&ComponentInstance) + use<> {
        let queue = Arc::downgrade(&self.0);
        move |window| {
            if let Some(queue) = queue.upgrade() {
                queue.deliver(window, false);
            }
        }
    }

    /// Share the visible filmstrip's missing rows with the source decoders.
    /// # Errors
    /// Returns a queue failure.
    pub(super) fn thumbnails(
        &self,
        bands: [Range<usize>; 2],
        missing: Vec<(usize, PathBuf)>,
    ) -> Result<(), &'static str> {
        self.0.tiles(bands, missing)
    }

    /// Commit a frame, reusing its hover raster if it has already arrived.
    /// # Errors
    /// Returns a workspace binding or preview queue error.
    pub(super) fn select(
        &self,
        window: &ComponentInstance,
        index: i32,
        path: &Path,
        size: [u32; 2],
    ) -> Result<(), Box<dyn Error>> {
        self.0.submit(Target::Selected, Some((index, path)), size)?;
        let preview = pancake_workspace::presentation::preview_for_source(window, index)?;
        self.hover(window, -1, &[], size)?;
        window.set_property("source-preview-failed", false.into())?;
        window.set_property("source-preview", preview)?;
        window.set_property("selected-source", index.into())?;
        Ok(())
    }

    /// Follow the pointer without replacing the committed preview or selection.
    /// # Errors
    /// Returns a workspace binding or preview queue error.
    pub(super) fn hover(
        &self,
        window: &ComponentInstance,
        index: i32,
        paths: &[PathBuf],
        size: [u32; 2],
    ) -> Result<(), Box<dyn Error>> {
        let ordinal = usize::try_from(index).ok();
        let frame = ordinal
            .and_then(|ordinal| paths.get(ordinal))
            .filter(|_| !showing(window, "selected-source", index))
            .map(|path| (index, path.as_path()));
        let index = frame.map_or(-1_i32, |(index, _)| index);
        let previous = i32::try_from(window.get_property("hovered-source")?)
            .map_err(|_| "Invalid hover ordinal.")?;
        if index != previous {
            self.0.submit(Target::Hover, frame, size)?;
            if frame.is_none() {
                window.set_property("hover-preview", Preview::default().into_source())?;
            }
            window.set_property("hovered-source", index.into())?;
            if frame.is_some()
                && let Some(ordinal) = ordinal
            {
                self.warm(paths, ordinal, size, index < previous)?;
            }
        }
        Ok(())
    }

    /// Request an original from a retained result's immutable source list.
    /// # Errors
    /// Returns a preview queue error.
    pub(super) fn inspect(
        &self,
        result: i32,
        frame: Option<(i32, &Path)>,
        size: [u32; 2],
    ) -> Result<(), &'static str> {
        self.0.submit(Target::Inspect(result), frame, size)
    }

    /// Requeue both active previews at the new size without changing selection.
    /// # Errors
    /// Returns a workspace binding or preview queue error.
    pub(super) fn resize(
        &self,
        window: &ComponentInstance,
        paths: &[PathBuf],
        size: [u32; 2],
    ) -> Result<(), Box<dyn Error>> {
        let mut anchor = None;
        for (target, name) in [
            (Target::Selected, "selected-source"),
            (Target::Hover, "hovered-source"),
        ] {
            let index = i32::try_from(window.get_property(name)?)
                .map_err(|_| "Invalid preview ordinal.")?;
            let ordinal = usize::try_from(index).ok();
            anchor = ordinal.or(anchor);
            let frame = ordinal
                .and_then(|ordinal| paths.get(ordinal))
                .map(|path| (index, path.as_path()));
            self.0.submit(target, frame, size)?;
        }
        if let Some(index) = anchor {
            self.warm(paths, index, size, false)?;
            // The GPU window can publish its physical viewport while the
            // renderer is still starting. Release decoders before first paint.
            if window.window().has_winit_window() {
                self.0.laid_out();
            }
        }
        Ok(())
    }

    /// Stage the neighboring originals after the clicked and hovered frames.
    /// # Errors
    /// Returns a poisoned synchronization state error.
    pub(super) fn warm(
        &self,
        paths: &[PathBuf],
        index: usize,
        size: [u32; 2],
        backward: bool,
    ) -> Result<(), &'static str> {
        self.0.warm(paths, index, size, backward)
    }

    /// Return the viewer to a result or the empty workspace.
    /// # Errors
    /// Returns a workspace binding or preview queue error.
    pub(super) fn clear(&self, window: &ComponentInstance) -> Result<(), Box<dyn Error>> {
        self.hover(window, -1, &[], [0; 2])?;
        self.0.submit(Target::Selected, None, [0; 2])?;
        self.0.submit(Target::Inspect(-1), None, [0; 2])?;
        self.0.warm(&[], 0, [0; 2], false)?;
        window.set_property("selected-source", (-1_i32).into())?;
        window.set_property("source-preview", Preview::default().into_source())?;
        Ok(())
    }

    /// Invalidate reused ordinals and release the previous collection's cached rasters.
    /// # Errors
    /// Returns a workspace binding or preview queue error.
    pub(super) fn reset(
        &self,
        window: &ComponentInstance,
        opening: Opening,
    ) -> Result<(), Box<dyn Error>> {
        let starting = !opening.jobs.is_empty();
        self.0.reset(opening)?;
        self.clear(window)?;
        if starting {
            // Slint may publish a minimum-size, 1× viewport before Winit
            // creates the real window. Sample once geometry and scale are known.
            let mailbox = Arc::clone(&self.0);
            let weak = window.as_weak();
            if slint::spawn_local(async move {
                if let Some(owner) = weak.upgrade() {
                    drop(owner.window().winit_window().await);
                }
                let queue = Arc::clone(&mailbox);
                if weak
                    .upgrade_in_event_loop(move |owner| {
                        let _resized = owner.invoke("resize-preview", &[]);
                        queue.laid_out();
                    })
                    .is_err()
                {
                    mailbox.laid_out();
                }
            })
            .is_err()
            {
                self.0.laid_out();
            }
        }
        Ok(())
    }
}

impl Drop for SourceViewer {
    fn drop(&mut self) {
        self.0.close();
    }
}

/// Independent preview intents, with committed selection scheduled first.
#[derive(Clone, Copy, Debug)]
enum Target {
    /// A frame chosen by click or keyboard.
    Selected,
    /// The most recent mouse preview.
    Hover,
    /// Original used by the current retained result, identified by result ordinal.
    Inspect(i32),
    /// Speculative fitted photograph, published only through a later request.
    Warm,
    /// Standalone visible tile outside the nearby preview window.
    Tile,
}

/// One source and the catalog revision that gave its ordinal meaning.
#[derive(Debug)]
struct Request {
    /// View that requested these pixels.
    target: Target,
    /// Source ordinal in the current workspace.
    index: i32,
    /// Absolute path recorded when the request was submitted.
    path: PathBuf,
    /// Invalidates old results after replacing or reordering the source list.
    revision: u64,
    /// Physical dimensions of the canvas when the request was queued.
    viewport: [u32; 2],
}

/// A worker completion awaiting either the next redraw or its own UI event.
type Delivery = (Request, Result<Prepared, String>);

/// Pending work is coalesced independently for clicks and hovers.
#[derive(Debug, Default)]
struct Pending {
    /// Unconsumed launch decodes, dropped on the next catalog change.
    opening: Opening,
    /// Defer sampling the launch set until the first window layout.
    awaiting_layout: bool,
    /// Keep the committed frame resident while the pointer explores other sources.
    primary: Option<PathBuf>,
    /// Newest committed selection, if any.
    selected: Option<Request>,
    /// Newest transient preview, if any.
    hover: Option<Request>,
    /// Latest focus attribution preview, if any.
    inspect: Option<Request>,
    /// Speculative fitted rasters in the direction of travel.
    neighbors: VecDeque<(PathBuf, [u32; 2])>,
    /// Small subset offered once to the additional compact readers. The original
    /// queue still owns every request until a valid decode is promoted.
    candidates: VecDeque<PathBuf>,
    /// The first two forward neighbors and first reverse neighbor outrank visible tiles.
    immediate: usize,
    /// Visible and working bands still interested in tile publications.
    bands: [Range<usize>; 2],
    /// Missing thumbnails in display order.
    frames: VecDeque<(usize, PathBuf)>,
    /// One optional sparse probe per TIFF per band. Only a successful probe
    /// consumes the corresponding ordinary thumbnail request.
    sparse: VecDeque<PathBuf>,
    /// Give both general readers fallback work if strip sampling is unavailable.
    sparse_miss: bool,
    /// No concurrent full decodes of a single file, even during hover promotion.
    active: BTreeSet<PathBuf>,
    /// Display samples shared by all decoders, never locked across file I/O.
    cache: Recent<
        Prepared,
        { pancake_ui::PREVIEW_CACHE_ENTRIES },
        { pancake_ui::PREVIEW_CACHE_PIXELS },
    >,
    /// Only demanded frames enter this batch. Prefetch never wakes the UI.
    deliveries: Vec<Delivery>,
    /// The owning workspace was dropped.
    closed: bool,
}

/// Wake the interactive decoder only on changes.
#[derive(Debug, Default)]
struct Mailbox {
    /// Upload validated photographs to the renderer queue on background threads.
    device: Option<PreviewDevice>,
    /// Coalesced interactive and neighboring previews.
    state: Mutex<Pending>,
    /// Signals new input, catalog replacement, or closure.
    ready: Condvar,
    /// Only this source catalog can receive decoded pixels.
    revision: AtomicU64,
}

/// Runnable work is claimed under a short lock, with all file I/O outside it.
impl Pending {
    /// Demand takes precedence over speculative work and standalone tiles.
    fn claim(&mut self, revision: u64, worker: Worker) -> Option<Request> {
        if worker == Worker::Sparse {
            while let Some(path) = self.sparse.pop_front() {
                if self.frames.iter().any(|(_, pending)| *pending == path) {
                    return Some(Request {
                        path,
                        viewport: [0; 2],
                        revision,
                        target: Target::Tile,
                        index: -1,
                    });
                }
            }
            return None;
        }
        if self.awaiting_layout {
            return None;
        }
        if worker == Worker::Compact {
            while let Some(path) = self.candidates.pop_front() {
                if self.active.contains(&path) {
                    continue;
                }
                if let Some(&(_, size)) = self.neighbors.iter().find(|(other, _)| *other == path)
                    && !self.cache.prepared(&path, |raster| raster.fits(size))
                {
                    return Some(Request {
                        path,
                        viewport: size,
                        revision,
                        target: Target::Warm,
                        index: -1,
                    });
                }
            }
            return None;
        }
        let prepared_only = worker == Worker::Ready;
        let can_take = |request: &Request| {
            !self.active.contains(&request.path)
                && (!prepared_only
                    || self
                        .cache
                        .prepared(&request.path, |raster| request.usable(raster)))
        };
        for slot in [&mut self.selected, &mut self.inspect, &mut self.hover] {
            if slot.as_ref().is_some_and(can_take) {
                return slot.take();
            }
        }
        if prepared_only
            || (worker == Worker::Interactive
                && !self.sparse_miss
                && self.neighbors.front().is_some_and(|(path, _)| tiff(path)))
        {
            return None;
        }
        loop {
            if self.immediate == 0
                && let Some((_, path)) = self
                    .frames
                    .iter()
                    .find(|(_, path)| !self.active.contains(path))
            {
                return Some(Request {
                    path: path.clone(),
                    viewport: [0; 2],
                    revision,
                    target: Target::Tile,
                    index: -1,
                });
            }
            let available = self
                .neighbors
                .iter()
                .position(|(path, _)| !self.active.contains(path));
            if self.immediate > 0 && available.is_none_or(|index| index >= self.immediate) {
                self.immediate = 0;
                continue;
            }
            let (path, viewport) = self.neighbors.remove(available?)?;
            self.immediate = self.immediate.saturating_sub(1);
            if !self.cache.prepared(&path, |raster| raster.fits(viewport)) {
                return Some(Request {
                    path,
                    viewport,
                    revision,
                    target: Target::Warm,
                    index: -1,
                });
            }
        }
    }
}

impl Request {
    /// Retain full pane coverage for linked inspection, and fitted coverage on originals.
    fn usable(&self, raster: &Prepared) -> bool {
        match self.target {
            Target::Inspect(_) => raster.covers(self.viewport),
            Target::Tile => false,
            _ => raster.fits(self.viewport),
        }
    }
}

impl Mailbox {
    /// Replace or discard the request that has yet to be consumed.
    /// # Errors
    /// Returns a poisoned synchronization state error.
    fn submit(
        &self,
        target: Target,
        frame: Option<(i32, &Path)>,
        viewport: [u32; 2],
    ) -> Result<(), &'static str> {
        let mut state = self
            .state
            .lock()
            .map_err(|_| "The preview queue is unavailable.")?;
        let request = frame
            .filter(|_| !viewport.contains(&0))
            .map(|(index, path)| Request {
                target,
                index,
                path: path.to_path_buf(),
                revision: self.revision.load(Ordering::Acquire),
                viewport,
            });
        match target {
            Target::Selected => {
                state.primary = request.as_ref().map(|job| job.path.clone());
                state.selected = request;
            }
            Target::Hover => state.hover = request,
            Target::Inspect(_) => state.inspect = request,
            Target::Warm | Target::Tile => return Err("Only visible frames can be requested."),
        }
        drop(state);
        if frame.is_some() {
            self.ready.notify_all();
        }
        Ok(())
    }

    /// Replace low-priority work as the viewer moves through the collection.
    /// # Errors
    /// Returns a poisoned synchronization state error.
    fn warm(
        &self,
        paths: &[PathBuf],
        index: usize,
        viewport: [u32; 2],
        backward: bool,
    ) -> Result<(), &'static str> {
        let neighbors: VecDeque<_> =
            pancake_ui::prefetch_sources(index, paths.len(), backward, viewport)
                .into_iter()
                .filter_map(|ordinal| paths.get(ordinal))
                .map(|path| (path.clone(), viewport))
                .collect();
        let has_work = !neighbors.is_empty();
        let mut state = self
            .state
            .lock()
            .map_err(|_| "The preview queue is unavailable.")?;
        state.immediate = neighbors.len().min(3);
        state.candidates = neighbors
            .iter()
            .take(10)
            .map(|(path, _)| path.clone())
            .collect();
        state.neighbors = neighbors;
        drop(state);
        if has_work {
            self.ready.notify_all();
        }
        Ok(())
    }

    /// Refresh pending tiles without revoking in-flight work in overlapping bands.
    /// # Errors
    /// Returns a synchronization failure.
    fn tiles(
        &self,
        bands: [Range<usize>; 2],
        missing: Vec<(usize, PathBuf)>,
    ) -> Result<(), &'static str> {
        let mut state = self
            .state
            .lock()
            .map_err(|_| "The preview queue is unavailable.")?;
        state.bands = bands;
        state.sparse = missing
            .iter()
            .filter(|(_, path)| tiff(path))
            .map(|(_, path)| path.clone())
            .collect();
        state.frames = missing.into();
        drop(state);
        self.ready.notify_all();
        Ok(())
    }

    /// Promote work that became visible while decoding. A resize can also replace
    /// the provisional canvas dimensions observed at startup before sampling.
    fn promote(&self, request: &mut Request) -> bool {
        let Ok(mut state) = self.state.lock() else {
            return false;
        };
        if state.closed || request.revision != self.revision.load(Ordering::Acquire) {
            return false;
        }
        let state = &mut *state;
        for slot in [&mut state.selected, &mut state.inspect, &mut state.hover] {
            if let Some(demand) = slot.take_if(|pending| pending.path == request.path) {
                *request = demand;
                return true;
            }
        }
        if matches!(request.target, Target::Tile | Target::Warm)
            && let Some(index) = state
                .neighbors
                .iter()
                .position(|(path, _)| *path == request.path)
            && let Some((_, size)) = state.neighbors.remove(index)
        {
            if index < state.immediate {
                state.immediate = state.immediate.saturating_sub(1);
            }
            request.target = Target::Warm;
            request.viewport = size;
        }
        true
    }

    /// Attach a pending thumbnail to a file already being read.
    fn tile(&self, request: &Request) -> Option<usize> {
        let mut state = self.state.lock().ok()?;
        if request.revision != self.revision.load(Ordering::Acquire) {
            return None;
        }
        let slot = state
            .frames
            .iter()
            .position(|(_, path)| *path == request.path)?;
        state.frames.remove(slot).map(|(index, _)| index)
    }

    /// A tile can outlive a scroll only if the catalog still needs that row.
    fn accepts(&self, revision: u64, index: usize) -> bool {
        self.state.lock().is_ok_and(|state| {
            !state.closed
                && self.revision.load(Ordering::Acquire) == revision
                && state.bands.iter().any(|band| band.contains(&index))
        })
    }

    /// Drop pending work and display samples on catalog replacement.
    /// # Errors
    /// Returns a synchronization failure.
    fn reset(&self, opening: Opening) -> Result<(), &'static str> {
        let mut state = self
            .state
            .lock()
            .map_err(|_| "The preview queue is unavailable.")?;
        let _previous = self.revision.fetch_add(1, Ordering::AcqRel);
        *state = Pending {
            awaiting_layout: !opening.jobs.is_empty(),
            opening,
            ..Pending::default()
        };
        drop(state);
        Ok(())
    }

    /// Allow the first real viewport to supersede the provisional layout.
    fn laid_out(&self) {
        if let Ok(mut state) = self.state.lock() {
            state.awaiting_layout = false;
            self.ready.notify_all();
        }
    }

    /// Signal every waiting decoder when the owning workspace closes.
    fn close(&self) {
        if let Ok(mut state) = self.state.lock() {
            state.closed = true;
            self.ready.notify_all();
        }
    }

    /// Wait for an available request or shutdown.
    fn receive(&self, worker: Worker) -> Option<Request> {
        let mut state = self.state.lock().ok()?;
        while !state.closed {
            if let Some(job) = state.claim(self.revision.load(Ordering::Acquire), worker) {
                // A grid read must never block a full preview of the same path.
                if worker != Worker::Sparse {
                    let _started = state.active.insert(job.path.clone());
                }
                return Some(job);
            }
            state = self.ready.wait(state).ok()?;
        }
        drop(state);
        None
    }

    /// If a strip probe failed, let both full readers handle fallback work.
    fn sparse_miss(&self, revision: u64) {
        if let Ok(mut state) = self.state.lock()
            && self.revision.load(Ordering::Acquire) == revision
            && !state.sparse_miss
        {
            state.sparse_miss = true;
            self.ready.notify_all();
        }
    }

    /// Let queued demand reuse a just-completed speculative decode.
    fn finished(&self, request: &Request) {
        if let Ok(mut state) = self.state.lock()
            && self.revision.load(Ordering::Acquire) == request.revision
        {
            let _released = state.active.remove(&request.path);
            self.ready.notify_all();
        }
    }

    /// Only reuse a raster with a freshly validated stamp and sufficient resolution.
    fn cached(&self, request: &Request, key: &ImageKey) -> Option<Prepared> {
        let mut state = self.state.lock().ok()?;
        if self.revision.load(Ordering::Acquire) != request.revision {
            return None;
        }
        state.cache.get(key, |raster| request.usable(raster))
    }

    /// Take an early decode once, ignoring work from another catalog or file version.
    fn opening(&self, request: &Request, key: &ImageKey) -> Option<Source> {
        let job = {
            let mut state = self.state.lock().ok()?;
            if self.revision.load(Ordering::Acquire) != request.revision {
                return None;
            }
            state.opening.take(&request.path)?
        };
        let (stamp, source) = job.recv().ok()?;
        (stamp == *key).then_some(source)
    }

    /// Return true only when a new batch needs a UI wake.
    fn stage(&self, request: Request, preview: Result<Prepared, String>) -> bool {
        let Ok(mut state) = self.state.lock() else {
            return false;
        };
        if state.closed || request.revision != self.revision.load(Ordering::Acquire) {
            return false;
        }
        let wake = state.deliveries.is_empty();
        state.deliveries.push((request, preview));
        wake
    }

    /// Detach the entire batch before touching Slint. Only one event can win.
    fn take_ready(&self) -> Vec<Delivery> {
        self.state
            .lock()
            .ok()
            .map_or_else(Vec::new, |mut state| std::mem::take(&mut state.deliveries))
    }

    /// A completion missed by the current draw should not wait for the
    /// toolkit's next animation tick. Winit coalesces pending redraws.
    fn deliver(&self, window: &ComponentInstance, wake: bool) {
        let mut changed = false;
        for (request, preview) in self.take_ready() {
            if request.revision == self.revision.load(Ordering::Acquire) {
                match publish(window, &request, preview) {
                    Ok(shown) => changed |= shown,
                    Err(error) => show_error(window, &error.to_string()),
                }
            }
        }
        if wake && changed {
            let _requested = window
                .window()
                .with_winit_window(slint::winit_030::winit::window::Window::request_redraw);
        }
    }

    /// Cache only current-catalog display pixels.
    fn remember(&self, revision: u64, key: ImageKey, raster: Prepared) {
        if let Ok(mut state) = self.state.lock()
            && self.revision.load(Ordering::Acquire) == revision
            && !state.closed
        {
            let pixels = raster.pixels();
            let Pending { cache, primary, .. } = &mut *state;
            cache.remember_preserving(key, raster, pixels, primary.as_deref());
        }
    }
}

/// Deliver a requested thumbnail from the same decoded file as the viewer.
fn publish_tile(
    mailbox: &Arc<Mailbox>,
    window: &Weak<ComponentInstance>,
    request: &Request,
    sample: impl FnOnce() -> Option<PreviewRaster>,
) {
    let Some(index) = mailbox.tile(request) else {
        return;
    };
    let tile = sample();
    let revision = request.revision;
    let delivery = Arc::clone(mailbox);
    let _sent = window.upgrade_in_event_loop(move |window| {
        if delivery.accepts(revision, index)
            && let Ok(Value::Model(model)) = window.get_property("thumbnails")
        {
            let photo = tile.map_or_else(
                || Preview::default().into_source_state(-1, true),
                |raster| raster.into_preview().into_source(),
            );
            model.set_row_data(index, photo);
        }
    });
}

/// Check ready samples before decoding. Keep a tile from the same decode when needed.
/// # Errors
/// Returns metadata, sampling and file errors.
fn load(
    mailbox: &Arc<Mailbox>,
    window: &Weak<ComponentInstance>,
    request: &mut Request,
    worker: Worker,
) -> Result<Option<Prepared>, String> {
    let key = ImageKey::source(&request.path)?;
    if let Some(raster) = mailbox.cached(request, &key) {
        return Ok(Some(raster));
    }
    if worker != Worker::Compact
        && matches!(
            request.target,
            Target::Selected | Target::Hover | Target::Warm
        )
        && tiff(&request.path)
        && let Some(raster) = PreviewRaster::strip_fit(&request.path, request.viewport)
    {
        if ImageKey::source(&request.path)? != key {
            return Err("Source changed during preview decode.".into());
        }
        let preview = raster.prepare(mailbox.device.as_ref());
        mailbox.remember(request.revision, key, preview.clone());
        return Ok(Some(preview));
    }
    let source = if let Some(early) = mailbox.opening(request, &key) {
        early
    } else if worker == Worker::Compact {
        // A failed speculative admission leaves the original request in place.
        let Some(source) = compact(&request.path) else {
            return Ok(None);
        };
        source
    } else {
        Source::open(&request.path)?
    };
    if !mailbox.promote(request) {
        return Ok(None);
    }
    if ImageKey::source(&request.path)? != key {
        return Err("Source changed during preview decode.".into());
    }
    publish_tile(mailbox, window, request, || {
        PreviewRaster::sample(&source, Quality::Thumbnail).ok()
    });
    let quality = match request.target {
        Target::Tile => None,
        Target::Inspect(_) => Some(Quality::Viewport(request.viewport)),
        _ => Some(Quality::Fit(request.viewport)),
    };
    let raster = quality
        .map(|quality| PreviewRaster::sample(&source, quality))
        .transpose();
    if ImageKey::source(&request.path)? != key {
        return Err("Source changed during preview decode.".into());
    }
    let raster = raster?.map(|frame| frame.prepare(mailbox.device.as_ref()));
    if let Some(preview) = &raster {
        mailbox.remember(request.revision, key, preview.clone());
    }
    Ok(raster)
}

/// Post finished rasters to the UI thread without waiting for a frame or timer.
fn decode_requests(mailbox: &Arc<Mailbox>, window: &Weak<ComponentInstance>, worker: Worker) {
    while let Some(mut request) = mailbox.receive(worker) {
        if worker == Worker::Sparse {
            if let Ok(key) = ImageKey::source(&request.path)
                && let Some(tile) = PreviewRaster::strip_thumbnail(&request.path)
                && ImageKey::source(&request.path).is_ok_and(|current| current == key)
            {
                publish_tile(mailbox, window, &request, || Some(tile));
            } else {
                mailbox.sparse_miss(request.revision);
            }
            continue;
        }
        let result = load(mailbox, window, &mut request, worker);
        if result.is_err() {
            publish_tile(mailbox, window, &request, || None);
        }
        mailbox.finished(&request);
        if matches!(request.target, Target::Warm | Target::Tile)
            || request.revision != mailbox.revision.load(Ordering::Acquire)
        {
            continue;
        }
        let Some(preview) = result.transpose() else {
            continue;
        };
        if !mailbox.stage(request, preview) {
            continue;
        }
        let delivery = Arc::clone(mailbox);
        if window
            .upgrade_in_event_loop(move |window| delivery.deliver(&window, true))
            .is_err()
        {
            return;
        }
    }
}

/// Check that a queued preview still belongs to what the user is viewing.
fn showing(window: &ComponentInstance, property: &str, index: i32) -> bool {
    window
        .get_property(property)
        .is_ok_and(|value| value == Value::from(index))
}

/// Upgrade the active frame, including a hover that was committed during decode.
/// # Errors
/// Returns the committed frame's decode error or a workspace binding error.
fn publish(
    window: &ComponentInstance,
    request: &Request,
    preview: Result<Prepared, String>,
) -> Result<bool, Box<dyn Error>> {
    let index = request.index;
    if let Target::Inspect(result) = request.target {
        if window.get_property("inspecting-source")? == true.into()
            && showing(window, "selected-result", result)
            && showing(window, "inspect-frame", index)
        {
            match preview {
                Ok(raster) if raster.covers(viewport(window)?) => {
                    pancake_workspace::presentation::show_inspect_preview(
                        window,
                        raster.into_preview()?.with_index(index),
                    )?;
                }
                Ok(_) => {}
                Err(_) => window.set_property(
                    "inspect-preview",
                    pancake_workspace::presentation::photo(Image::default(), 0, 0, index, true),
                )?,
            }
        }
        return Ok(false);
    }
    let (property, raster) = if showing(window, "selected-source", index) {
        window.set_property("source-preview-failed", preview.is_err().into())?;
        ("source-preview", preview?)
    } else if showing(window, "hovered-source", index) {
        let Ok(raster) = preview else {
            window.set_property(
                "hover-preview",
                Preview::default().into_source_state(index, true),
            )?;
            return Ok(true);
        };
        ("hover-preview", raster)
    } else {
        return Ok(false);
    };
    if raster.fits(viewport(window)?) {
        window.set_property(property, raster.into_preview()?.with_index(index))?;
        return Ok(true);
    }
    Ok(false)
}

#[cfg(test)]
mod tests;
