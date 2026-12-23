# Aligning a frame after conflicting camera estimates

Baseline `7cfd1468` used the last verified placement for up to eight frames
and then reverted to original coordinates. Either fallback can leave a
large error even when the current frame contains evidence of camera motion.
The problem is particularly visible in handheld stacks with a distant Auto
anchor.

## Selection record

- [The benchmark](regression.md) and the first two public splits were
  frozen in `a526ff5` before the Rust changes. The [experimental comparison](challengers.md)
  explains why neither a universal similarity model nor a pose graph replaced
  the existing verified path.
- Keeping the eight-frame limit on all new estimates reduced the butterfly
  count above 5 px from 210 to 102 adjacent pairs and from 256 to 158 at lag
  five. Checking freshly measured motion against the actual fallback after
  longer gaps reduced these counts to 83 and 114. Neither experiment allowed
  an uncertain frame to become a trusted reference.
- The selected version `09f0b68` failed the original holdout. Synthetic
  failures fell from 67 to 55, but median retained area on the six InFlux
  clips fell from 61.15% to 57.70%. In one tower capture the worst lag-five
  error increased 27.37 px. This exceeds the framing loss budget even
  though some pairwise measurements improved.
- The first holdout therefore became a known regression set. Before the
  revision, we reserved another 90 synthetic seeds, 12 new Infinigen seeds
  and four new InFlux capture families (lake, skyway, street and suburbs).
  We kept the original gates. The confirmation split is the independent
  test of the revised approach.

## Guarded candidate

Version `5f8447c` leaves verified solutions unchanged. After a conflict,
it compares a measured link from the last verified frame with the placement
Pancake would otherwise use. It requires the same winner in both image
directions on distributed patches reserved from the geometric fit. If the
9 × 9 pixel footprint is inconclusive it tries 33 × 33 on the same proxy.
Sampling stays at 25 points per patch. Displacement of the proposed map
must remain within one eighth of the canvas long edge at every corner and
the center. The original eight-frame limit still applies to carrying a
previous placement without fresh evidence.

Only matching aspect ratios with cubic sampling and no custom region use
this check. It adds no extra decode, full-frame buffer or future frame.
The frame keeps the conflict reason, zero confidence and a provisional
warning. It cannot become a reference. An improvement in geometric error
therefore cannot come from suppressing a warning.

## What changed in the images

All counts below compare the same ordered frames using release builds on CPU.
The public test data and the private insect supplement use separate cohorts.
For the field and InFlux comparisons a pair fails when the median residual
of its tracked features exceeds 5 px. Unsupported pairs stay outside that
denominator. These are tracking measurements, not claims about sharpness
or absolute camera pose.

| Cohort | Adjacent >5 px, baseline → guarded | Lag five >5 px, baseline → guarded |
| --- | ---: | ---: |
| InFlux development | 59 → 51 / 201 | 44 → 34 / 127 |
| InFlux original holdout | 14 → 14 / 77 | 4 → 4 / 50 |
| InFlux confirmation | 18 → 16 / 68 | 0 → 0 / 26 |
| Hopper | 0 → 0 / 29 | 0 → 0 / 25 |
| Butterflies at 960 px | 210 → 97 / 641 | 256 → 128 / 558 |
| Other insects at 960 px | 3 → 3 / 890 | 14 → 14 / 854 |

The original holdout's InFlux median retained area stayed at 61.15%.
On development InFlux it fell from 74.95% to 73.49%. On butterflies it
fell from 87.78% to 86.94%. Butterfly median adjacent error dropped from
1.074 to 0.489 px. The worst adjacent pair per bracket improved by more
than 0.25 px in 14 brackets and worsened in two. Stack-06's worst pair
increased by 18.41 px. At lag five, 12 brackets improved and one worsened
by this criterion. Long gaps and large movement still deserve review.

| Generated geometry | Frames >2 px, baseline → guarded | Frame P95, px | Last-frame P95, px | Silent >2 px |
| --- | ---: | ---: | ---: | ---: |
| Development | 122 → 99 / 1,400 | 4.510 → 2.721 | 10.492 → 3.816 | 70 → 70 |
| Legacy | 0 → 0 / 45 | 0.322 → 0.322 | 0.322 → 0.322 | 0 → 0 |
| Original holdout | 67 → 55 / 832 | 4.909 → 4.106 | 9.242 → 6.269 | 29 → 29 |
| Confirmation | 52 → 21 / 832 | 3.269 → 1.276 | 8.986 → 2.624 | 15 → 15 |

