# What changes during a Parfait live preview

Investigation on 2026-12-25 at `eba0ff18` · [BUE-321](https://linear.app/missing-tools/issue/BUE-321)

**The reported break in order triggered a real placement failure in
hopper-4.** The live image accurately showed the incomplete blend. Two
bad placements distorted the face until sharper sources arrived. Some
antenna differences persisted after fusion. A separate restoration artifact
appeared on the dark background.

These results use Lightroom JPEG HDR (Social) re-exports. The original
TIFF run had 15 provisional fits. The JPEG replay had 28. The exact TIFF
geometry, input pixels and backend remain unverified.

## Hopper-4 at the jump

The reported order starts with `_B108478`, `_B108479`, `_B108480`, then
`_B108420` through `_B108477`. Auto chose `_B108478` as the anchor.
At the jump the nearby and fixed references disagreed. On both frames 4
and 5, [registration](../../../pancake/src/job/registration.rs) used the
exact same map as frame 3. Frame 6 obtained a new fit. The horizontal
scale term went from 0.997 to 1.087. The head became visibly wavy and
parts of the antenna appeared twice. The ordinary worker also delivered
this distortion during a separate run. All 58 delivered samples matched
the corresponding running blends within one 8-bit value per RGB channel.
The two runs produced identical placements and final display pixels.

Independent feature tracking found no reliable direct matches across
`480 → 420`. The **next** two pairs have usable detail. The median
disagreements with the applied maps were 86.56 px for `420 → 421`
(67 tracks) and 101.23 px for `421 → 422` (69 tracks). With ascending
filenames, Auto chose `_B108450` and the same two errors fell to 9.03
and 3.31 px. The smaller errors elsewhere did not uniformly improve.

### Change only two placements

Replay all 61 frames in the reported order, preserving the original anchor
and the other 59 maps. For each of `420` and `421`, compose the filename-order
map for that file with the inverse filename-order map for `422` and the
reported-order map for `422`, in that matrix order. This transfers the two
relative placements into the original canvas. Verify every replayed map.
These are experimental estimates, not ground truth.

At frame 7 the torn patches on the face largely disappeared. In the
1,280 × 960 samples the two versions were identical through frame 3.
Their mean absolute grayscale difference in the face (x=460, y=355,
w=345, h=275) was 11.08 at frame 7, 5.57 at frame 30 and 0.002 after
restoration. In the antenna region (860, 138, 245, 167) the final mean
difference was 3.27 and the 99th percentile was 48. The early error can
survive locally even when the eye looks sharp.

In the reported run the eye (520, 150, 175, 215) differed from the finished
blend by 11.86 gray levels through frame 35, 3.41 through 40 and 0.65
through 45. Restoration alone changed it by 0.003 on average. Reordering
all inputs while keeping each file's map fixed changed the finished head
(420, 100, 685, 540) by only 0.028 on average using reported maps, or
0.009 using filename-order maps. This isolates placement as the main
ordering effect here. It does not imply general order independence.

### Separate finishing artifact

In the reported run a dark spot appeared above the head between the
last blend and [surface restoration](../../../pancake/src/fusion/focus/parfait/surface.rs).
At (850, 104, 13, 25) the median dropped from 13 to 0. The corresponding
patch in the full-size cropped render also had median 0. This is distinct
from the earlier contour problem. The two-map control changed the location
of dark patches, so it is not a general fix for restoration.

## Five JPEG brackets

Use [the ordered file digests](hopper-preview.json) with `jpeg_files` and
`digest` from [brackets.py](brackets.py). All inputs were 3,072 × 2,304.
Use ascending filenames except for the specified rotation. No capture
timestamp was available in the sampled JPEGs. Hopper-1, 2 and 3 produced
identical frame reports and 8-bit rendered pixels to 4, 5 and 8 respectively
when given the same order, despite different file digests.

| Stack and order | Provisional | Uncertain | Median pair error (px) | Worst pair (px) |
| --- | ---: | ---: | ---: | ---: |
| 4, reported | 28 | 0 | 0.94 | 101.23 |
| 4, ascending | 25 | 0 | 1.18 | 9.03 |
| 4, descending | 32 | 0 | 0.92 | 8.65 |
| 5, ascending | 23 | 0 | 1.67 | 8.80 |
| 6, ascending | 2 | 0 | 0.61 | 5.41 |
| 7, ascending | 1 | 0 | 0.62 | 11.22 |
| 8, ascending | 3 | 11 | 4.18 | 115.84 |

The 30-frame brackets received no artificial rotation. Hopper-5 has
visible outline artifacts. Hopper-6 and 7 have much steadier geometry
overall. On hopper-8 Auto chose `_B107954`, left the first eleven frames
at their original positions and blended visibly displaced wing veins.
The worst pair was `_B107940 → _B107941`. Changing the CLI reference to
`previous` reduced the worst pair error to 8.42 px and left two provisional
fits and zero uncertain frames. The wing remained soft. On hopper-5 the
same change increased the worst error to 9.12 px. A global switch is
unwarranted.

### Reproduction

From `pancake/`, set `photos` to the sample root and `cli` to the native
executable. Keep the explicit order when reproducing a Lightroom handoff.
The table uses the instrumented GPU stack with the GUI's depth and source
inspection options. Separate worker runs repeated both 61-frame counts.
Use the CLI commands below for preflight only. An additional prebuilt CLI
render flagged 24 provisional frames on ascending hopper-4 and two on
hopper-8, versus 25 and three in the instrumented runs. The source of
that variation was not isolated.

```bash
files=("$photos"/hopper-4/_B108{420..480}.jpg)
reported=("${files[@]:58}" "${files[@]:0:58}")
"$cli" --check-frames --gpu --keep-order --alignment-ref auto --input "${reported[@]}"
"$cli" --check-frames --gpu --keep-order --alignment-ref auto --input "${files[@]}"
```

For each run, take the maps from the stack's frame report and match
them back to filenames. Use `observations` and `score` in
[native_butterflies.py](native_butterflies.py) on the same filename-adjacent
pairs regardless of processing order, including the pair split across
the ends of a rotated list. Measure the wrap separately. Each pair error
is the median distance in original pixels between reciprocal feature
tracks and the prediction from the maps. The table summarizes all 60
or 29 pair medians. Moving objects, defocus and
repeated patterns can affect tracks. These values measure disagreement,
not absolute alignment accuracy. The capture and replay method is below.

### Product implications

The [Lightroom plug-in](../../../pancake/lightroom/Pancake.lrplugin/Pancake.lua)
prefixes edited TIFFs with an export sequence number. The
[desktop importer](../../../pancake/crates/pancake-gui/src/sources/mod.rs)
sorts those names naturally. An export starting with the last three
photos can therefore preserve that rotation. The JPEG names alone do
not establish where the original rotation occurred.

For this bracket move the first three photos to the end as a group, then
stack all 61. Prioritize detecting a discontinuity before propagating a
nearby fit, and test recovering placement from a subsequent reliable neighbor.
Treat the eleven missed placements in hopper-8 and the final dark patches
as separate regression cases. Keep the live display honest about unresolved
placement and the included frame count.

## What the viewer shows

With slabs off, [the job](../../../pancake/src/job/stream.rs) registers and
blends each original in order. [Parfait](../../../pancake/src/fusion/focus/parfait.rs)
updates a weighted RGB mean. A softer input can still contribute at an edge.
The strongest source recorded for inspection is only one contributor.

The worker samples the current full-canvas blend at most once per 250 ms,
skipping the completed count. The [live raster](../../../pancake/src/fusion/preview.rs)
has at most 1,280 pixels on its long edge. The viewer replaces the displayed
image with each new sample. “Fit only” limits inspection of reduced images.
The last displayed sample can be several sources behind the completed stack.

[Finishing](../../../pancake/src/fusion/focus.rs) restores broad contrast
using evidence from adjacent frames. The job then applies the shared crop.
Neither step revisits the placement of an already blended source. A
[provisional fit](../../../pancake/src/job/registration.rs) means Auto used
a fallback placement, such as a recent verified map or a bounded motion
estimate. The original still participates in fusion where it has coverage.
Cropping removes margins and cannot repair an interior double edge.

## Earlier ant control and matched-scale method

Use `jpeg_files(directory)[25:86]` from [brackets.py](brackets.py) after
verifying the full `ant-2` digest in [field.json](field.json). Number the
selected frames 1–61. Run native GPU Parfait with Auto alignment and
reference, cubic sampling, auto crop, default focus settings, no slabs,
depth preview and source inspection. The test used a GeForce RTX 3090.

In a disposable build, capture `ParfaitAccumulator::preview` after each
successful addition and run the same sampler immediately after
`surface::restore`, before cropping. Quantize with `result_view::byte`.
Compare against a separate run taking `StackWorker` updates on each wake.
The two runs had identical registration reports for all sources. All 60
live deliveries agreed with the corresponding instrumented samples to
within one 8-bit value per RGB channel including display conversion.

The original canvas was 3,072 × 2,304 and the final crop was 2,841 × 2,132.
Measure on the same 1,280 × 960 canvas throughout. The table gives mean
absolute differences from the restored blend in 8-bit OpenCV grayscale.
Rectangles use zero-based x, y, width and height.

| Region | Through 30 | Through 40 | Through 50 | All 61 before restoration |
| --- | ---: | ---: | ---: | ---: |
| Eye (675, 270, 185, 240) | 12.007 | 2.301 | 0.056 | 0.001 |
| Face (505, 375, 135, 270) | 8.638 | 4.549 | 0.455 | 0.008 |
| Head (456, 238, 448, 364) | 11.238 | 5.738 | 1.914 | 0.041 |

Most of the change around the eye came from later inputs. Restoration had
a larger effect elsewhere. Across the interior (57, 46, 1160, 858) the
mean change from restoration was 1.221. These differences measure change,
not sharpness or accuracy.

### Separating placement from order in the ant control

For fixed placements, use `JobConfig::with_applied_registration` with the
baseline review entries matched to each retained original. Remap reference
indices with the permutation, clearing missing references. Verify the
returned transforms against the requested ones. For fresh fits, submit
the same ordered files without a replay. All runs kept the same anchor.

| Change from filename order | Provisional fits | Mean absolute head difference from baseline | Maximum |
| --- | ---: | ---: | ---: |
| Swap frames 30 and 31, refit | 4 | 0.0001 | 1 |
| Exchange frames 11–20 and 41–50, hold placements fixed | 4 | 0.0005 | 1 |
| Same block exchange, refit | 14 | 9.562 | 147 |
| Omit provisional frames 24, 46, 47 and 55, hold other placements fixed | 0 | 0.477 | 69 |

With the block exchange and fresh fits, 45 of 61 maps changed by over one
source pixel at canvas point (1800, 900) near the eye. Median displacement
was 6.85 pixels. This measures sensitivity to order, not registration error.
The block exchange also disrupts camera motion continuity. It cannot isolate
focus direction. The single adjacent exchange left the placements unchanged.

In a separate static control with alignment off, a monotonically defocusing
slanted edge softened slightly as later frames arrived. At one edge crossing
the adjacent grayscale difference fell from 101 to 95. Moving the edge nine
pixels in frames 2–16 created a second transition that survived finishing.
This deliberately imposed displacement illustrates a risk, not a measured
offset in the reported stack.

## Recovery and finishing checks

[BUE-327](https://linear.app/missing-tools/issue/BUE-327) uses the same JPEGs
and settings as the investigation above. The regression check measures
the worst filename-adjacent median track error at native resolution. It
requires support for every pair and displacement below 1% of the shorter
side. The shadow patch uses coordinates in the first reported source.
Its median must stay above two thirds of the running blend's 13 gray levels.

| Bracket | Worst before → after (px) | Unverified before → after | Crop before → after |
| --- | ---: | ---: | --- |
| Hopper-4, reported | 101.23 → 11.17 | 28 → 28 | 2808 × 2065 → 2753 × 2005 |
| Hopper-8 | 115.84 → 8.42 | 14 → 2 | 2870 × 2176 → 3014 × 2018 |

Only frames 4 and 5 changed placement in the rotated bracket. Both keep
their provisional status. The shadow patch rose from 0 to 13. A new
anchor on hopper-8 removes eleven original-position fallbacks. The new
common crop covers a different field of view in both cases.

The first candidate also moved the end of a long unmeasured run on
beetle-5 and changed faint midtone texture on butterfly stacks. The
revised check requires nearby evidence on both sides of the held frame
and reserves reverse fitting for large discontinuities. The shadow floor
relaxes above the maximum negative correction of 24 display codes.
Compare the same donor tiles in [soft surfaces](soft_surfaces.md) and
the transforms and crops of all other field brackets when changing these
rules. Hopper-1, 2 and 3 repeat other scenes and are consistency checks.

Run from the repository root with the alignment experiment dependencies
and a fresh output directory. The CLI run below is a standalone regression
check. The table used the desktop options and the instrumentation above.

```bash
python3 research/experiments/alignment/hopper_recovery.py "$photos" \
    artifacts/hopper-recovery --cli "$cli"
```

Omit `--cli` to score existing `jump` and `hopper-8` folders. Each must
contain the bare registration object in `report.json` and a cropped
8-bit `final.png` from the same job.
