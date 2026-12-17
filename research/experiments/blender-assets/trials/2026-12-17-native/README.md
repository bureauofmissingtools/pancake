# Stackroom Blender objects · Native studio

**Keep trial 33 at `d612780`.** Minimum **50**, weighted **61.90**, mean **67.0**. The [earlier v3 winner](../2026-12-15-v3/19.json) scored 50, 57.77 and 61.1 respectively. The minimum stayed flat. The best observed weighted score rose by 4.13 and mean by 5.9. Draws, seeds and reviewers varied. Selecting the best of several batches also favors lucky draws. These differences do not establish a paired effect or predict unseen families.

The stop request ended the run at 35 after seven of ten planned draws. Six batches were complete. There was no fresh confirmation and no batch of ten 100s. All used the [same v3 rubric](../../../../../bokehforge/docs/research/synth-blender-asset-grading.md), independent grading per batch, isolated blind comparisons where required and depth of field off.

## Draw order

Rank complete trials by minimum, then 0.7 × mean + 0.3 × minimum. Retain the earlier revision on exact ties. A −1 leaves the entire batch unscored. Record links include the parent revision, generator and pool hashes, prompt, seed, draw receipt, evidence and log paths. “Best” in a record refers to this native run at that point.

| Trial | Minimum | Weighted | Mean | Grades 1–10 | Record commit | Result |
|---|---:|---:|---:|---|---|---|
| [29](29.json) | 35 | 52.01 | 59.3 | 35, 62, 75, 50, 50, 67, 61, 62, 62, 69 | `077d078` | best |
| [30](30.json) | 49 | 56.91 | 60.3 | 49, 50, 50, 50, 50, 74, 61, 80, 77, 62 | `e75a7bb` | best |
| [31](31.json) | 50 | 59.10 | 63.0 | 60, 72, 61, 59, 71, 59, 50, 58, 71, 69 | `7835dea` | best |
| [32](32.json) | — | — | — | 72, 61, 50, 77, 68, -1, 76, 61, 50, -1 | `f5880c8` | incomplete |
| [33](33.json) | 50 | 61.90 | 67.0 | 69, 77, 70, 71, 61, 72, 50, 61, 78, 61 | `d612780` | best |
| [34](34.json) | 50 | 61.90 | 67.0 | 71, 62, 61, 72, 60, 61, 68, 50, 89, 76 | `e7aaaee` | tie |
| [35](35.json) | 35 | 54.32 | 62.6 | 85, 50, 61, 62, 66, 51, 35, 79, 60, 77 | `c327a6a` | regression |

## Grades by archetype

| Archetype | 29 | 30 | 31 | 32 | 33 | 34 | 35 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Plants | 35 | 49 | 58 | 61 | 69 | 68 | 61 |
| Hard surfaces | 62 | 77 | 71 | 77 | 78 | 72 | 35 |
| Volumetric media | 75 | 50 | 59 | 61 | 77 | 60 | 79 |
| Fibers and textiles | 50 | 62 | 50 | -1 | 50 | 62 | 62 |
| Subsurface scattering | 50 | 50 | 71 | 72 | 70 | 89 | 77 |
| Transmission and refraction | 67 | 80 | 72 | 76 | 71 | 71 | 66 |
| Complex natural structures | 61 | 50 | 60 | -1 | 61 | 61 | 51 |
| Reflection and specular | 62 | 74 | 61 | 50 | 72 | 76 | 85 |
| Insects | 62 | 61 | 59 | 68 | 61 | 61 | 60 |
| Fungi | 69 | 50 | 69 | 50 | 61 | 50 | 50 |

## What changed in close-ups

Among positions with a final grade, macro detail scored 35 or below in 14 of 68 (21%) here, compared with 41 of 87 (47%) in trials 19–28. This counts individual observations, including valid positions in incomplete trials. Failed positions contribute nothing to either count. Insect macro marks in draw order were **65, 50, 50, 75, 50, 50, 65**, versus 35, 35, 35, 50, 50, 20, 50, 35, 35 previously. Reviewers described visible cuticle pits and mottling more often in the new insect examples. Visually wrong texture and simplified construction still keep the floor low.

The ladybird in 29 had visible pits but peg-like intersections at the hinges. The firefly in 32 showed cuticle texture alongside regular eye facets and straight bristles. The stag beetle in 33 had fine pits arranged like wood grain, simplified leg joints and a detached fringe. Higher frequency detail can make incorrect structure more obvious. On cloth, flyaways survived on top of fused bundles. Improving strand count alone left the underlying paths and crossings unresolved.

## Production changes and weakest evidence

The native baseline (`d081f5c`) replaced QuickJS with job-local Python in background Blender. Each script sees only its own inputs in a fresh sandbox. A separate Blender process evaluates and inspects the scene. Four aligned, geometry-guided observations supply surface variation where correspondence is credible. Their brightness residual is a proxy for relief and roughness. It can mix lighting with actual pigment or geometry. The generator can build real contours and native strands, displace suitable meshes, and revise the same asset from Cycles close-ups before and after fitting.

All 69 completed exports recorded a revision. The 49 from trial 31 onward also recorded a second editing pass after surface transfer. At the end of transfer, 61 had at least one mapped material and 61 had displaced vertices. The generator used vertex storage for 13 assets. These counters show adoption. They cannot measure visual correctness or guarantee every field survived the final edit.