These use frame zero as in the initial benchmark. Every deliberate blank
was flagged. The guarded version improves how Pancake places frames that
it already warns about. It does not detect the silent failures. Moving-part
P95 stayed above 67 px in all three generated sets. Global motion correction
cannot put independently bending pieces into one pose.

## A failed comparison and a second coordinate check

The original comparison passed on development, the original holdout and
the private supplement. **It failed on the confirmation renders.** Two
frames of `d29-08` went from under 2 px to over 5 px relative to frame zero.
The change in that cohort was 94 → 96 over 2 px out of 96. The original
command retains the failure and its nonzero exit status.

In that stack the first frame failed registration and stayed at identity.
Using it as the origin shifts the predicted landmarks in every other frame.
The applied placement of frame zero did not change. A measurement relative
to that frame asks how well the rest of the stack follows an already
displaced source. To check what happened in the rendered coordinate system,
[anchored.py](anchored.py) uses the same verified Auto anchor for both runs.
Given imposed maps H and measured maps M, it compares Mᵢ Mₐ⁻¹ Hₐ with Hᵢ
at the same physical landmarks. Frame zero now contributes its own error.
This diagnostic postdates the failed comparison. The original metric and
its thresholds remain available unchanged.

The Rust algorithm stayed frozen for the remaining 65 D29 seeds. Both
coordinate checks and the same fixed-grid fusion metrics apply to those
585 input frames.

| D29 split | Frame zero >2 px | Verified anchor >2 px | All pairs >5 px | Linear RGB MAE | Gradient MAE |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development | 92 → 92 | 42 → 40 | 143 → 127 | .019646 → .019347 | .008754 → .008701 |
| Original holdout | 92 → 92 | 53 → 49 | 163 → 120 | .020460 → .020147 | .008131 → .008102 |
| Confirmation | 94 → 96 | 52 → 46 | 139 → 110 | .020774 → .019873 | .008654 → .008548 |
| Remaining 65 seeds | 504 → 510 | 275 → 255 | 842 → 644 | .017837 → .017775 | .008165 → .008188 |

The other 65 seeds **also failed the first-frame count**. Seven frames
crossed 2 px in the wrong direction and one recovered. All seven new
failures compared a provisional placement to an uncertain first frame.
The small mean gradient error increase was within the preset tolerance.
Five individual stacks had an increase greater than 0.0001.

For an additional check independent of either origin, we evaluated all 36
unordered pairs of each nine-frame sweep. Transfer the physical landmarks
in both directions and take the larger directional P95 per pair. This
post-hoc check includes every warned source. Across all 101 scenes, 1,287
of 3,636 pairs exceeded 5 px before and 1,001 after. On the 65 remaining
scenes the median dropped from 3.52 to 2.74 px and P95 from 14.48 to 12.13 px.

We retained the guarded change despite the two failed first-frame counts.
The verified anchor measures the actual rendered coordinates. It and the
all-pair check both improved in every render cohort, as did mean RGB error.
Following a misregistered frame zero more closely would reward a shared
displacement. Keep the first-frame failures visible when evaluating future
changes. These diagnostics do not establish a universal improvement.

## Original JPEGs and resource check

On a GeForce RTX 3090 both CLIs processed the original 661 butterfly JPEGs.
All 641 adjacent pairs were measurable with 314,788 reciprocal tracks.
The median fell from 11.53 to 1.93 native pixels and P95 from 91.84 to
84.56. Pairs above 5 px fell from 383 to 212. The per-bracket median improved
in 17, tied in one and worsened in two. Stack-06 rose from 67.70 to 68.89 px
and Stack-16 from 16.26 to 16.27 px. Neither global alignment nor tracking
residuals establish that a moving antenna was reconstructed correctly.

For a small CPU resource check we ran baseline, guarded, guarded, baseline
in that order on each of `legacy-601`, `wing-11113`, `parallax-10609`,
`Stack-03` and `Stack-19` at benchmark resolution. With the same two logical
CPUs, GNU time reported a total of 38.88 versus 39.21 CPU seconds across
ten runs per version. Maximum RSS was 138.0 versus 139.4 MiB. The host was
shared. The parallel corpus runs had different scheduling and are unsuitable
for estimating speedup.

