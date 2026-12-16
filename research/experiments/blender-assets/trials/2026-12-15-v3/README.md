# Stackroom Blender objects · v3 surface study

**Retain the generator at `f40db20`.** Trial 19 measured the existing generator under the revised protocol. Its minimum was 50, weighted score 57.77 and mean 61.1. Trials 26 and 27 matched its minimum and lost on weighted score. Six of ten batches were complete. Subjects varied and could recur. The results cannot establish paired changes or generalization to new families.

**Fresh confirmation (28) was incomplete.** The isolated selector returned an empty ranking at position 4. Position 2 scored 29 with abrupt gill joins, blocky pigment tiles and hard-edged illumination. The baseline minimum is an observed result on one draw.

## Draw order

Selection maximizes minimum, then 0.7 × mean + 0.3 × minimum. A −1 disqualifies the entire batch. Each record gives the parent commit, generator and pool hashes, prompts, seeds, evidence, output paths and draw receipt. The commit column identifies the record. Each experiment began with the trial 19 generator.

| Trial | Minimum | Weighted | Mean | Grades 1–10 | Weakest or failed positions | Commit |
|---|---:|---:|---:|---|---|---|
| [19](19.json) | 50 | 57.77 | 61.1 | 50, 60, 86, 50, 71, 50, 50, 74, 60, 60 | 1, 4, 6, 7 | `5473a3e` |
| [20](20.json) | — | — | — | 85, 50, 50, -1, 50, 69, 62, 50, 50, 62 | 4 | `d68b1fa` |
| [21](21.json) | 34 | 51.36 | 58.8 | 50, 50, 34, 61, 75, 76, 62, 50, 50, 80 | 3 | `5384216` |
| [22](22.json) | — | — | — | -1, -1, -1, -1, -1, -1, -1, -1, -1, -1 | 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 | `da741d9` |
| [23](23.json) | 35 | 50.47 | 57.1 | 62, 71, 50, 76, 50, 61, 50, 71, 35, 45 | 9 | `f2c61bc` |
| [24](24.json) | 34 | 51.78 | 59.4 | 61, 49, 50, 67, 78, 34, 75, 60, 62, 58 | 6 | `9259cb2` |
| [25](25.json) | — | — | — | 50, 62, 71, 50, -1, 50, 61, 50, 50, 35 | 5 | `9f22eb9` |
| [26](26.json) | 50 | 56.93 | 59.9 | 58, 55, 75, 75, 77, 59, 50, 50, 50, 50 | 7, 8, 9, 10 | `bed6944` |
| [27](27.json) | 50 | 56.58 | 59.4 | 50, 50, 80, 69, 50, 50, 61, 60, 62, 62 | 1, 2, 5, 6 | `6fdf692` |
| [28](28.json) | — | — | — | 50, 29, 75, -1, 50, 58, 50, 50, 79, 50 | 4 | `350fb70` |

## Grades by archetype

| Archetype | 19 | 20 | 21 | 22 | 23 | 24 | 25 | 26 | 27 | 28 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Fibers and textiles | 50 | 85 | 34 | -1 | 50 | 62 | 50 | 59 | 61 | 50 |
| Volumetric media | 60 | 69 | 76 | -1 | 62 | 61 | 62 | 55 | 80 | 58 |
| Hard surfaces | 86 | 62 | 75 | -1 | 71 | 50 | 71 | 75 | 62 | 75 |
| Insects | 50 | 50 | 50 | -1 | 50 | 58 | 35 | 58 | 50 | 50 |
| Transmission and refraction | 71 | 62 | 80 | -1 | 76 | 75 | -1 | 75 | 62 | -1 |
| Subsurface scattering | 50 | 50 | 50 | -1 | 50 | 78 | 50 | 50 | 50 | 50 |
| Fungi | 50 | 50 | 50 | -1 | 45 | 34 | 50 | 50 | 50 | 29 |
| Reflection and specular | 74 | -1 | 62 | -1 | 71 | 67 | 61 | 77 | 60 | 79 |
| Plants | 60 | 50 | 61 | -1 | 61 | 49 | 50 | 50 | 69 | 50 |
| Complex natural structures | 60 | 50 | 50 | -1 | 35 | 60 | 50 | 50 | 50 | 50 |

