# Stackroom Blender study · 2026-12-15-v2

**Selected trial 05** at `86e93b9` scored **58 minimum**, 65.28 weighted and 68.4 mean. The unmodified baseline at `1b0843d` scored **11 minimum**, 27.52 weighted and 34.6 mean.

The study ended at trial 18 by request, after 17 of 40 post-baseline slots. Sixteen batches were complete. No fresh confirmation was run. No batch achieved ten 100s. The draws differed across batches, and subjects could recur. They cannot establish a paired improvement or performance on unseen families.

## Selected workflow

The first image request produces four complementary views of one assembly. The planner converts them and the prompt into a job-specific mathematical description. An isolated interpreter generates arrays of vertices, faces, filament radii and material properties. A first pass in Blender renders four views of the draft in memory. The planner can correct local geometry before export. The checked geometry and generated optical fields are packed into a single Blender collection with metric units. The destination scene controls the camera, depth of field and lights.

The images can disagree. The corrections check a limited set of views and do not enforce watertightness, contact or collision-free assembly. The chosen method does not perform a calibrated inverse-lighting solve. The model can assign inaccurate dimensions or materials, and individual plans can fail validation. Only use a trusted endpoint. The generated mathematics runs on the host inside a time- and memory-limited QuickJS interpreter with no host callbacks. The exported file contains no script.

## Grades in draw order

The selection rule maximizes the lowest of ten grades, then 0.7 × mean + 0.3 × minimum. Rows containing −1 have no aggregate. The commit column identifies the record. Only new bests include candidate code. A tied minimum lists the earliest position. Each linked record includes the base revision, generator digest, draw seed, pool hash, prompts, seeds, evidence and local artifact paths.

| Trial | Minimum | Weighted | Mean | Grades 1–10 | Weakest or failed | Record commit |
|---|---:|---:|---:|---|---|---|
| [01](01.json) | 11 | 27.52 | 34.6 | 31, 50, 50, 35, 21, 23, 25, 50, 11, 50 | Fibers (9) | `7581e71` |
| [02](02.json) | 35 | 50.54 | 57.2 | 62, 50, 50, 35, 61, 50, 59, 67, 76, 62 | Fungi (4) | `5cde8fd` |
| [03](03.json) | 57 | 62.18 | 64.4 | 62, 62, 57, 75, 60, 60, 66, 71, 61, 70 | Insects (3) | `7738846` |
| [04](04.json) | 23 | 49.25 | 60.5 | 78, 71, 58, 53, 67, 69, 61, 61, 23, 64 | Media (9) | `27725d9` |
| [05](05.json) | 58 | 65.28 | 68.4 | 89, 71, 58, 73, 78, 75, 60, 60, 60, 60 | Plants (3) | `86e93b9` |
| [06](06.json) | 31 | 52.21 | 61.3 | 67, 75, 50, 31, 50, 64, 78, 78, 50, 70 | Media (4) | `3e534ce` |
| [07](07.json) | 53 | 62.66 | 66.8 | 74, 57, 53, 75, 59, 57, 71, 79, 59, 84 | Fungi (3) | `7e51536` |
| [08](08.json) | — | — | — | 59, 70, 65, 58, 76, 60, 76, 59, 73, -1 | Fibers (10) | `ecddeaa` |
| [09](09.json) | 42 | 55.86 | 61.8 | 61, 42, 61, 60, 70, 76, 79, 59, 50, 60 | Fungi (2) | `a39215c` |
| [10](10.json) | 43 | 53.64 | 58.2 | 71, 64, 60, 60, 57, 50, 58, 58, 43, 61 | Fungi (9) | `6d3f4d5` |
| [11](11.json) | 35 | 49.98 | 56.4 | 50, 54, 64, 50, 59, 71, 59, 62, 60, 35 | Plants (10) | `c91cd96` |
| [12](12.json) | 50 | 60.22 | 64.6 | 75, 67, 76, 58, 65, 61, 50, 74, 59, 61 | Media (7) | `56a2a6a` |
| [13](13.json) | — | — | — | 71, 58, 61, 61, 60, 64, 60, 65, 67, -1 | Reflection (10) | `778e617` |
| [14](14.json) | 50 | 62.39 | 67.7 | 69, 71, 71, 70, 85, 79, 50, 50, 61, 71 | Natural structures (7) | `3c576aa` |
| [15](15.json) | 30 | 52.68 | 62.4 | 30, 52, 74, 89, 60, 60, 59, 60, 71, 69 | Hard surfaces (1) | `681cd23` |
| [16](16.json) | 50 | 57.35 | 60.5 | 50, 59, 67, 53, 60, 61, 61, 75, 60, 59 | Media (1) | `621bf06` |
| [17](17.json) | 27 | 43.45 | 50.5 | 67, 33, 59, 71, 50, 59, 29, 50, 60, 27 | Media (10) | `fd9474e` |
| [18](18.json) | 50 | 56.72 | 59.6 | 62, 53, 62, 58, 50, 58, 58, 70, 57, 68 | Fungi (5) | `c0757c2` |

