# Auto alignment regression benchmark

Use this benchmark to catch alignment failures across focus sweeps before changing
the shared registration engine. Run the released CLI on CPU, with the original
order and automatic model and anchor. The first frozen comparator is
`7cfd1468cb9821093fb677c9c4a41f32defb0957`. The [older comparison](README.md)
uses a fixed first frame and a smaller set of scenes. See the
[experimental strategies](challengers.md) and [paired results](results.md).

## Rebuild from a clean checkout

Run from the repository root on x86-64 Linux with Git, uv, curl, GNU time,
and the [Pancake build prerequisites](../../../pancake/DEVELOPING.md).
Use a full Git history so the baseline commit is available. The public inputs
need about 15 GB in BokehForge's shared raw data directory. Keep additional
space for both Rust builds and about 1.2 GB of public derived images. Nothing
under the cache or run directories belongs in Git.

```sh
set -eu
out="$PWD/artifacts/alignment-regression"
bench="$PWD/research/experiments/alignment"
export BOKEHFORGE_DATA_ROOT="${BOKEHFORGE_DATA_ROOT:-$HOME/.local/share/pancake/datasets}"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 RAYON_NUM_THREADS=2
mkdir -p "$out"
uv venv --python 3.13.2 "$out/env"
py="$out/env/bin/python"
uv pip sync --python "$py" "$bench/requirements-regression.txt"
(cd "$bench" && "$py" -m unittest test_regression test_challengers test_native_butterflies test_soft_surfaces)
base=$("$py" -c 'import json,sys;print(json.load(open(sys.argv[1]))["baseline"])' "$bench/regression.json")
git worktree add --detach "$out/baseline-source" "$base"
(cd "$out/baseline-source/pancake" && cargo build --locked --release -p pancake-cli)
cp "$out/baseline-source/pancake/target/release/pancake-cli" "$out/baseline"
for split in dev holdout confirmation unseen; do
    "$py" "$bench/brackets.py" "$split" "$out/cache"
    (cd pancake && "$py" "$bench/regression.py" run "$split" "$out/cache" "$out/before" "$out/baseline")
done
```

For future regressions against the shipped fix, select the `guarded` pin
instead of `baseline` in the checkout command. The former is the measured
Rust commit and the latter reproduces the original comparator. Always run
the benchmark scripts from the current checkout against both binaries.

### Long sweeps with moving subjects

The `long-motion` split runs without downloads or private photos. It adds
24 sweeps of 31 frames with handheld translation, rotation, focus breathing
and a narrow band of sharp detail crossing a bending antenna, jointed leg,
flapping wing or windblown subject. The seed range, order and encoded
checksum are in [regression.json](regression.json). Run this as a separate
regression set. It was added after the first benchmark and its cases are
known to development.

```sh
"$py" "$bench/brackets.py" long-motion "$out/cache"
(cd pancake && "$py" "$bench/regression.py" run long-motion "$out/cache" "$out/before" "$out/baseline")
(cd pancake && "$py" "$bench/regression.py" run long-motion "$out/cache" "$out/after" target/release/pancake-cli)
"$py" "$bench/compare.py" long-motion "$out/after" --baseline "$out/before"
```

The seven measured stations have their sharpest detail at frames 1, 6,
11, 16, 21, 26 and 31. Each station uses its own sharp frame and compares
its position to the middle pose. The existing seven-frame sweeps still
use one successive frame per station.

### Compare a candidate

Use a fresh result directory for each candidate. During development only
run `dev`. To reproduce the full comparison repeat for `holdout`, `confirmation`
and `unseen`. Keep the raw CLI reports, images, track arrays and per-scene
results local. For a subsequent release, reserve new scene families before
inspecting the scores.

```sh
split=dev
(cd pancake && cargo build --locked --release -p pancake-cli)
(cd pancake && "$py" "$bench/regression.py" run "$split" "$out/cache" "$out/after" target/release/pancake-cli)
"$py" "$bench/compare.py" "$split" "$out/after" --baseline "$out/before"
```

Use `--jobs 1` on the runner for timing comparisons on an idle machine.
`capture` saves the raw reports and `score` processes them separately. Use
the same binary for both. A failed CLI, incomplete split, changed corpus, or
unpaired run fails the comparison. The encoded PNG digest is intentionally
strict. Codec builds and floating-point behavior can vary between hosts.

For a second geometric check, run the following on each split containing
known transforms. This uses the measured registration anchor as the origin
and requires that both CLIs select the same anchor. Retain the original
comparison as well. It also reports symmetric errors for every pair of
rendered frames. The [results](results.md) document first-frame failures
on `confirmation` and `unseen` when comparing the two historical pins.
Run the diagnostics independently when investigating those splits.

