# Pancake Stacker UI responsiveness audit

24 December 2026 · [f90a7a70](https://github.com/bureauofmissingtools/pancake/tree/f90a7a7018a82a0c0119cc91bd7a27368430173d) · [BUE-299](https://linear.app/missing-tools/issue/BUE-299) · [Reproduction guide](README.md)

**Pancake can already switch photographs in about 4 ms when the right pixels are ready and the stack is short. It runs out of ready photographs after two steps.** In eight rapid forward sweeps over 24 MP JPEGs, the viewer showed frames 1, 2 and 8 every time. Frame 2 stayed visible for a median 408 ms. The last photograph appeared 214 ms after the last input. Mouse hover and arrow keys had the same failure pattern.

There is a second problem with long stacks. With smaller photographs that all kept up in a 12-file stack, **zero of seven intermediate steps** met the next input deadline at 4,096 files in each of four sweeps. Improving the decoder alone will leave this delay in place.

Start by making ready images immediately available to the UI, building an exact-size preview for each likely destination ahead of input, and limiting filmstrip work to the visible area. Measure all three independently. This is an audit of the existing implementation. No product behavior changed.

## What appeared on screen

The desktop test opened a fresh application profile, waited for the first photograph and nine full tiles, alternated between frames 0 and 1, then swept from 0 to 8 and back with a pause between phases. Each input targeted a different frame in the sweep. The pointer moved over tile centers without clicking. Keyboard input consisted of discrete Right and Left key presses on the focused canvas. Frame indices start at zero.

| Stack and input interval | Arrow keys, frames shown | Hover, frames shown | Final wait, keys / hover |
| --- | --- | --- | --- |
| 12 × 1200×800 JPEG, 33 ms | 8/8 | 8/8 | 3 / 3 ms |
| 12 × 6000×4000 JPEG, 250 ms | 8/8 | 8/8 | 4 / 4 ms |
| Same, 100 ms | 5/8 | 6/8 | 197 / 192 ms |
| Same, 33 ms, four trials each | 3/8 | 3/8 | 215 / 211 ms median |
| Same, 33 ms, 2× display scale | 3/8 | 3/8 | 236 / 226 ms |
| 12 × 4000×6000 JPEG, 33 ms | 3/8 | 3/8 | 220 / 213 ms |
| 12 × 6000×4000 JPEG with sRGB profile, 33 ms | 3/8 | 3/8 | 623 / 605 ms |
| 12 × 6000×4000 uncompressed 8-bit RGB TIFF, 33 ms | 3/8 | 3/8 | 208 / 374 ms |

Counts include a destination that appeared after input stopped. The first seven steps have a stricter deadline, the next input. In the eight main 33 ms trials, **16 of 56** intermediate requests met that deadline. All 16 were the first two steps and took 3.1–8.3 ms, median 3.9 ms. None of steps 3–7 appeared. The combined final wait ranged from 203 to 236 ms. Other table cells are individual observations unless indicated. Small differences between individual trials do not establish a faster input method.

### A single keyboard sweep, in milliseconds

| Time from first key | Observed event |
| ---: | --- |
| 0 | Request 1. It appears at 4.5. |
| 33 | Request 2. File 3 opens at 33.4. Frame 2 appears at 36.9. |
| 66, 99, 132, 165 | Request 3, 4, 5, 6. File 6 opens at 170.1. |
| 198, 231 | Request 7 and 8. File 8 opens at 306.8. |
| 447 | Frame 8 appears. The last key waited about 76 ms before the file opened and 140 ms more for the photograph. |

This is run 4. File opens help explain the timing but do not identify threads. The [decoder](../../../pancake/crates/pancake-gui/src/filmstrip/viewer.rs#L315) replaces pending work and finishes an active decode. When the user moves faster than the decoder, an intermediate decode can finish too late to display. Coalescing bounds the queue and avoids replaying old steps, but it cannot fill the gap.

**Returning to a selected photograph is special.** On reverse hover, frame 0 was still the committed selection. Returning to its tile cleared hover and showed it in 2.2–2.8 ms, even though the middle of the sweep still skipped. Reverse arrow navigation had changed selection throughout and took 206–222 ms to return. The [100 ms hover exit timer](../../../pancake/crates/pancake-workspace/src/workspace.slint#L4240) is for leaving the strip. Entry dispatch is immediate. Shortening that timer would not fix the forward gaps.

### Loading and stack length

In the eight main launches the window mapped at a median **143 ms**, the first photograph appeared at **387 ms** and all nine full tiles were visible at **2.38 s**. The first tagged JPEG took 904–946 ms. In the untagged keyboard trace above, file 0 opened three times before first paint. With the profile, five opens preceded first paint in the keyboard run. The separate tile and viewer jobs and profile fallback account for repeated work. Instrument initial and settled viewport sizes before assigning every extra open to a cause.

Holding resolution at 1200×800 and moving over the same first nine positions isolates sensitivity to catalog size. Every extra file uses a distinct path and repeats the original 12-frame pattern. These runs do not require scrolling.

| Files | First photograph, keys / hover runs | Intermediate steps before next input, keys / hover | Last wait, keys / hover |
| ---: | --- | --- | --- |
| 12 | 154 / 146 ms | 7 / 7 | 3 / 3 ms |
| 100 | 169 / 146 ms | 7 / 7 | 6 / 5 ms |
| 500 | 203 / 189 ms | 7 / 7 | 13 / 14 ms |
| 1,000 | 258 / 258 ms | 7 / 6 | 28 / 26 ms |
| 4,096, two trials each | 567–588 / 534–569 ms | 0 / 0 in both trials | 84–131 / 204–264 ms |

At 1,000 files and 17 ms between inputs, neither modality met any of the seven intermediate deadlines. The [filmstrip](../../../pancake/crates/pancake-workspace/src/workspace.slint#L2280) repeats a FrameTile for every frame inside a ScrollView. [Thumbnail bands](../../../pancake/crates/pancake-ui/src/selection.rs#L221) limit decoded pixels, but the declared tile count still scales with the catalog. The [model](../../../pancake/crates/pancake-gui/src/filmstrip.rs#L66) also installs a placeholder per source. Full model construction, layout, accessibility and paint are candidates. Isolating the contribution of each requires profiling. Test a virtualized strip against the same trace before rewriting input handling.

## Where preview time goes

Median milliseconds for five measured calls after one warm-up per case, using a **1920×1080 physical pane**. The native viewer column calls the file-to-raster path on a cache miss. Tile time includes decoding and dropping the original. Resident time starts with an already decoded float image. The last two columns time a packaged Wasm worker request through receipt of RGBA bytes. These stages are separate experiments and should not be added to the input timings.

| File | Native viewer | Native tile | Native resident | Chrome viewer | Chrome tile |
| --- | ---: | ---: | ---: | ---: | ---: |
| Small JPEG | 4.1 | 4.7 | 9.3 | 24.8 | 14.3 |
| 24 MP JPEG | 131.7 | 257.3 | 11.0 | 416.8 | 330.9 |
| 24 MP portrait JPEG | 142.6 | 251.1 | 15.4 | 465.4 | 332.1 |
| 24 MP JPEG with sRGB profile | 390.4 | 251.4 | 18.5 | 484.7 | 334.3 |
| 24 MP TIFF | 210.0 | 197.3 | 11.2 | 176.0 | 99.0 |

- **One slow job can block a ready image.** Desktop [cache lookup](../../../pancake/crates/pancake-gui/src/filmstrip/viewer.rs#L352) occurs inside the single viewer worker after a filesystem metadata check. Selected, inspected and hovered requests precede speculative work only when the worker chooses its next task. Even a cached reversal can wait behind an active neighbor. The 24 MP file path delivers roughly 7.6 new rasters/s on this host. A 33 ms cadence needs about 30/s. A deeper queue cannot close that gap.
- **The viewer only looks one position each way.** [Neighbors](../../../pancake/crates/pancake-ui/src/selection.rs#L207) are +1 and −1. Desktop hover can reverse that order. [Keyboard focus](../../../pancake/crates/pancake-gui/src/filmstrip.rs#L97) always requests forward first. Browser warming also uses the fixed order. [Desktop](../../../pancake/crates/pancake-gui/src/preview.rs#L281) and [browser](../../../pancake/crates/pancake-workspace/src/browser/previews.rs#L225) each cap recent source rasters at four entries and 16,777,216 pixels, or 64 MiB of RGBA. Visible images, result caches, decoder buffers and GPU copies are additional. Desktop caches source pixels and creates a Slint image on delivery. Its explicit retained GPU texture path is for results.
- **A tiny tile can cost more than the viewer.** The [tile thread](../../../pancake/crates/pancake-gui/src/filmstrip.rs#L306) decodes a full float RGB image to make a 158×106 tile for a 6000×4000 original. The RGB plane alone is about 275 MiB. The untagged [JPEG viewer](../../../pancake/src/preview.rs#L39) can resize from byte samples. With an embedded profile, [display_jpeg](../../../pancake/src/image_io/mod.rs#L438) finishes decoding before rejecting the fast path, then Raster::source decodes the file again. Preserve orientation and color management while reusing that first decode. [Profile conversion](../../../pancake/src/color.rs#L171) is called per pixel when a transform is needed.
- **Browser work can be discarded twice.** A [browser cache hit](../../../pancake/crates/pancake-workspace/src/browser/previews.rs#L139) is available immediately. A miss receives a new request ID. Warming replaces old pending warm IDs. The [worker](../../../pancake/crates/pancake-web/site/worker.js#L79) matches IDs, so a warm decode promoted to visible demand for the same file can finish with an unrecognized ID, then run again. Key shared work by file version and raster requirement, with independently revocable consumers. [preview_file](../../../pancake/crates/pancake-web/src/worker.rs#L688) reads and decodes the complete file into float RGB. The [resize pool](../../../pancake/src/preview/resize.rs) is native only. RGBA already travels as transferable bytes. The [host](../../../pancake/crates/pancake-workspace/src/browser/previews.rs#L99) still copies into Slint storage.
- **Browser startup needs separate measurement.** The built workspace and engine Wasm files were 15.0 and 16.7 MiB before transport compression. The workspace is preloaded. The isolated source worker's first JPEG took 2.54 s including initialization in a fresh Chrome session. The test used local assets and excluded the app window. The normal app can overlap startup and [route inspection to a second worker](../../../pancake/crates/pancake-web/site/worker.js#L264).

## How many pixels are actually useful?

[Slint](../../../pancake/crates/pancake-workspace/src/workspace.slint#L2505) correctly reports physical pane dimensions, including display scale. The [sampling function](../../../pancake/src/preview.rs#L191) and [coverage check](../../../pancake/crates/pancake-ui/src/viewer.rs#L5) demand both pane axes. [Fit](../../../pancake/crates/pancake-ui/src/viewer.rs#L44) instead stops at whichever edge is reached first. Empty matte is included in the sampling demand.

| Original in a 1920×1080 pane | Current raster | Needed at Fit | Current / needed RGBA | Excess area factor |
| --- | --- | --- | --- | ---: |
| 6000×4000 | 1920×1280 | 1620×1080 | 9.38 / 6.67 MiB | 1.40× |
| 4000×6000 | 1920×2880 | 720×1080 | 21.09 / 2.97 MiB | 7.11× |
| 6000×1500 | 4320×1080 | 1920×480 | 17.80 / 3.52 MiB | 5.06× |

The panorama is calculated. The first two sizes were also observed in the probes. For an already decoded portrait, supplying the fitted bounds reduced sampling from 15.4 to 8.7 ms. Landscape went from 11.0 to 10.8 ms. This saves memory and transfer even when original decode dominates. In a 3840×2160 physical pane a portrait currently requests 3840×5760, **84.4 MiB**, ineligible for the recent cache. At Fit it needs 1440×2160, **11.9 MiB**.

**Zoom has the opposite problem.** The [ordinary canvas](../../../pancake/crates/pancake-workspace/src/workspace.slint#L2732) stretches its existing raster as zoom changes. Its viewport does not change when only the zoom or pan changes. At 1:1, a 6000×4000 original reduced to 1920×1280 cannot show actual sensor detail. Retouch already has a separate detail region. A Fit change by itself would make ordinary zoom softer.

Use one shared geometry calculation for rendering, sampling, cache admission and publication. At Fit take the minimum of 1 and both physical pane-to-image ratios, then round the displayed extent outward. For zoom, intersect the displayed image with each pane, map back through zoom, pan, crop and registration, and request the visible region at one sample per physical pixel up to original resolution. Include filter margins and reuse neighboring tiles. Keep a fitted base layer beneath detail. Require the correct source, scale and region before counting a frame as sharp. A 160-pixel thumbnail does not qualify.

## Other places the interface can stall

These findings come from the code path. The desktop input benchmark did not time these operations.

| Trigger | Work at risk | First change to test |
| --- | --- | --- |
| Opening many files or switching tabs | [Sources::add](../../../pancake/crates/pancake-gui/src/sources/mod.rs#L69) canonicalizes and checks files synchronously. [Tab activation](../../../pancake/crates/pancake-gui/src/session/projects.rs#L579) resets both caches, rebuilds lists, restores a view and persists the catalog. | Stage metadata off-thread and publish a validated catalog once. Reuse unchanged file identities across tabs and reorder events. |
| Stack completion | The [UI callback](../../../pancake/crates/pancake-gui/src/session.rs#L877) calls [retain](../../../pancake/crates/pancake-gui/src/session/projects.rs#L1164), which [writes and synchronizes the full result](../../../pancake/crates/pancake-gui/src/session/projects/cache.rs#L63) and produces a thumbnail. | Prepare a preview and durable backing on a worker. Preserve recovery and surface storage failures before confirming persistence. |
| Comparing results, resizing, depth view | [show_stacked_preview](../../../pancake/crates/pancake-gui/src/session.rs#L320) calls [load](../../../pancake/crates/pancake-gui/src/session/projects/cache.rs#L158) before checking its display cache. A nonresident result can require a disk read even on a display hit. Sampling, depth rasterization and optional texture upload run from the UI callback. | Present a valid cached image first. Load exact result planes asynchronously for consumers that need them. Coalesce resize work and reject stale replies. |
| Inspecting a result or scrubbing Retouch originals | [Inspect](../../../pancake/crates/pancake-gui/src/session.rs#L1408) requests an original on frame changes through the same decoder. [Retouch](../../../pancake/crates/pancake-workspace/src/workspace.slint#L3788) keeps the latest destination behind one active capture. A [first donor visit](../../../pancake/crates/pancake-gui/src/session/retouch.rs#L392) can verify, decode, resize and retain the original. | Show a registered preview while resolving the exact donor. Keep painting disabled until that donor is verified. Exercise Shift+wheel, Shift+drag and Shift+arrows independently. |

## Proposed order and success criteria

1. **Separate lookup from decoding.** Publish validated, renderer-ready images to a bounded UI cache on completion. Make a hit independent of pending work and disk I/O. Preserve file freshness with change events, generation invalidation and revalidation off the UI thread. Coalesce by source revision, display transform, scale and region. Promote a warm request in place. Maintain separate selection, hover and inspector intents. Keep the caption attached to the displayed pixels and indicate pending destinations.
2. **Build the right pixels once.** Fix Fit and zoom together. Remove the tagged JPEG second decode, share tile and viewer work, and measure decoder-native scaled JPEG or suitable embedded previews against the color-managed reference. Do not silently trade away sharpness, orientation, bit depth of the original, or export fidelity. Preserve errors and cancellation.
3. **Prepare the sweep ahead of input.** Prioritize the selected frame and visible rail, then fill a directional window with a short reverse reserve. Keep working while idle through job completions. Reserve capacity for demand so speculative work cannot monopolize it. Bound concurrent decodes by peak scratch memory. Use a byte budget across CPU and GPU, including in-flight work. For 100 fitted landscape frames at 1080p, RGBA alone takes about 667 MiB, rising to 2.61 GiB at 4K. Prepare the whole stack where it fits. For larger stacks benchmark a bounded local preview store and tile pyramid with eviction and invalidation. Report which ranges are ready. Arbitrary cold jumps cannot be guaranteed in one refresh.
4. **Virtualize the filmstrip and move synchronous result work off the UI thread.** Test the same 12 to 4,096 file matrix. Keep keyboard navigation, focus reveal, inclusion, accessible positions, names and actions stable when recycling tiles. Check native and browser accessibility trees.
5. **Gate with visible output.** Record input, target, cache tier, queue wait, decode, resize, transfer, UI publication and first matching paint using event timestamps. Report cold and prepared runs separately. For prepared content propose p95 within one refresh (16.7 ms at 60 Hz, 8.3 ms at 120 Hz), p99 within two and at least 99% of intermediate frames visible at 30 steps/s. Include misses in coverage even when latency cannot be assigned. As first loading goals on this host, target first image under 250 ms and nine tiles under one second for the 12-file JPEG case. Treat these as proposed targets.

Keep the [existing navigation test](../../../pancake/crates/pancake-gui/src/tests/filmstrip.rs#L743) that rejects superseded previews and checks filename consistency. Add deterministic cases for a blocked prefetch followed by a ready reversal, warm-to-visible promotion without a second decode, same-ordinal catalog replacement during delivery and a display-scale change mid-sweep. Use a controllable decoder and events for correctness tests. Reserve wall-clock gates for dedicated hardware.

Next validate cold and warm storage, random jumps, abrupt reversals, resize and DPI changes, 1:1 crops, mixed orientations, RAW and 16-bit camera stacks, remote volumes, simultaneous stacking, corrupt files and catalog replacement. Check physical GPU builds on each desktop platform and actual browser canvas paint. Compare detail against known source crops and verify no wrong-frame publication, stale donor edits or unbounded memory growth.

## Evidence boundaries

34 release desktop launches on Linux, Ryzen 9 7950X3D, Slint winit software renderer in Xvfb, 1170×730 window at 1× or 2340×1460 at 2×. The probes timestamp XTest dispatch to the first matching center pixel observed after an XDamage notification. Notifications can merge paints. They do not measure panel scanout, physical input latency or optical sharpness. The separate raster probes check output dimensions. Synthetic seeded texture, central color markers, JPEG quality 90 and local files favor reproducibility over photographic realism. OS caches were not flushed. Some secondary runs overlapped compilation. The release-only repeat reproduced the principal skip pattern. Chrome 159 ran the packaged source worker in isolation. The timing tables are exploratory baselines with small samples, unsuitable for tail-percentile claims. No production deployment or product change was made.
