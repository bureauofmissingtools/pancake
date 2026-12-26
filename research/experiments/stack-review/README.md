# From stack warnings to a decision

[Investigation BUE-325](https://linear.app/missing-tools/issue/BUE-325) · 25 December 2026 · [engine revision](https://github.com/bureauofmissingtools/pancake/tree/eba0ff18caad6566afba031b9897452851bb18e9/pancake)

**Make the result warning open Quality with the affected originals selected for review.**
Keep three questions distinct. Where was placement uncertain? Where did those
frames influence the picture? Can the photographer see a defect in important
detail? The first two have measurable answers. The third depends on the photograph
and the intended output.

This read-only experiment informed [BUE-329](https://linear.app/missing-tools/issue/BUE-329). The
[desktop guide](../../../pancake/docs/desktop.md#review-bracket-and-stack-quality)
and [CLI example](../../../pancake/docs/cli.md#review-source-quality) cover the
implemented review. The product uses the retained sample grid for local
leaders. This experiment also counts all covered pixels for comparison.

## Evidence from the four sweeps

I used all 151 JPEGs at 3072 × 2304 in ascending filename order. The runs used
Parfait, GPU, Auto alignment and reference, default crop and no slabs.
I inspected the rendered PNGs and checked the reported per-frame shares
against the RGB16 source maps. The frame numbers below start at 1.
**Share** counts covered sample points in the delivered crop where a frame
had the largest underlying blend weight. The column sums that value over the
listed frames. It cannot tell us what fraction is defective.

| Sequence and first file | Reported TIFF observation | JPEG placements to check | Share | Spatial findings |
| --- | --- | --- | ---: | --- |
| hopper-4 · _B108420 | 15 provisional | 25 provisional, frames 2–6, 13–26, 29, 34–35, 37, 42, 59 | 19.30% | 1 local brightness change |
| hopper-5 · _B107680 | 23 provisional | 23 provisional, frames 2–21, 24–25, 28 | 58.59% | None |
| hopper-6 · _B107813 | Weak focus above insect | 2 provisional, frames 12–13 | 7.19% | 2 weak-focus cells |
| hopper-8 · _B107933 | 27 alignment warnings | 11 at original positions, frames 1–11, plus 3 provisional, frames 15, 26–27 | 77.19% | None |

The TIFFs and their exact reports were unavailable. Even matching totals
cannot establish matching frame identities. Compression, resolution, processing
settings and input differences were not isolated. These examples support a
review workflow. They cannot calibrate a defect detector.

### Where I would look

- **hopper-8 first.** The pale network across the wing breaks into overlapping
  patches with Auto. Frames 1–11 (_B107933–943) had weak matches against
  frame 22 and remained in place. They alone led at 69.96% of samples.
  I changed only the reference policy to `--alignment-ref previous`. The
  network looks more continuous, with repeated contours still visible along
  the lower edge. The crop changed from 2870 × 2176 to 3014 × 2018. Two
  placements remained provisional (8 and 23, 6.15% combined) and eight areas
  appeared (four possible motion, two brightness, two weak focus). Compare
  both results and the lower margin before export. Neither count picks a winner.
- **hopper-5.** Check the antennae crossing the face and the leg outlines.
  Twenty-one placements had conflicting references. Frame 24 had a weak
  match and 25 had multiple plausible matches. Frame 12 (_B107691) led at
  19.37% of samples, largely in the background. In a hand-chosen face
  rectangle at (1300, 650), 480 × 640 px, it led at just 0.70% of pixels.
  Frame 21 (_B107700) led at 34.18% there and 2.27% of samples overall.
  Ranking by whole-frame share would put the wrong original first for this detail.
- **hopper-4.** All 25 fallbacks followed conflicting references. Start with
  frame 42 (_B108461, 5.90%) and the upper yellow outline. The brightness
  finding there compares **10 and 11**, while the suggested detail source
  is **58**. These are three different roles. Thirty of 61 frames had
  nonzero shares below 0.5%, displayed as 0% in the baseline.
- **hopper-6.** The JPEG box at (1536, 20), 256 × 172 px corresponds to
  the reported TIFF box (2592, 34), 432 × 290 px under a 432/256 scale,
  within rounding. The upper box is mostly black above the yellow ridge.
  **99.84%** of its pixels were at or below 20/255 grayscale. Frame 3
  (_B107815) had the strongest sampled fine contrast but led at **zero**
  covered pixels in the box. Frame 16 led at 47.36%. The two provisional
  frames together led at 7.92%. Check the hairs along the lower edge of
  that box. Leave intentional blur alone. The second box at (1280, 2112)
  crosses a soft foreground limb. Check whether that detail matters and
  whether any source actually resolves it.

Box statistics use every covered pixel in the rectangle. Darkness uses the
8-bit rendered PNG decoded as grayscale by OpenCV, including every pixel
in the box. The cutoff illustrates this example only. Dark subjects, thin
hairs and highlights crossing a cell make brightness a poor exclusion rule.

## Why the baseline loses the connection

1. [Registration](../../../pancake/src/job/registration.rs) keeps a bounded
   unverified estimate or a recent placement as provisional. When no usable
   placement is available it can leave the original in place (uncertain).
   Either can be blended. The [report](../../../pancake/src/job/review.rs)
   retains the status, reason and reference. A fallback confidence of zero
   does not estimate the probability of damage.
2. [Presentation](../../../pancake/crates/pancake-workspace/src/presentation.rs)
   collapses mixed placements to an aggregate. The separate
   [Quality publisher](../../../pancake/crates/pancake-workspace/src/quality_review.rs)
   reads only optional measurements and counts isolated exposure changes
   plus regions. Without matching measurements there are no rows. In the
   [shared viewer](../../../pancake/crates/pancake-workspace/src/workspace.slint)
   the warning is static text. Quality opens on areas when any exist.
   Show source opens the original and clears the area highlight.
3. [Quality](../../../pancake/src/job/quality.rs) averages peak one-pixel
   luminance differences across sampled cells. The UI multiplies by 100
   and rounds. Cells use 4 × 4 probe sites on a grid of up to 12 × 12 cells.
   Weak focus requires a broad change with weak fine peaks across the sweep.
   One strong broad transition can matter even if almost all of a cell is dark.
   Maxima may come from different probes or frames. The test has no subject
   mask. It measures before clipping the box to the crop. Local motion and
   brightness comparisons require two comparable placements, so they can
   skip the very pairs that have alignment warnings. Zero areas is inconclusive.

## Design from the investigation

**First release.** Replace the static warning and separate unexplained count
with one keyboard-accessible review action on the selected result. For
hopper-8 it could say **Review 14 placements**. Open directly on
**11 kept in place · 3 provisional**. Keep Areas and All frames available.
Keep crop and coverage notices distinct from failed fits. Group consecutive
frames with the same outcome and reason, with expandable filenames and
one-based ordinals. Count each affected frame once. Show placement and
reason before metrics, for example

> **1–11 · _B107933.jpg to _B107943.jpg**
>
> Kept at their original positions. Too little matched frame 22.
> Compare the wing veins for repeated edges.
>
> **Compare with stack** · **Show reference**

Use the selected result's ordered sources, registration and crop, independent
of later filmstrip edits. Reuse the existing reason descriptions and advice.
For older results missing reason codes say the reason was not recorded.
Keep placements reviewable when quality or attribution is absent. Show
unavailable values explicitly, small nonzero shares as <0.1% when necessary,
and explain **Sampled detail** and **Highest weight here** in context. Keep
brightness deviations on the affected frame. Offer the same breakdown in
CLI output from a shared Rust model and retain the current structured fields.

**Compare at the point of interest.** Keep the result visible while stepping
through a flagged original, its reference and neighbors. Preserve position
and zoom. Map via the stored transform, handle crop offsets once and label
when an original is unavailable. Distinguish a pinned comparison from
Inspect source, which follows the highest weight at a pixel. With attribution,
offer a toggle showing where the selected frame led and allow selection of
a detail to restrict the comparison. Compute local evidence only on request
from retained data. Avoid a second registration or a full-image mask per frame.
A leading source can still have a small absolute weight. Multiple sources
contribute and final soft-detail and grain processing are separate.

**Areas.** Describe the observation first, e.g. **Little fine detail across
the sweep**. Show the rectangle in context and allow the photographer to
prioritize a subject area. Keep other findings accessible. Distinguish
the triggering pair, strongest sampled detail and local blend leader.
Suggest Retouch only after comparing a visible defect with a usable donor.
Offer another stack for widespread displacement, preserving the current
result. Keep export available. Avoid automatic exclusions, compulsory
repairs, a combined score or suppressing all dark cells.

**Validation before shipping.** Exercise mixed placements, missing quality,
absent attribution, old workfiles, excluded and reordered frames, switched
results, unavailable originals, crop edges and projective transforms. Check
keyboard navigation, focus return, spoken frame names and statuses on native
and browser builds, plus matching CLI records. Verify unchanged stack bytes,
export behavior, memory and review latency. In a photographer trial, ask
users to identify the affected frames, compare one subject feature and
justify a decision. Include dark insects, fine hairs against blank space,
intentional blur and known missed focus. Measure correct frame identification,
time to first relevant comparison, missed defects and unnecessary repairs
against the current UI before introducing a ranking or suppression rule.

## Reproduce locally

Use the pinned Rust toolchain, an available GPU and the four named local
folders. From the repository root, choose a fresh output directory.

```sh
(cd pancake && cargo build --locked --release -p pancake-cli)
cd research/experiments/stack-review
uv run --no-project --python 3.12 --with numpy==2.5.4 --with opencv-python-headless==4.14.0.94 \
  review.py ../../../artifacts/hopper-review/gpu \
  --cli ../../../pancake/target/release/pancake-cli \
  --samples "$HOME/Documents/pancake/pancake-sample-images" --previous
```

Open `index.html` from the output directory in a local browser. The prototype
reads the PNGs beside it and links the original JPEGs by local path. Keep the
directory private. The patches match center points and preserve each source's
own angle and scale. The nearest sample button uses the displayed grid,
so it can differ from the exact pixel. The face box is a manual comparison.

To rebuild just the report, repeat without `--cli` or `--samples`. Run
`python -m unittest` in the same Python environment. The generator checks
the ordered filenames, report lengths, bounds, map format and sampled
shares. The tool targets these four complete reports with attribution.
It makes no changes to originals, Pancake projects or product code.