## Grade by archetype and trial

| Archetype | 01 | 02 | 03 | 04 | 05 | 06 | 07 | 08 | 09 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Natural structures | 50 | 61 | 66 | 67 | 60 | 50 | 57 | 58 | 60 |
| Fibers | 11 | 67 | 62 | 53 | 60 | 70 | 84 | -1 | 61 |
| Fungi | 50 | 35 | 60 | 61 | 60 | 50 | 53 | 60 | 42 |
| Hard surfaces | 25 | 62 | 71 | 78 | 71 | 67 | 74 | 76 | 70 |
| Insects | 21 | 50 | 57 | 58 | 60 | 50 | 59 | 59 | 60 |
| Plants | 35 | 59 | 60 | 64 | 58 | 75 | 59 | 59 | 61 |
| Reflection | 50 | 50 | 62 | 71 | 89 | 78 | 71 | 70 | 76 |
| Subsurface | 50 | 50 | 61 | 61 | 73 | 64 | 57 | 76 | 59 |
| Transmission | 23 | 62 | 70 | 69 | 75 | 78 | 79 | 65 | 79 |
| Media | 31 | 76 | 75 | 23 | 78 | 31 | 75 | 73 | 50 |

| Archetype | 10 | 11 | 12 | 13 | 14 | 15 | 16 | 17 | 18 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Natural structures | 61 | 50 | 65 | 58 | 50 | 59 | 59 | 60 | 53 |
| Fibers | 58 | 54 | 61 | 61 | 71 | 71 | 61 | 59 | 58 |
| Fungi | 43 | 59 | 59 | 60 | 70 | 60 | 61 | 50 | 50 |
| Hard surfaces | 60 | 71 | 76 | 67 | 71 | 30 | 67 | 67 | 70 |
| Insects | 58 | 50 | 61 | 61 | 50 | 60 | 59 | 59 | 58 |
| Plants | 64 | 35 | 58 | 65 | 61 | 60 | 60 | 50 | 57 |
| Reflection | 57 | 62 | 74 | -1 | 79 | 74 | 60 | 33 | 62 |
| Subsurface | 60 | 60 | 67 | 64 | 71 | 52 | 75 | 29 | 58 |
| Transmission | 71 | 64 | 75 | 71 | 85 | 69 | 53 | 71 | 68 |
| Media | 50 | 59 | 50 | 60 | 69 | 89 | 50 | 27 | 62 |

## Evidence and limitations

The baseline fused slender features into a continuous shell. The poorest example lacked visible wool strands. In later trials, anatomical interfaces, overly regular spacing, faceted contours and coarse wear repeatedly limited macro realism. A pale suspension in glass looked black in trials 06 and 17. Trial 04 rendered a plume as opaque sheets. A complete set of views does not guarantee correct hidden construction or faithful optical behavior.