| Trial | Change | Weakest evidence or interruption | Local batch |
|---|---|---|---|
| 29 | Native sandboxed Blender Python, direct scene revision and registered multiview relief. | 35 · The flytrap had separated gland fields, smeared mottling and a square-ended petiole. | `batch-rj5200lu` |
| 30 | Preserve world coordinates through revision and check physical attachments before grounding. | 49 · A blunt tube penetrated the petunia. Leaf veins looked stamped. | `batch-32d2niu4` |
| 31 | Inspect transferred fields under rotated illumination and execute a second local Python revision. | 50 · A knitted sock had blunt yarn ends and angular twists below the flyaways. | `batch-n2k2m79q` |
| 32 | Carry fine paths through bends and build exposed fiber bundles from native curves at measured scale. | −1 · Positions 6 and 10 failed independently. See below. | `batch-v21f6gug` |
| 33 | Bake dense surface fields per vertex for large meshes to preserve detail within the isolated memory budget. | 50 · Glowing rods crossed fused black yarn bundles in a rigid grid. | `batch-es0q6c4i` |
| 34 | Resolve continuous load-bearing paths and check crossings, fiber packing and measured extents. | 50 · Threads ended abruptly over melted-looking split hardwood. | `batch-oag1n_ju` |
| 35 | Preserve registered local chromatic variation separately from brightness, relief and polish. | 35 · Both jaws of the binder clip sat on the same face of the paper. It could not grip the fold. | `batch-vw1_0pya` |

Trial 32 position 6 hit the sandbox memory limit during a post-transfer proof of a roughly 4.1 million vertex ember. The systemd scope reported an OOM kill. The recorded last log line was a filesystem warning. Position 10 received an empty blind ranking. Both failures stand. Trial 33 moved fields above four million mesh corners to vertex storage, reducing allocation pressure at the cost of dependence on mesh resolution. A separate dense grid test displaced 3,958,086 vertices and rendered within the limit. The failed draw was never retried.

Trial 34 tied 33 on a different draw, using a different generator. Trial 35 produced fine pores on the mantis, but glossy, cone-like spines still looked attached as separate pieces. Its lowest grade came from an impossible contact. The score alone says little about the effect of changing color transfer. We retained 33 and removed both later candidate changes.

## Development, verification and reproduction

Unscored fixed controls in [development.py](../../development.py) used a beetle, bread and glass, with a knotted cord added during fiber work. The baseline and native runs used matching prompts and seeds. Native transfer displaced 711,914 vertices on the shell and 452,357 on the bread, and left the clear control undisplaced. The cord pilot exposed a 95 mm extent for a requested 32 mm. Its follow-up reached 32 mm with 35,217 native strands. Pilot outputs stayed separate under `artifacts/studio/` and never entered measured jobs.

The audit checked the seven generator digests against the recorded revisions and local candidate patches, verified the ordered draws and grades, recomputed the scores and checked the exported file hashes. All ten trial 33 collections appended into separate factory scenes in Cycles with automatic execution and depth of field disabled. A separate Stackroom render of the stag beetle exercised the viewer. See `artifacts/trial-33-append.json` and `artifacts/blender-generalization/trial-33/010/check.png`.

Follow the [host and endpoint requirements](../../../../../bokehforge/docs/review.md) for Blender object generation. The tested host used Linux x86-64, standalone Blender 5.3, Bubblewrap, libseccomp, prlimit and systemd user scopes. Stackroom installs the isolated API client on demand and defaults to `http://localhost:8317/v1`. Generation needs a compatible image generation, edit and Responses service. New jobs can incur charges.

From the checkout with the selected generator, launch Stackroom and choose **Generate → Asset type → Blender object**. Enter the prompt and seed from a record, then use **Save .blend**. Model responses may vary even with identical inputs.

```sh
cd bokehforge
uv sync --frozen
uv run --frozen bokehforge review
```

From the repository root, use a fresh label for unscored checks. Run the second command only to start a new measured draw or resume the identical interrupted revision.

```sh
research/experiments/blender-assets/development.py native-check shell crumb optics thread
research/experiments/blender-assets/review.py
```

Local evidence lives under `artifacts/blender-generalization/`. Use `trial-NN/draw.json`, `trial-NN/PPP/source.blend` and `trial-NN/PPP/generation.json` for three-digit position PPP. The batch directory in the table holds `review.json`, locked `results.json` and the packet images. Logs are in `artifacts/blender-native-NN.log`. Rejected candidate diffs are local at `artifacts/native-NN.patch`. Only records are committed for rejected revisions. The pool and sampler had local changes before this run. Check the pool digest in each receipt before comparing runs.

## Test results

With `STACKROOM_TEST_BLENDER=/snap/blender/current/blender uv run --frozen pytest` in `bokehforge/`, 459 tests passed, nine skipped and two initially ran out of GPU memory during concurrent GPU work. Both the live Cycles viewer and CUDA lightness test passed on an isolated rerun with the same code. All 20 experiment tests passed. See `artifacts/studio/selected-tests.log` and `artifacts/studio/rerun.log`.