```sh
"$py" "$bench/anchored.py" "$split" "$out/cache" "$out/before" "$out/after"
```

## Frozen population

| Split | Stacks | Frames | Contents |
| --- | ---: | ---: | --- |
| dev | 198 | 1,980 | 150 generated, 24 older rollout, 12 Infinigen, 12 InFlux |
| holdout | 109 | 1,186 | 90 generated, 12 new Infinigen seeds, six InFlux clips from four other families, Hopper |
| confirmation | 106 | 1,116 | 90 generated, 12 more Infinigen seeds, four other InFlux families |
| unseen | 65 | 585 | Every remaining independent D29 seed, one view each |
| field | 28 | 1,560 | Optional private development supplement, all 20 butterfly brackets and eight other insect stacks |

[regression.json](regression.json) pins memberships, seeds, capture hashes,
the baseline and ordered input digests. [brackets.py](brackets.py) expands
each seed into a single stack without filtering. The three synthetic splits
share recipes but never seeds. They include static focus changes, roll,
translation, breathing, affine and perspective distortion, exposure, noise,
repeated patterns, a blank middle frame, an independently translating plane,
foliage, antennae, wings, jointed legs and 30/60/100-frame drift. Generated
long edges are 384, 512 and 640 pixels. The 24 previously inspected rollout
cases now belong to development.