In trial 18 the weakest asset scored 50. A fractured end looked like an accordion of parallel fins in view 035 and macro B. Fine fibers were missing and some luminous strands ended in midair. Trial 10 offered a new signed-distance tool, but none of the generated plans used it, so those scores do not isolate its effect.

The selected batch had the following limitations. The evidence comes from the locked v2 report.

- **Plants · 58** — B at 0° shows overlapping leaf tips piercing neighboring lobes and overly regular sawtooth edges.
- **Fibers · 60** — B at +10° to +20° shows overlapping yarn ends with faceted cross sections and flat caps dotted with stiff stubs.
- **Insects · 60** — B at 0° shows sharply pyramidal eye facets, flat angular bristles and a bead-like leg joint.
- **Fungi · 60** — C from −20° to +20° shows smooth, corrugated tube walls beneath featureless cut flesh.
- **Natural structures · 60** — A and D at 0° show clusters of black triangles and jagged patches even in the raw centers.
- **Hard surfaces · 71** — B and D at 0° show flat angular dust flecks, stretched into streaks along pin faces even in the raw images.
- **Subsurface · 73** — B at −20° shows polygonal edges around the socket.
- **Transmission · 75** — B at 0° relit shows a small, conspicuously squared tubular bubble at upper right.
- **Media · 78** — B at 0° resolves individual grains with slightly blocky outlines under the moving glare.
- **Reflection · 89** — C at 0° shows slightly angular crown shoulders. B and D resolve fine but very even stippling beside brushed edges.

### Protocol notes

- Trial 01 used the original generator before any edits. Its reviewer disclosed listing the neutral directory and reading the beginning of the index before opening the rubric. The reviewer reported no access to previous scores or generator information. The locked results stand.
- Trials 01–02 used pool digest prefix `c09df250`. Concurrent sampler and pool edits appeared at trial 03. Trials 03–18 used digest prefix `c3afa6fc`. The study retained the existing draws and did not edit or commit the sampler, pool, reviewer or grading rubric. Trial 03 resumed its original draw twice. Check the pool digest in each receipt before comparing results.
- Trial 08, position 10 — Blind trial failed or timed out. Do not resubmit. The isolated selector reported that seven images were discarded by the viewer. No ranking or retry.
- Trial 13, position 10 — Expected exactly ten ranked pairs. The isolated selector returned an empty array.
- All measured renders used the unmodified v2 review command with depth of field disabled. Each batch had one fresh reviewer. Selector failures were preserved. No incomplete batch was averaged.

## Reproduction and local outputs

Use a Linux host with Blender installed. The study used Blender 5.3.1 with an RTX 3090. Stackroom discovers the Linux Snap install and accepts a `BLENDER` override. The default server root resolves to `http://localhost:8317/v1`. The selected path uses `gpt-image-2.6` and `gpt-6.3-astra` with tools disabled. The first generation queues setup of the isolated OpenAI client and `quickjs-ng==0.18.0.2`. A seed does not make remote generations byte-reproducible.

From the repository root, use the selected commit in a clean checkout.

```sh
cd bokehforge
uv sync --frozen
STACKROOM_TEST_BLENDER=/snap/blender/current/blender uv run --frozen pytest
uv run --frozen bokehforge review
```

In **Generate → Asset type → Blender object**, enter the prompt and seed. Use **Save .blend** and append the collection into a factory scene. For a separate future study, `research/experiments/blender-assets/review.py` from the repository root consumes a fresh draw. Do not run it to regrade a locked position. See the [v2 protocol](../../../../../bokehforge/docs/research/synth-blender-asset-grading.md).

All paths below are relative to the repository root. Generated assets, review packets, logs and patches of discarded changes are local and ignored by Git.

