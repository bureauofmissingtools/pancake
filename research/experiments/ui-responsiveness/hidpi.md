# Default desktop previews at 60 Hz and 2×

25 December 2026 · [BUE-312](https://linear.app/missing-tools/issue/BUE-312) · [Reproduction](README.md#default-desktop-presentation-at-60-hz) · [Earlier cold runs](cold.md)

## What the viewer does

Previously a ready source still needed an upload on the draw path. Selection feedback could also take the next redraw before the prepared photo reached the event loop. The source workers now queue texture copies on Slint's device and cache that texture in place of a CPU bitmap. File stamps, catalog identity, orientation, color conversion, physical coverage and the 32-megapixel cache budget still apply. A redraw can consume the completed preview before rendering. The corresponding UI event picks up any work that missed that draw and asks Winit for a redraw. Each completion is consumed once.

The desktop still selects the shared GPU renderer on direct displays. Linux X servers advertising MIT-SHM without DRI2, DRI3 or NV-GLX now use software presentation. A compute-capable GPU can be very slow to present through such a server. This choice leaves stacking device selection to the job engine. Explicit Slint backend overrides are respected.

On the software path, launch readers can start up to two more decodes using the unused part of the first batch's pixel allowance. Each extra read must fit the remaining allowance. No extra threads are started. A viewer request can take a queued file immediately. Shared GPU startup already overlaps enough decoding, so reserving that extra memory there proved unnecessary.

## Fresh stack

Release binaries, [baseline 8fa1c34c](https://github.com/bureauofmissingtools/pancake/commit/8fa1c34c20a0fa4f58a954ec3f5c694c206f2979), 12 synthetic 6000 × 4000 JPEGs on memory-backed storage. Each launch used a fresh profile. As soon as the first photograph appeared, the probe requested eight subsequent photos at 60 Hz. Ten launches per input method and display per revision. Both builds ran with the application's default backend.

| Measure | Direct GPU before | Direct GPU after | Shared-memory X server before | Shared-memory X server after |
| --- | ---: | ---: | ---: | ---: |
| Photos shown | 159/160 | 160/160 | 60/160 | 156/160 |
| Complete sweeps in order | 19/20 | 20/20 | 0/20 | 18/20 |
| Keyboard within one refresh | 47/80 | 71/80 | 0/80 | 73/80 |
| Hover within one refresh | 57/80 | 61/80 | 0/80 | 78/80 |
| Both within one refresh | 104/160 | 132/160 | 0/160 | 151/160 |
| Before next input | 95/140 | 117/140 | 0/140 | 131/140 |
| Median input to visible photo | 16.34 ms | 15.97 ms | 56.70 ms | 6.08 ms |
| p95 input to visible photo | 32.82 ms | 17.06 ms | 98.92 ms | 13.99 ms |
| Median final wait | 16.48 ms | 15.87 ms | 93.72 ms | 5.71 ms |
| Median launch to first photo | 920 ms | 934 ms | 1,035 ms | 223 ms |
| Median peak process memory | 1,035 MiB | 1,038 MiB | 1,064 MiB | 793 MiB |

On the direct GPU path, 82.5% of requests met the one-refresh target, up from 65%. The remaining 28 photos appeared late. The first photograph still took nearly a second on a fresh profile. On the shared-memory display, four requests were skipped and five arrived late.

The 2340 × 1460 window displayed a 1440 × 960 photo inside the viewer. A separate pixel comparison after moving from photo 0 to 1 found identical RGB values across the photo on both updated paths and the software reference. Timed runs read only marker pixels. The shared workspace requires a fitted raster before displaying it.

## Interpreting the numbers

- The GPU display used Xwayland with DRI3 under a private Sway headless output configured for 2560 × 1600 at 60 Hz. The other display used Xvfb at the same size with no direct rendering. Hardware was a Ryzen 9 7950X3D and GeForce RTX 3090 with driver 580.196.07. The Xvfb result includes the change in automatic renderer selection.
- The deadline is 1000/60 ms. Timing starts immediately before sending XTest input and ends when the X window read returns the matching marker. The last step has no following input. Percentiles use nearest rank among matching changes, so skipped photos must be read alongside these times.
- Synchronized presentation can put nearly an entire refresh between the input and the observed frame. Display reads near the boundary can land on either side of 16.67 ms. These measurements exclude physical scanout and do not predict every monitor, platform, storage device or camera format.
- Peak memory is process RSS, including renderer and decoder allocations. It does not measure dedicated GPU memory. The first-photo time includes driver and application initialization.
