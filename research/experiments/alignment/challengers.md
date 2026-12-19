# Comparing alignment strategies on development data

Run these experiments after [rebuilding the benchmark and baseline](regression.md).
They read the same camera reports and compare maps on the same stack membership.
The experimental paths use Python, NumPy and OpenCV. They are for selecting an
approach and do not set production warning or crop policy. The script accepts
development and field inputs only.

```sh
(cd "$bench" && "$py" -m unittest test_challengers)
"$py" "$bench/challengers.py" dev "$out/cache" "$out/before" "$out/dev-proposals.json"
"$py" "$bench/challengers.py" field "$out/cache" "$out/before" "$out/field-proposals.json"
```

## Geometry experiments

Estimate four parameters (translation, roll and uniform scale) at four levels
of a Gaussian pyramid. Refine with robust weighted least squares on intensity
residuals. Independently score tile correlation on a fixed subset. Use the
shipping transform as the fallback for weak links in both chain experiments.
The outward variant estimates each link in processing direction starting from
the same Auto anchor. The evidence variant also considers a direct fit to the
anchor and the existing map. It scores all three against both the adjacent
frame and the anchor. The graph jointly solves complex similarities with
links at distances one, two and four plus direct anchor links, reweighting
inconsistent edges over four iterations.

| Method | Synthetic >2 px / 1,400 | Legacy >2 px / 45 | D29 >2 px / 96 | InFlux adjacent >5 px / 201 | InFlux lag five >5 px / 127 | Field adjacent >5 px / 1,531 | Field lag five >5 px / 1,412 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | 122 | 0 | 92 | 59 | 44 | 213 | 270 |
| Chronological similarity | 99 | 9 | 77 | 13 | 34 | 0 | 1 |
| Outward similarity | 88 | 10 | 59 | 13 | 31 | 0 | 3 |
| Evidence selection | 17 | 0 | 71 | 14 | 29 | 2 | 13 |
| Graph | 80 | 10 | 66 | 14 | 31 | 0 | 1 |

All four approaches would look persuasive on insect photos alone. The
similarity model lacks the affine and perspective terms needed in other
scenes. The graph also needs future frames. Evidence selection produced
the strongest synthetic result, but its D29 frame P95 rose from 20.62 to
24.42 px and its five-frame InFlux P95 from 175.46 to 294.77 px. An early
Rust experiment that let larger patches settle conflicts as verified links
also increased silent errors on both the generated and rendered sets. A
wrong verified link can change every later map.

## Local motion

After applying the baseline camera maps, estimate two-way dense inverse
search flow to the middle pose and accept displacement only when the round
trip is under one pixel. Evaluate the sharp donor in each of the six
non-middle frames and a nearby control offset 38 pixels vertically. The
solver receives no ground-truth stations. A control is a neighboring scene
point and may be occluded during a large swing.

| Part | Median donor error before → after, px | Largest extra control error, px |
| --- | ---: | ---: |
| Foliage | 16.20 → 3.00 | 0.75 |
| Wing | 12.81 → 2.50 | 2.68 |
| Antenna | 9.91 → 10.19 | 1.19 |
| Leg | 4.41 → 2.74 | 1.04 |

Across all 240 donors the median fell from 10.10 to 3.82 px. P95 stayed
near 69 px. One previously accurate wing control crossed 2 px. Reciprocal
flow can follow background texture visible through a defocused thin part.
Keep this experiment separate from the global warp. It does not demonstrate
that Parfait can select the right sharp donor or reconstruct an occlusion.
