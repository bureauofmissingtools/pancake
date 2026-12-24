//! Worker-owned decoding with bounded Slint display rasters.

use std::collections::VecDeque;

use js_sys::Function;
use pancake_ui::{PREVIEW_CACHE_ENTRIES, PREVIEW_CACHE_PIXELS};
use serde::Deserialize;
use serde_json::json;
use slint::{Image, Rgba8Pixel, SharedPixelBuffer};

use super::send;
use crate::presentation::{Geometry, SourceDetail, UiResult, photo};

/// A place a worker-decoded original can be shown.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum Target {
    /// Current source selected in the viewer.
    Selected,
    /// Temporary thumbnail hover.
    Hover,
    /// The actual original behind the current cursor, keyed by its file handle.
    Inspect(u32),
    /// Independently replaceable source crop for the current pan and zoom.
    Detail,
}

impl Target {
    /// Coalesce repeated demands independently of other viewer modes.
    const fn queue(self) -> &'static str {
        match self {
            Self::Hover => "hover",
            Self::Selected => "source",
            Self::Inspect(_) => "inspect",
            Self::Detail => "detail",
        }
    }
}

/// Sampled renderer pixels with independent original dimensions.
#[derive(Clone, Debug)]
pub(super) struct Picture {
    /// Image assigned to Slint's renderer.
    pub(super) image: Image,
    /// Width of the original frame.
    pub(super) width: u32,
    /// Height of the original frame.
    pub(super) height: u32,
}

/// Worker transport format shared by originals, thumbnails and stacked previews.
#[derive(Clone, Copy, Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct Sample {
    /// Geometry of the original before display sampling.
    pub(super) geometry: Geometry,
    /// Physical pixel width of the transferred raster.
    preview_width: u32,
    /// Physical pixel height of the transferred raster.
    preview_height: u32,
}

impl Picture {
    /// Use the worker's completed display samples immediately.
    /// # Errors
    /// Returns an invalid display raster.
    pub(super) fn decode(bytes: &[u8], sample: Sample) -> UiResult<Self> {
        Ok(Self {
            image: rgba(bytes, sample.preview_width, sample.preview_height)?,
            width: sample.geometry.width,
            height: sample.geometry.height,
        })
    }

    /// Keep only a raster that covers the physical canvas.
    pub(super) fn covers(&self, view: [u32; 2]) -> bool {
        let size = self.image.size();
        let [width, height] = view;
        pancake_ui::covers_viewport(
            size.width,
            size.height,
            self.width,
            self.height,
            width,
            height,
        )
    }

    /// Only fitted photographs may omit pixels behind the viewer matte.
    pub(super) fn fits(&self, [width, height]: [u32; 2]) -> bool {
        let size = self.image.size();
        pancake_ui::covers_fit(
            size.width,
            size.height,
            self.width,
            self.height,
            width,
            height,
        )
    }

    /// Convert to the shared Slint source model.
    pub(super) fn into_value(self, index: i32) -> slint_interpreter::Value {
        photo(self.image, self.width, self.height, index, false)
    }

    /// Count display pixels for cache admission.
    fn area(&self) -> u64 {
        let size = self.image.size();
        u64::from(size.width).saturating_mul(u64::from(size.height))
    }
}

/// Copy transferred RGBA samples directly into the shared renderer's pixel format.
/// # Errors
/// Returns a length that does not match the reported image dimensions.
pub(super) fn rgba(bytes: &[u8], width: u32, height: u32) -> UiResult<Image> {
    let len = usize::try_from(width)?
        .checked_mul(usize::try_from(height)?)
        .and_then(|pixels| pixels.checked_mul(4));
    if len != Some(bytes.len()) || width == 0 || height == 0 {
        return Err("The browser preview raster does not match its dimensions.".into());
    }
    Ok(Image::from_rgba8(
        SharedPixelBuffer::<Rgba8Pixel>::clone_from_slice(bytes, width, height),
    ))
}

/// Worker request identity, original, and whoever currently needs its pixels.
#[derive(Clone, Debug)]
struct Requested {
    /// Unique token returned by the decoder.
    id: u32,
    /// File handle key held by the host.
    file: u32,
    /// Deliver visible work to this view. A warm decode only fills the cache.
    target: Option<Target>,
    /// Physical viewport requested for the raster.
    view: [u32; 2],
}

/// Bounded selection, hover, inspection, and neighboring requests.
#[derive(Debug, Default)]
pub(super) struct Previews {
    /// Stable keys prevent stale selections from changing the canvas.
    next: u32,
    /// At most one demand per worker queue and a bounded warm window.
    waiting: Vec<Requested>,
    /// Recently decoded Slint rasters shared across source views.
    recent: VecDeque<(u32, Picture)>,
}