## Consecutive measurements through a conflict

The next comparison starts from `5f8447c`, the guarded version above.
On the original Stack-06, Auto picked frame 40 as the anchor. Frame 1 had
a usable fit, but the sharp plane moved on. Comparing later images to
frame 1 left long runs of held or original positions. Parfait then fused
several copies of the head, legs and antennae.

In a sweep longer than one reference can cover with its eight neighbors
on either side, a conflict can now start a sequence of provisional
measurements. A fresh direct measurement takes precedence when the two
verified references have overlapping neighborhoods. Otherwise, the new
path estimates translation, rotation, uniform scale and a brightness
offset between consecutive luminance proxies. The brightness offset is
used only for matching. The two directions must agree geometrically and
match textured patches in at least three quadrants. A missing or rejected
step ends the sequence. Only the immediately preceding proxy is retained.
Each frame is warped once from its original pixels.

The first version allowed steps of one eighth of the long edge. It worsened
the InFlux development lag-five P95 on a handheld pan. Restricting each
step to one sixteenth protected that case. Preserving direct measurements
where reference neighborhoods overlap also prevented a regression on
Stack-20. The reference search, warning rules and Parfait fusion are
unchanged. This corrects a camera placement failure and cannot recover
every independent change in subject pose.

All five existing splits passed the paired checks against `5f8447c` across
506 brackets and 6,427 frames. These splits are known regression cases.
The original synthetic, legacy and Infinigen geometry scores were unchanged.

| Measurement | Guarded | Consecutive recovery |
| --- | ---: | ---: |
| InFlux development adjacent pairs above 5 px | 51 / 201 | 44 / 201 |
| InFlux development lag-five pairs above 5 px | 34 / 127 | 33 / 127 |
| Butterflies at 960 px, adjacent pairs above 5 px | 97 / 641 | 6 / 641 |
| Butterflies at 960 px, lag-five pairs above 5 px | 128 / 558 | 14 / 558 |
| Butterflies at native size, adjacent pairs above 5 px | 212 / 641 | 35 / 641 |
| Native adjacent median and P95 | 1.93 and 84.56 px | 1.08 and 5.18 px |
| Native median retained area | 86.93% | 86.09% |

For the native comparison, we fused all 661 pinned JPEGs in order with
Parfait, Auto, cubic resampling and automatic crop on the GPU. We scored
the registration report from each TIFF run. All 337 flagged frames kept
their issue code. The per-stack median improved in 12 stacks and was
unchanged in eight. Coverage still varies. Stack-06 retained 66.22% of
the canvas, down from 78.43%. Stack-19 retained 65.85%, down from 74.50%.