- The selected generator digest is `418c1285fe254d9df31f6d71ad1b364e4d84874a0d1110ad3ef0663c75849088`. Its ten source files are in `artifacts/blender-generalization/trial-05/NNN/source.blend`, numbered 001 to 010. Their sizes range from 1.1 to 17.2 MiB.
- The three unscored pilots used different off-pool prompts in the production path. Direct construction resolved 14,364 individual strands. A denser implicit reconstruction still showed blocked recesses. Four generated views guided a hollow form with separate transparent, opaque and metallic parts. The third pilot resumed its saved plan after interruption. Each pilot has a clean Cycles check in `artifacts/pilots/N/check.png`.
- The batch directory for every trial is recorded in the corresponding JSON. Each `artifacts/blender-generalization/trial-NN` contains the draw and completion receipts. `artifacts/blender-v2-NN.log` is the run log. Rejected code is available locally as `artifacts/v2-NN.patch` against the recorded base commit.
- The verification checks compare SHA-256 digests of packed files, reconstruct each generator digest from Git and local patches, and check every ordered grade and aggregate against its saved report. All ten selected collections loaded individually with auto-execution off. Stackroom returned matching file hashes for all ten exports. The viewer rendered position 1 with OptiX and depth of field disabled. See `artifacts/trial-05-append.json` and `artifacts/verification/05/check.png`.

The selected revision passed 459 BokehForge tests including live Blender, viewer and CUDA checks. Nine tests were skipped on this Linux host, covering Apple-only backends and opt-in Spark conversion. The full log is in `artifacts/v2-tests-selected.log`.

## Batch index

Each batch path below is under `artifacts/blender-generalization/` and contains `review.json`, `results.json`, technical locks and evidence.

| Trial | Batch directory | Experiment |
|---|---|---|
| 01 | `batch-b6jvf_ab` | Measure the unmodified Stackroom Blender generator under v2. |
| 02 | `batch-olkv63ex` | Use cross-view geometry planning, native fibers and separate optical interfaces to preserve fine topology. |
| 03 | `batch-5cv9vzm2` | Inspect in-memory Cycles proofs to correct placement, contacts and silhouette conflicts before export. |
| 04 | `batch-9aicbrgq` | Interpolate intrinsic color over surfaces and refine swept paths to reduce polygonal wear and joint artifacts. |
| 05 | `batch-_i5csh4o` | Model heterogeneous optical depth with packed slice textures, scattering and absorption, and support true emission on luminous parts. |
| 06 | `batch-f3v9c9rg` | Obtain intrinsic surface observations in a job-local atlas and use normalized bands for triplanar pigment, bump and roughness. |
| 07 | `batch-jj6d3pfm` | Estimate direct light transmission across clear interfaces |
| 08 | `batch-46966tug` | Refine curvature with protected edge creases and match viewport and render detail |
| 09 | `batch-qslzpznd` | Use native anisotropic strand scattering and contact-aware growth |
| 10 | `batch-30xuijdu` | Add signed-distance surfaces for flowing joins and erosion |
| 11 | `batch-s7_e_2ak` | Resolve physical identity and build constraints before acquiring observations |
| 12 | `batch-5ugxnnk7` | Feed measured bounds and nearest material contacts into the correction pass |
| 13 | `batch-ehs6b68o` | Increase construction reasoning and sample broad faces without polar pinching |
| 14 | `batch-_qohripk` | Use direct physical planning from the prompt and seed with Cycles inspection |
| 15 | `batch-n50kf7nx` | Model direct and diffuse transmission, irregular films and correlated porous relief |
| 16 | `batch-ufetr675` | Correct missing mechanical and anatomical interfaces with a whole-plan revision |
| 17 | `batch-7vp_a0xu` | Support spatially varying radiance inside participating media |
| 18 | `batch-0argnthe` | Distribute optical extinction between native particles and a continuous volume with direct transmission |
