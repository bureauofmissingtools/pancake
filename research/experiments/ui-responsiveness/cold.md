# Scrubbing immediately after opening a stack

24 December 2026 · [BUE-310](https://linear.app/missing-tools/issue/BUE-310) · [Reproduction steps](README.md#freshly-opened-stacks) · [Earlier warm-cache measurements](results.md)

## What changed

The earlier test waited for nine thumbnails and paused before each sweep. That let the nearby cache fill. In a fresh launch of [the previous build](https://github.com/bureauofmissingtools/pancake/commit/aa87015d968e5faa1fba8529e717a7a38f84ba19), only photos 1 and 8 appeared during every 33 ms sweep of a 24 MP JPEG stack. The two general readers could not finish a new full decode every 33 ms.

The native viewer now uses up to five additional readers for nearby eight-bit JPEG and RGB TIFF photos. They take different files, promote an in-flight decode to a selection or hover, and leave unsupported or expensive originals available to the ordinary readers. Each extra reader checks a 96 MiB file limit and a 32 million pixel limit. The fitted preview and filmstrip tile share an oriented, color-managed decode. The full-precision stacking and export path is unchanged.

When the application launches with file arguments, it can begin decoding during window creation. The first file's size and available CPU threads determine the initial batch, with at most seven photos. Stacks whose first file is below 1 MiB or above 96 MiB skip this head start. The first layout may report the minimum window size at 1×. Waiting for the native window before sampling avoids a second decode when the actual size and scale arrive. Only a background reader can wait on a file. Each reuse checks the catalog, path, modification time, length and required coverage.

## Desktop measurements with software rendering

At **33 ms per step** on 12 landscape 6000×4000 JPEGs, 18 of 20 sweeps showed every requested photo in sequence. Each input method had ten fresh launches. Times are medians. Counts combine all qualifying requests.

| Measure | Previous | Updated |
| --- | ---: | ---: |
| Keyboard before next input | 10/70 | 69/70 |
| Hover before next input | 10/70 | 69/70 |
| Within 16.67 ms and before next input | 20/140 | 137/140 |
| First photograph from launch | 228.68 ms | 199.46 ms |
| Nine tiles from launch | 811.11 ms | 337.32 ms |
| Largest visible gap per sweep | 343.37 ms | 32.98 ms |
| Last key to final photo | 126.83 ms | 8.57 ms |
| Last hover to final photo | 128.93 ms | 8.16 ms |
| Last input to final photo, combined | 127.75 ms | 8.44 ms |

Of 160 requests including the final steps, 158 produced a matching visible change and 157 appeared within 16.67 ms. Among those visible changes the median was 12.05 ms and nearest-rank p95 was 15.82 ms. The previous build skipped 120 requests, so its visible-only percentile would be misleading. The updated warm-cache control showed 64/64 forward steps with a median of 3.02 ms.

The main cost is memory. Across eight additional launches per build using the same inputs, median peak resident memory rose from 312 to 689 MiB. These peaks include the window, runtime, decoders and display cache.

### Other cold sweeps

Each row combines three keyboard and three hover launches. The interval is 33 ms except where specified.

| Inputs | Previous on time | Updated on time | Previous final wait | Updated final wait |
| --- | ---: | ---: | ---: | ---: |
| 24 MP JPEG, 17 ms | 6/42 | 40/42 | 123.41 ms | 24.70 ms |
| 24 MP JPEG, 100 ms | 42/42 | 42/42 | 3.10 ms | 3.04 ms |
| 24 MP JPEG, 2× | 6/42 | 42/42 | 150.19 ms | 7.67 ms |
| Portrait 24 MP JPEG | 6/42 | 42/42 | 124.11 ms | 8.28 ms |
| sRGB-tagged 24 MP JPEG | 6/42 | 42/42 | 150.56 ms | 8.30 ms |
| 24 MP RGB8 TIFF | 14/42 | 42/42 | 106.46 ms | 7.75 ms |
| 12 small JPEGs | 42/42 | 42/42 | 2.63 ms | 8.71 ms |
| 4,096 small JPEGs | 42/42 | 42/42 | 6.22 ms | 8.62 ms |

Across the 33 ms cases, **390 of 392** intermediate deadlines were met, up from **136 of 392**. At 17 ms one of six launches still skipped an image. At 33 ms the small JPEG stacks had already met every deadline, and their final waits increased by several milliseconds. Median first paint for TIFF increased from 199 to 212 ms.

## Default desktop renderer

A separate experiment left the backend selection to the desktop app on the same Xvfb display with a GeForce RTX 3090 and driver 580.196.07. The viewer releases the initial batch as soon as a native window supplies physical dimensions, allowing sampling to overlap GPU setup.

| Step interval and scale | Photos shown, previous → updated | Before next input, previous → updated | Median final wait, previous → updated |
| --- | ---: | ---: | ---: |
| 33 ms, 1× | 64 → 64 of 64 | 47 → 56 of 56 | 22.02 → 19.44 ms |
| 17 ms, 1× | 36 → 48 of 48 | 0 → 0 of 42 | 69.60 → 34.75 ms |
| 33 ms, 2× | 24 → 25 of 48 | 0 → 0 of 42 | 108.59 → 50.03 ms |

At 33 ms and 1× the first photograph took 904 ms before and 910 ms after. Nine thumbnails took 1,064 ms before and 910 ms after. All intermediate frames made the deadline on the updated build but none appeared within 16.67 ms. At 17 ms, the viewer showed every photo in order with a delay of at least one step. At 2× the display still skipped photos. These measurements include presentation through a virtual X server. A physical monitor and compositor may behave differently.

## Browser measurements

The browser now assigns one fitted neighbor to the existing thumbnail worker and keeps the nearest queued neighbor on the direct path. When a matching thumbnail is pending, one Wasm decode supplies both images. If a preview is dropped or fails, unpaired tiles return to the ordinary queue. A blocked nested worker falls back to local decoding.

In headless Chrome the nine fitted images and nine tiles finished in **2.30 s**, down from **3.31 s**. The first two replies were slower. The first arrived at 538 ms versus 505 ms and the second at 892 ms versus 856 ms. These are medians of five launches with a fresh worker, starting when the primary engine reported its version. The probe checks for 720×480 fitted RGBA and 158×106 thumbnail RGBA. These timings exclude display and show that the browser still cannot keep up with immediate scrubbing through unprepared 24 MP files.

## Scope

The Linux tests used an AMD Ryzen 9 7950X3D, the release GUI, Xvfb, XTest and XDamage. The main matrix used Slint’s software renderer for comparison with the earlier audit. A fresh process and temporary profile opened the same deterministic, memory-backed photos each time. This measures a cold application cache on fast storage. Disk seeks, network mounts, physical display scan-out and other window systems can change the result. In-app imports use the same nearby readers once the catalog is installed. The launch overlap is specific to opening files with the application.

Every sweep starts at the first visible photograph, with no wait for thumbnails. The harness injects eight steps at fixed intervals and records a fresh center-marker change for each photo. Seven steps have a next-input deadline. The last step has a separate settle time. A marker identifies the photo. The viewer's coverage checks and raster tests verify sample dimensions. For the landscape JPEG the 913×480 pane requires 720×480 pixels at 1× and 1440×960 at 2×. A 4,096-file catalog tests the first nine positions. A jump beyond prepared photos still incurs decoding.