## Findings

The nine graded insect surfaces received macro anchors of 35, 35, 35, 50, 50, 20, 50, 35 and 35 in trial order. The mantis in 19 had sparse spots over waxy plates. The wasp in 27 showed rows of punched dots. In 23 a repeated polygon pattern covered both sides of a broken shell. These are examples of v3 recognizing conspicuously synthetic underlying surfaces. Different draws and reviewers prevent attribution of score changes to the rubric alone.

Close-up draft inspection in 21 left a pompom with stiff shafts. The continuous geometric fields in 24 did not prevent a subject interpretation failure. A separate material analysis in 26 left angular cuts and regular marks. Nine plans in 27 used packed procedural maps, but repeated grids were visible across distinct regions.

Blind selectors returned empty rankings in 20 (position 4), 25 (5) and 28 (4). Trial 22 overwrote the planner and test module with runtime code during editing. All ten positions failed before generation. The files were restored and subsequent launches required passing construction tests. No failed position was redrawn.

## Experiments and local evidence

Under `artifacts/blender-generalization/`, each `trial-NN/draw.json` gives the original draw, `trial-NN/PPP/source.blend` holds a successful export and each batch directory contains the locked `results.json`. Rejected edits are local patches in `artifacts/v3-NN.patch`. The pre-existing sampler and pool edits stayed outside the commits. Exact draws are recorded and the pool digest differs from a clean checkout.

| Trial | Batch | Hypothesis |
|---|---|---|
| 19 | `batch-i2jke181` | Measure the previous winner with independent surface judgment under v3. |
| 20 | `batch-jsmkeqyg` | Layer independent physical markings with correlated pigment, relief and roughness. |
| 21 | `batch-bm5n8iag` | Inspect exposed draft surfaces from two additional close cameras before revising. |
| 22 | `batch-bck6aho_` | Attempt transported fiber bundles. Planner overwritten by runtime during editing, failed before generation. |
| 23 | `batch-xaabjone` | Combine layered surface marks with native filament bundles around transported frames. |
| 24 | `batch-jkh2ny5z` | Bind multiscale geometry and fine feature placement to continuous seeded spatial fields. |
| 25 | `batch-7h0adb_w` | Interpret three full views and a grazing close-up with extended planning and explicit identity checks. |
| 26 | `batch-8d5dazir` | Analyze region-specific construction, real scales and material interfaces before programming geometry. |
| 27 | `batch-6asybezb` | Bake job-authored pigment, roughness and height functions to packed metric surface maps. |
| 28 | `batch-tssxp2rr` | Fresh confirmation of trial 19 at f40db20, identical generator digest. |

## Run and verify

Use Linux with Blender and the configured local endpoint at `http://localhost:8317/v1`. The study used Blender 5.3.1 and an RTX 3090. Stackroom installs its isolated client and QuickJS on demand. From the repository root run

```sh
cd bokehforge
uv sync --frozen
STACKROOM_TEST_BLENDER=/snap/blender/current/blender uv run --frozen pytest
uv run --frozen bokehforge review
```

Choose Generate → Asset type → Blender object and enter a recorded prompt and seed. Remote generation can vary. For a new draw run `research/experiments/blender-assets/review.py` from the repository root and follow the [v3 protocol](../../../../../bokehforge/docs/research/synth-blender-asset-grading.md). Keep locked batches separate.

All ten trial 19 exports appended to empty Blender scenes with depth of field off. The insect also rendered in Stackroom's Cycles worker. The live Blender test suite passed with 459 tests and 9 skips. All 20 standalone grader and draw tests passed. Offline checks verified all ten generator digests, draw receipts, grade vectors, available export hashes and complete aggregates.