impl Previews {
    /// Request an original for a particular view, reusing a suitable decoded raster.
    /// # Errors
    /// Returns a browser dispatch failure or exhausted request identity.
    pub(super) fn request(
        &mut self,
        host: &Function,
        target: Target,
        file: u32,
        view: [u32; 2],
    ) -> UiResult<Option<Picture>> {
        let inspect = matches!(target, Target::Inspect(_));
        if let Some(index) = self.recent.iter().position(|(id, picture)| {
            *id == file
                && if inspect {
                    picture.covers(view)
                } else {
                    picture.fits(view)
                }
        }) && let Some(entry) = self.recent.remove(index)
        {
            let picture = entry.1.clone();
            self.recent.push_back(entry);
            self.drop_target(host, target)?;
            return Ok(Some(picture));
        }
        if self.waiting.iter().any(|pending| {
            pending.target == Some(target) && pending.file == file && pending.view == view
        }) {
            return Ok(None);
        }
        self.release(target);
        // Keep the worker token when a prepared neighbor becomes demand.
        let request = if !inspect
            && let Some(entry) = self
                .waiting
                .iter_mut()
                .find(|entry| entry.target.is_none() && entry.file == file && entry.view == view)
        {
            entry.target = Some(target);
            entry.id
        } else {
            self.insert(file, Some(target), view)?
        };
        send(
            host,
            &json!({ "type": "preview", "target": target.queue(), "id": request, "file": file, "viewport": view }),
        )?;
        Ok(None)
    }

    /// Replace the pending crop without admitting it into the Fit cache.
    /// # Errors
    /// Returns a failed worker dispatch or exhausted request ID.
    pub(super) fn request_detail(
        &mut self,
        host: &Function,
        file: u32,
        detail: SourceDetail,
    ) -> UiResult {
        self.waiting
            .retain(|pending| pending.target != Some(Target::Detail));
        let id = self.insert(file, Some(Target::Detail), detail.size)?;
        send(
            host,
            &json!({"type":"preview", "target":"detail", "file":file,
            "id":id, "viewport":detail.size, "region":detail.region}),
        )
    }

    /// A superseded source can still serve a reversal. The following warm
    /// window retains only useful work, with no right to paint the old demand.
    fn release(&mut self, target: Target) {
        self.waiting.retain_mut(|pending| {
            if pending
                .target
                .is_none_or(|active| active.queue() != target.queue())
            {
                return true;
            }
            if matches!(target, Target::Hover | Target::Selected) {
                pending.target = None;
                return true;
            }
            false
        });
    }

    /// Cancel the queued demand for a view without touching any other view.
    /// # Errors
    /// Returns a browser dispatch failure.
    pub(super) fn drop_target(&mut self, host: &Function, target: Target) -> UiResult {
        self.release(target);
        send(
            host,
            &json!({ "type": "drop-preview", "target": target.queue() }),
        )
    }

    /// Retain useful in-flight requests as the direction or anchor changes.
    /// # Errors
    /// Returns a dispatch failure or exhausted request identity.
    pub(super) fn warm(
        &mut self,
        host: &Function,
        neighbors: impl IntoIterator<Item = u32>,
        view: [u32; 2],
    ) -> UiResult {
        let mut requests = Vec::new();
        let mut wanted = Vec::new();
        for file in neighbors {
            if self
                .recent
                .iter()
                .any(|(id, picture)| *id == file && picture.fits(view))
                || self.waiting.iter().any(|entry| {
                    entry.file == file
                        && entry.view == view
                        && matches!(entry.target, Some(Target::Hover | Target::Selected))
                })
            {
                continue;
            }
            let id =
                if let Some(pending) = self.waiting.iter().find(|entry| {
                    entry.target.is_none() && entry.file == file && entry.view == view
                }) {
                    pending.id
                } else {
                    self.insert(file, None, view)?
                };
            wanted.push(id);
            requests.push(json!({ "type": "preview", "id": id, "file": file, "viewport": view }));
        }
        self.waiting
            .retain(|entry| entry.target.is_some() || wanted.contains(&entry.id));
        send(
            host,
            &json!({ "type": "warm-previews", "requests": requests }),
        )
    }

    /// Discard a late reply before copying its potentially large RGBA buffer.
    pub(super) fn accepts(&self, id: u32) -> bool {
        self.waiting.iter().any(|entry| entry.id == id)
    }

    /// Invalidate visual requests when ordinals or the workspace change.
    pub(super) fn clear(&mut self) {
        self.waiting.clear();
        self.recent.clear();
    }

    /// Retain the matching raster and return its current consumer, if any.
    pub(super) fn received(&mut self, request: u32, picture: Picture) -> Option<Target> {
        let index = self.waiting.iter().position(|entry| entry.id == request)?;
        let entry = self.waiting.remove(index);
        if !matches!(entry.target, Some(Target::Detail)) && picture.area() <= PREVIEW_CACHE_PIXELS {
            self.recent.retain(|(id, _)| *id != entry.file);
            self.recent.push_back((entry.file, picture));
            while self.recent.len() > PREVIEW_CACHE_ENTRIES
                || self
                    .recent
                    .iter()
                    .map(|(_, picture)| picture.area())
                    .sum::<u64>()
                    > PREVIEW_CACHE_PIXELS
            {
                let _evicted = self.recent.pop_front();
            }
        }
        entry.target
    }

    /// Consume a failure only if this request still belongs to a view.
    pub(super) fn failed(&mut self, request: u32) -> Option<Target> {
        let index = self.waiting.iter().position(|entry| entry.id == request)?;
        self.waiting.remove(index).target
    }

    /// Record an ID before dispatch so late messages can be identified.
    /// # Errors
    /// Returns exhaustion of preview request identities.
    fn insert(&mut self, file: u32, target: Option<Target>, view: [u32; 2]) -> UiResult<u32> {
        self.next = self
            .next
            .checked_add(1)
            .ok_or("Too many preview requests in this workspace.")?;
        self.waiting.push(Requested {
            id: self.next,
            file,
            target,
            view,
        });
        Ok(self.next)
    }
}