- [InfinigenDefocus](https://huggingface.co/datasets/venkatsubra/InfinigenDefocus)
  uses the archive and SHA-256 from [BokehForge's D29 entry](../../../bokehforge/src/bokehforge/data/sources.json).
  The new views take the first view per unseen seed in SHA-256 order of
  `alignment-v2:<seed>`. Include all nine f/1.4 images, apply known motion and
  score the resulting Parfait render against the all-in-focus image.
- [InFlux-Real](https://huggingface.co/datasets/princeton-vl/InFlux-Real) uses
  the calibration file pinned in [optical.py](optical.py). Decode 20 equally
  spaced samples across the longest calibrated fixed-zoom run. When a clip
  has no finite intrinsics, require a contiguous, entirely fixed-zoom clip
  and use its whole span. No inferred camera calibration enters the score.
- Hopper uses the 30 consecutive JPEGs in the immutable public demo revision
  named in the builder. Real inputs are resized to a 960 px long edge.
- The optional [field manifest](field.json) requires access to the original
  `pancake-sample-images` directory. Run
  `"$py" "$bench/brackets.py" field "$out/cache" --photos /path/to/pancake-sample-images`
  and use the same baseline and candidate commands with `split=field`.
  Each directory pin gives a count and the SHA-256 of concatenated binary
  SHA-256 digests of the JPEGs in lexical filename order. The public benchmark
  can be rebuilt independently of these originals.

### Optional original-resolution check

Run the separate GPU check with the original butterfly JPEGs. This measures
all 20 brackets at their supplied dimensions. Track up to 600 corners on
a twofold area reduction of the grayscale originals. Convert back to
pixel centers with `2 * xy + 0.5` and require at least eight reciprocal
matches. These distances use different pixel grids and support criteria from
the 960 px field benchmark. Keep the summaries separate.

```sh
(cd pancake && "$py" "$bench/native_butterflies.py" /path/to/pancake-sample-images \
  "$out/baseline" target/release/pancake-cli "$out/originals")
```

For a direct check of fusion, render the pinned Stacks 06 and 17 with
Parfait. Each run uses its own temporary 16-bit TIFF and registration
report.

```sh
(cd pancake && "$py" "$bench/test_native_butterflies.py" \
  /path/to/pancake-sample-images --cli target/release/pancake-cli)
```

On Stack-06 require median residuals of at most 5 original pixels for adjacent
and five-frame pairs, with support for at least 39 and 34 pairs respectively.
Two annotated rectangles in frame 40 cover the dark antenna shafts
against the orange background. In each rectangle a connected stroke
below 85 on the 8-bit gray scale must span at least 90% of its width.
At most 10% of columns may have dark pixels spanning more than 40 pixels
vertically. A changed anchor or a crop that clips a rectangle requires
review. The test detects broad duplication and broken shafts. Inspect
the wing crossing and closely spaced edges separately.

The Stack-06 check also compares the same soft orange area 35–89 and
135–170 pixels from the right antenna. It limits the difference in fine
grain, the jump between neighboring strips and the strongest short-scale
brightness changes in the defocused wing. A separate minimum on the
shaft’s contrast guards against simply blurring the whole image. Frame
one supplies a soft but distinct tip. Require a gain of at least 0.60
and correlation of at least 0.90 against its registered 3–23 px band.
These limits apply to this particular bracket.

For an overview of fusion boundaries on **all 20 real butterfly brackets**,
run the following with the previous and current CLI builds. Each argument
can also be a saved directory containing matching `Stack-NN.tif` and
`Stack-NN.json` files from those settings.

```sh
(cd pancake && "$py" "$bench/butterfly_boundaries.py" \
  /path/to/pancake-sample-images "$out/baseline" target/release/pancake-cli)
```

The script verifies the original JPEG pins and order, renders cropped RGB16
TIFFs with automatic registration on the GPU, and rejects changes to the
camera solution. Both columns use the same low-gradient areas from the
previous build. Read each set of three columns as follows.

- **Grid%** measures how strongly brightness curvature favors the
  boundaries of 4 × 4 cells. The score compares the two outer and two
  inner sampling positions per axis, then averages the absolute percentage
  differences. The offsets refer to the registration canvas before cropping.
- **P99** and **Max** report the 99th percentile and maximum grain jump
  in encoded 0–255 luma units. Compare neighboring 16 × 48 pixel strips
  in both orientations, advancing by four pixels. Grain is the mean absolute
  difference from a Gaussian with a standard deviation of 0.9 pixels.
- **Lost** and **New** count contour pixels with a gradient of at least
  six levels per pixel after a 1.2 px Gaussian and no response of at least
  three within two pixels in the other export.

The comparison reports changes without assigning an overall quality score.
Inspect the TIFFs and run the [source texture checks](soft_surfaces.md)
as well. A low seam score alone can reward lost detail.

The same render measures five patches of wood that never come fully into
focus. Frame 40 has the strongest grain confirmed by the preceding frame
in these patches. At the same canvas coordinates, subtract Gaussian blurs
of encoded luma at 4 and 16 px standard deviation and center each patch.
Require a regression slope of at least 0.85 against frame 40 and correlation
of at least 0.90 for `wood-left`, `wood-inner` and `wood-far`. Both scores
must reach 0.65 for `wood-right` and `wood-low`. This checks the contrast
of the corresponding pattern.
Unrelated noise can raise local variance without preserving that pattern.
The [soft background check](soft_surfaces.md) extends this comparison to
65 more patches in eight other brackets.

Stack-17 checks whether recovering soft detail removes part of a moving
leg against a gray background. In the 90 × 120 px rectangle starting at
(1707, 1862) in frame 20, every row must retain at least 16 pixels below
90 on the 8-bit gray scale. The camera recovery baseline has 21 at its
narrowest. Both brackets were used during development.

## Scores and acceptance

All coordinates refer to the supplied image grid. Rebase every camera map to
frame zero. Score P95 displacement over 80 interior landmarks per observable
frame, including warnings. Record deliberately blank frames separately and
require a warning. A gross error is over 2 px. When either endpoint warns,
the error is still geometric but is excluded from the silent count. Preserve
both the typical stack's worst frame and the last-frame tail. For flexible
subjects, measure where each sharp donor lands relative to the middle pose
at seven stations. This separates background registration from subject shape.
The moving-layer tests measure geometry, not donor selection inside Parfait.

Real pairs at lags one and five use reciprocal Lucas–Kanade tracking, round
trip within 0.75 px, patch correlation at least 0.88, at least 24 matches
across four of 16 cells. Keep all surviving features including moving ones.
Report unsupported pairs separately. The median residual per supported pair
measures consistency, not absolute camera truth. Report retained crop area as
a fraction of the canvas. Infinigen measures linear RGB and gradient MAE on a
fixed interior after common resampling with the estimated maps.

The [comparison](compare.py) checks each cohort separately. Reject increases
in gross, silent, missed blank, unsupported or over-5-px counts. Allow 0.05 px
in median error and 0.25 px at P95 and for final drift. Limit mean fusion
error increases to 0.0001 and median retained area loss to two percentage
points. Inspect paired losses, peak RSS, elapsed time and warnings separately.
A passing change still needs a measurable improvement. Freeze selection on
development and use the holdout once as a veto. If a change fails and the
failure informs a revision, draw new confirmation scenes before trying again.
All scores published here are now regression checks for future work.

## Baseline recorded before algorithm work

On the frozen development CLI, zero of the 45 observable legacy frames
exceeded 2 px, compared with 122 of 1,400 in the expanded synthetic set.
Seventy of those 122 were silent. The synthetic median was 0.196 px, P95
4.510 px and last-frame P95 10.492 px. All 13 deliberate gaps were flagged.
The 12 D29 stacks had mean gradient MAE 0.008754 and RGB MAE 0.019646.
InFlux had 59 of 201 supported adjacent pairs and 44 of 127 supported
lag-five pairs over 5 px. Another 80 pairs lacked enough support across the
two lags. The complete public holdout was run before algorithm work, with
its metrics reserved for the final check.
