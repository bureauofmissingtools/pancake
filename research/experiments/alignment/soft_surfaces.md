# Soft background regression check

This optional native check measures how much of a weak background pattern
survives fusion when no frame fully resolves it. It uses 65 fixed patches in
eight butterfly brackets, separate from the Stack 06 development regions.
Pair it with the [moving subject checks](regression.md#optional-original-resolution-check).

## Run

Start at the repository root with the private original JPEGs and a GPU
supported by Pancake. The photos directory must contain
`butterflies/Stack-01` and the other directories listed below. The scorer
checks each ordered bracket against [field.json](field.json). The
[region table](soft_surfaces.py) contains the complete sampling geometry.
Rebuilding requires no competitor software, saved registration or image cache.

```sh
set -eu
bench="$PWD/research/experiments/alignment"
out="$PWD/artifacts/soft-surfaces"
photos=/path/to/pancake-sample-images
mkdir -p "$out"
uv venv --python 3.13.2 "$out/env"
py="$out/env/bin/python"
uv pip sync --python "$py" "$bench/requirements-regression.txt"
(cd "$bench" && "$py" -m unittest test_soft_surfaces)
(cd pancake && cargo build --locked --release -p pancake-cli &&
  "$py" "$bench/soft_surfaces.py" "$photos" --cli target/release/pancake-cli)
```

To rescore existing renders, substitute `--results /path/to/results` for
`--cli target/release/pancake-cli`. Supply a cropped RGB16 `Stack-01.tif`
and its matching `Stack-01.json` CLI output for every bracket. Use
`--gpu --keep-order --method parfait --alignment-mode auto --alignment-ref auto --auto-crop --bit-depth 16 --registration-report --json`.
Keep pairs from the same invocation together. A clipped tile fails the run.

## Interpretation

Each measurement compares a 192 × 192 tile of the original donor frame
with the same region of the fused image. The scorer maps the tile from
frame one into the donor, then through the inverse reported camera transform
and the output crop. It uses cubic sampling and 80 px of padding. There is
no local position search. On encoded luma it subtracts Gaussian blurs with
standard deviations of 4 and 16 px and subtracts the mean of each tile.

- **Gain** is the signed slope of the result against the donor. A gain of
  one preserves the pattern's contrast. Larger values can indicate amplification.
- **Corr** is correlation with the donor. Unrelated grain can raise variance
  without raising correlation.
- **Error** is RMS difference divided by donor RMS. Lower is better and
  loss of the entire pattern scores one on a flat output.

The baseline uses the repeating texture change `21706c52`. The new results
include the correction for broad contrast. See the [comparison with Lapstack
and PMax](results.md#recovering-broad-contrast-on-soft-surfaces).
Rows are medians of tile scores. Pooled gives all tiles equal weight.
Macro averages the eight rows equally to limit the influence of Stacks 01
and 02. Compare all three quantities and review the per-stack results.

| Stack | Tiles | Previous gain | Corr | Error | New gain | Corr | Error |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 01 | 18 | 0.4390 | 0.5836 | 0.8240 | 0.9595 | 0.9923 | 0.1386 |
| 02 | 25 | 0.4719 | 0.7624 | 0.6486 | 0.9703 | 0.9985 | 0.0638 |
| 03 | 3 | 0.5243 | 0.6812 | 0.7374 | 0.9092 | 0.9277 | 0.3749 |
| 07 | 5 | 0.1535 | 0.4825 | 0.9053 | 0.7130 | 0.9033 | 0.4495 |
| 08 | 4 | 0.7478 | 0.9321 | 0.3864 | 0.9493 | 0.9892 | 0.1499 |
| 09 | 3 | 0.2014 | 0.6133 | 0.8397 | 0.8826 | 0.9947 | 0.1489 |
| 12 | 6 | 0.1560 | 0.4892 | 0.8896 | 0.8972 | 0.9233 | 0.3866 |
| 15 | 1 | 0.0993 | 0.5585 | 0.9127 | 0.4435 | 0.6382 | 0.7719 |
| Pooled | 65 | 0.4428 | 0.6812 | 0.7471 | 0.9391 | 0.9931 | 0.1425 |
| Macro | 65 | 0.3491 | 0.6379 | 0.7680 | 0.8406 | 0.9209 | 0.3105 |

The earlier camera recovery build (same Pancake source as `97c429f7`)
gave pooled gain 0.0534, correlation 0.2562 and error 0.9679. Its macro
scores were 0.0989, 0.3500 and 0.9383.

## How the regions were chosen

We marked stationary backgrounds on source previews, avoided moving
contours and inspected the resulting source crops. For selection we aligned
original JPEGs at half resolution using the mean of Lapstack and PMax
source-to-first-frame matrices. The stored similarities are the inverses
of these mean matrices. Each donor maximized the product of broad-band RMS
and its best correlation with an adjacent frame. Candidates needed at
least 0.8 correlation and at least 80% of the maximum broad RMS. We kept
broad RMS between 0.65 and 7 on the 8-bit scale. In the finer 1.1–3 px
band, peak RMS had to be at most 1.9. The square root of the maximum
positive adjacent covariance had to be at most 0.9 and at most 45% of
donor broad RMS. All scales are expressed in original pixels.

The selected regions are mostly wood. The last frame was the donor for
63 of 65 tiles. These photos were used in development and have no
perfectly focused ground truth. The scores measure transfer of the known
pattern and cannot establish motion handling, noise suppression or
performance on unrelated scenes.