On Stack-06, the median tracking residual fell from 68.89 to 1.02 px for
neighbors and from 132.38 to 2.97 px five frames apart. Two adjacent pairs
still exceeded 5 px. In the [fused antenna check](regression.md#optional-original-resolution-check),
the widest connected stroke on the left went from 61.8% to 100% of the
measured width. Broad duplication on the right fell from 99.6% to 0% of
columns. There is still a soft right tip and a small area of overlapping
detail on the right shaft. The two interior rectangles exclude the tips.

The added `long-motion` test also passed the existing thresholds. Across
720 observable frame comparisons, camera P95 fell from 13.91 to 13.17 px.
The worst frame in `leg-248621` rose from 0.71 to 1.31 px. Of the 168
sharp subject landmarks, 80 were over 5 px from the middle pose in both
builds. This is a remaining limitation for independently moving limbs.

## Soft texture after camera recovery

With the camera placements from `97c429f7`, the wood behind Stack-06 still
looked smooth. Frames 39 and 40 show a similar pattern in the two principal
wood patches. On the left, frame 1 had the single largest Parfait contribution
at 82.5% of pixels and frame 40 at 4.4%. Frame 40 has the strongest repeatable
pattern here. Even averaging all 40 frames with the same placements gave
0.135 gain on the left. Registration alone could not explain the loss.

Parfait now measures repeated changes in brightness on neighboring scan
lines at several spacings. It averages this evidence across a patch, limits
its contribution when colors disagree with the running image and checks
for reversals before treating a difference as an exposure shift. A version
without the color check restored more contrast on some patterns but also
copied a displaced wing into Stack-05. Checking the color of the receiving
pixel across a wider region also prevented an interruption in a blurred
leg on Stack-17. With these checks in place, frame 1 contributes the most
at 22.3% of pixels in the left patch and frames 38–40 at 63.3%.

The [native check](regression.md#optional-original-resolution-check)
compares each patch with the same pixels in frame 40. Gain measures the
contrast of the corresponding pattern in the tested frequency band.
For comparison, the last column uses an existing Zerene PMax render
mapped into frame 40 coordinates with its recorded registration.

| Stack-06 region | Earlier gain | New gain | New correlation | PMax gain |
| --- | ---: | ---: | ---: | ---: |
| Left | 0.005 | 0.543 | 0.774 | 0.86 |
| Inner | 0.069 | 0.564 | 0.733 | 0.84 |
| Far | 0.010 | 0.003 | 0.014 | 0.65 |
| Right | 0.075 | 0.175 | 0.426 | 0.80 |
| Low | 0.007 | 0.560 | 0.649 | 0.89 |

Both antenna shafts retained 100% connected width with no wide columns.
The Stack-17 leg retained at least 21 dark pixels in every tested row,
matching the earlier minimum. The far patch lost what little contrast it
had and the right patch is still weak. Independently moving parts can
still soften, and coarse noise can resemble texture. Both stacks were
used during development.

Across all 20 native butterfly stacks, the ordered inputs, registration
reports for all 661 frames and crops matched the camera recovery run.
Stack-01 gained texture on the wood and the soft wing. A patch on the
upper wing of Stack-09 lost detail near (2491, 777) in the cropped image.
The repeated antenna tips on Stack-01 remain visible.

To isolate fusion on the 101 Infinigen D29 cases, run the benchmark's
`score` step against identical saved registration reports with each CLI.
Mean gradient MAE fell from 0.008282 to 0.008275 and mean linear RGB MAE
from 0.018493 to 0.018483. Gradient error decreased on 79 cases and
increased on 22. RGB error decreased on 71 and increased on 30. The
largest increases were 0.0000084 on `d29-04` for gradient error and
0.000085 on `d29-06` for RGB error. These are existing regression sets.

## Recovering broad contrast on soft surfaces

The baseline here is `21706c52`, including the repeating texture change
above. Parfait could already recognize repeated reversals of brightness.
But a broad ridge or a small patch of irregular grain often failed those
profile checks. A single weight decided how much of the entire source
pixel to keep. When the grain supplied too little evidence, many blurrier
observations diluted the contrast.

### What accounts for the gap

I checked the Lapstack source at `33aa58b9f3d8d4280873cfc8d44288c106d926c3`
(`lapstack-core/src/pyramid.rs` and `fuse.rs`) and the installed Zerene
Stacker 1.04 build T2026-05-04-0750 (static JVM inspection and the batch
log). The comparison uses the saved outputs of Lapstack CPU and Zerene
PMax on the same originals.

- Lapstack scored squared luminance over a weighted 3 × 3 neighborhood
  independently on each of six Laplacian levels. The winner supplied
  the signed RGB detail. It used variance and entropy for the residual.
- PMax compared squared brightness detail per position and level, keeping
  the signed components together. Its finest level can use neighborhood
  energy to suppress grit. This describes PMax only.
- In both methods a soft pattern can win on a coarse level without also
  winning a high-frequency comparison. Frame 39 and 40 of Stack-06 had
  median wood correlation 0.005 in the 1–2 px Gaussian difference band,
  0.951 at 4–8 px and 0.994 at 8–16 px. The finest variation was mostly
  unrepeatable.

For a controlled comparison, I held Pancake's camera transforms and base
tone fixed and approximated the Lapstack selection rule on luma with
cubic resampling. Replacing just levels 2–5 raised median wood gain from
0.543 to 0.889. But 11.85% of the strongest 1% of edge pixels changed by
over 12 codes on the 0–255 scale. Replacing all six levels raised gain to
0.904 and fine RMS in a smooth patch from 0.48 to 4.49 codes. This was a
diagnostic approximation, separate from the actual competitor renders.

### What changed

The [shared kernels](../../../pancake/src/fusion/focus/parfait/surface.rs)
compare brightness patterns on a grid of 4 × 4 pixel averages. Each cell
keeps the strongest positive cross product between consecutive frames.
Both the surrounding patch and the smaller center must agree. The clearer
member of that pair supplies a signed difference from regional illumination.
The final pass subtracts the same component of the existing blend and
applies a bounded correction. Color remains from the base blend, with a
hue-preserving adjustment if one channel runs out of room.

The pass uses at most two extra bytes per original pixel, independent of
bracket length. It limits changes near resolved outlines in any frame,
missing coverage, large temporal changes and unsupported patterns. Wider
protection around contours removed a measured ghost on a pale moving
leaf. Reducing the illumination radius near borders stopped dark padding
from influencing distant areas of small images. These choices can leave
some texture soft. In Stack-14 a faint transition remains below the
subject near (1286, 2166) in the cropped output.

### Measurements

The five Stack-06 regions compare the 4–16 px luma band with frame 40.
Each competitor uses its logged transformation into the corresponding
output. A gain of 1 reproduces the source contrast. Correlation checks
whether the variation is in the right place.

| Wood region | Previous gain | New gain | New correlation | Lapstack gain | PMax gain |
| --- | ---: | ---: | ---: | ---: | ---: |
| Far | 0.003 | 0.922 | 0.958 | 0.761 | 0.650 |
| Left | 0.543 | 0.936 | 0.974 | 0.951 | 0.858 |
| Inner | 0.564 | 0.980 | 0.993 | 0.914 | 0.842 |
| Right | 0.175 | 0.791 | 0.807 | 0.873 | 0.799 |
| Low | 0.560 | 0.812 | 0.809 | 0.970 | 0.887 |

The [soft background check](soft_surfaces.md) scores 65 additional patches
in eight other brackets. The error is RMS difference divided by the RMS
of the original pattern. A flat result scores 1. The rightmost column
gives each bracket equal weight because 43 patches come from Stacks 01
and 02.

| Method | Median gain | Median correlation | Median error ↓ | Mean of bracket median errors ↓ |
| --- | ---: | ---: | ---: | ---: |
| Previous Parfait | 0.443 | 0.681 | 0.747 | 0.768 |
| New Parfait | 0.939 | 0.993 | 0.142 | 0.311 |
| Lapstack | 1.046 | 0.973 | 0.251 | 0.325 |
| Zerene PMax | 1.035 | 0.958 | 0.322 | 0.375 |

With equal bracket weight, new Parfait still trails both in contrast gain
(0.841 against 0.999 and 0.997). The single Stack-15 tile has error 0.772
against 0.133 and 0.245. On 112 quiet control patches the median 1–3 px
RMS went from 0.099 to 0.100 code, compared with 1.198 and 0.914. These
are development photos. The test measures fidelity to available source
detail, not to a hypothetical sharp photograph.

All 20 native butterfly brackets retained their crops and all 661 frame
placements. The Stack-06 shaft tests retained 100% connected width on
both sides with no wide columns. The Stack-17 leg kept its minimum width
of 21 dark pixels. These tests exclude the clubs and cannot rule out a
double tip.

### Motion and other regression checks

I repeated 39 controlled brackets, including camera shake, wind, wings,
legs and moving antennae. For 18 moving whole parts, F1 compares the
output to the best matching observed silhouette at 40% contrast.
In 20 moving split-focus cases, each of seven stations is sharp somewhere
in the bracket, but no frame resolves all seven. The common-pose column
counts recovered stations in one observed pose per case. Joined counts
connected paths on the 17 eligible shafts. Duplicate columns have more
than one foreground run at 50% contrast after closing gaps up to three
rows. A connected path can still include two different poses.

| Method | Moving F1 ↑ | Common pose / 140 ↑ | Joined / 17 ↑ | Duplicate columns ↓ |
| --- | ---: | ---: | ---: | ---: |
| Previous Parfait | 0.876 | 82 | 6 | 3.2% |
| New Parfait | 0.876 | 82 | 6 | 3.2% |
| Lapstack | 0.695 | 86 | 12 | 16.1% |
| Zerene PMax | 0.700 | 85 | 13 | 19.1% |

All four recovered 140 stations if allowed to select a different pose
at each station. There was no per-case motion flag at a 0.005 tolerance
against previous Parfait. In extra crossings over textured backgrounds,
the largest measured change on the tested silhouettes was 0.008 on a
0–255 scale. Combining separately focused segments along a single
consistent moving path remains an open problem.

On 101 Infinigen D29 renders with fixed registration, mean gradient MAE
rose from 0.008275 to 0.008277 and linear RGB MAE from 0.018483 to
0.018494. RGB error increased in 64 scenes, decreased in 23 and tied in
14. The largest increase was 0.000179. All four splits passed the
existing comparisons. These sets have been examined during development,
including to diagnose the border issue.

## Parfait sharpness boundaries on real butterflies

On 2026-12-23 we compared the `1f935871` output with the revised
reconstruction on the 20 original [pinned brackets](field.json). These are
development photographs. No synthetic cases contribute to these results.
The [comparison procedure](regression.md#optional-original-resolution-check)
uses the same photographs, order, crop and camera transforms for each pair.

### What caused the steps

- A square exclusion window around an outline could cut the broad brightness
  correction to zero in a single 4 × 4 cell. Replaying the old correction
  on the 40 registered Stack-06 inputs reproduced the upper wing patch to
  within 0.10 luma levels RMS. All 19 adjacent-cell jumps of 12 levels or
  more in that patch were dominated by the edge guard. The winning frame
  stayed the same. Linear interpolation also left slope changes every
  four pixels.
- The narrow antenna influenced the blend far into the surrounding orange
  field. In that strip one exposure supplied much of the fine grain.
  Farther away, several exposures averaged it down. The imbalance was
  already present in `21706c52`, before the broad contrast correction.

The new reconstruction uses a circular guard, averages the contrast
deficit and its confidence separately, and expands the result with cubic
B-splines. It retains local corrections where nearby cells agree.
The grain adjustment checks local variance, curvature and directional
correlations to avoid suppressing fine structures. A separate check for
strongly diluted highlights requires matching positive structure in the
blend and the contributing pair. The kernels reuse the existing scratch
planes. The source inspector still reports the original blend weights.

### Measurements

The median across brackets is computed separately for each column.
The grain measures are in 0–255 luma units.

| Median across 20 brackets | Before | After | Brackets lower |
| --- | ---: | ---: | ---: |
| Four-pixel grid bias | 3.535% | 0.766% | 19 |
| 99th percentile grain jump | 0.342 | 0.084 | 20 |
| Maximum grain jump | 1.093 | 0.321 | 20 |

Grid bias on Stack-10 rose from 0.728% to 0.759%. The full-image check
found zero newly isolated or missing strong contour pixels. It cannot rule
out changes along existing edges or weaker ghosts. Both marked shafts in
Stack-06 remained connected across 100% of their test boxes with no wide
columns, and the Stack-17 leg retained at least 21 dark pixels on every
tested row.

| Stack-06 native check | Before | After |
| --- | ---: | ---: |
| Grain near / far from right shaft | 1.373 / 0.385 | 0.301 / 0.309 |
| 97th percentile grain jump along shaft | 0.513 | 0.019 |
| 98th percentile wing response, 1.7–5 px band | 3.865 | 1.557 |
| Shaft contrast RMS, 0.65–2 px band | 13.730 | 13.730 |
| Right tip gain against frame 1 | 0.357 | 0.725 |
| Right tip correlation | 0.731 | 0.960 |

### Remaining differences

The tip looks warmer than the first source. This is one clear example
of recovery, insufficient to establish a general improvement on moving
highlights. A less selective variant also lifted unwanted shapes in the
background of Stack-14 and was rejected. On a narrow strip of defocused
wing above the right shaft, Lapstack and PMax retain more contrast than
the revised blend. Cross-program positions are approximate because the
outputs place moving features differently.

Across the [65 soft patches](soft_surfaces.md), median gain went from
0.939 to 0.928, correlation from 0.993 to 0.990 and normalized error from
0.143 to 0.146. Mean bracket median error rose from 0.311 to 0.327.
In two 36 × 36 pixel crops flagged during development, we projected
0.6–2.2 px band detail onto the mean of two locally aligned exposures.
The Stack-13 eye at cropped (937, 1547) retained 1.607 of 1.648 levels
against frames 14 and 15. The Stack-12 hairs at (1295, 1644) retained
2.271 of 2.271 against frames 19 and 20. These spot checks and the grain
scores measure different properties. Neither establishes an overall
ranking of stackers.
