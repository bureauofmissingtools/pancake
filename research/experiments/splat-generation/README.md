# Stackroom splat model setup

The first click on **Generate** queues the prompt and prepares the missing
runtime and model files. Follow the setup stages in the job list or open its
log for details. After setup, the queued prompt runs automatically. Later jobs
reuse the installed files and compiled CUDA extension.

Use a Linux x86-64 host with a CUDA-capable NVIDIA GPU, a working NVIDIA driver,
a C++ compiler and Git. Initial setup needs internet access and disk space
for the models. Stackroom uses the host's uv or downloads a verified local copy.
It installs the pinned Python 3.11.9 environment with
PyTorch 2.6.0 and CUDA 12.4 runtime libraries. When gsplat needs compiling,
Stackroom installs the CUDA 12.5.1 build components locally. Set `CUDA_HOME`
to use an existing toolkit.

Hugging Face Hub manages TripoSplat and Marigold weights in its normal cache
(typically `~/.cache/huggingface/hub`). Worktrees and other applications
using the same cache can reuse the pinned revisions. Stackroom respects
`HF_HOME` and `HF_HUB_CACHE`. Setup checks for the required files locally
before requesting a download. Inference reads the cached snapshots offline.

Stackroom keeps inference code, Python environments and CUDA tools under
`models/` in the splat store. Use `--splat-model-archive` to relocate these
runtime files or reuse an existing installation. The Hub cache is independent
of that option. Use `--splat-model-python` for a CUDA Python environment
with the pinned packages installed.

To prepare an archive ahead of time, run from the repository root:

```sh
archive=/path/to/splat-models
uv run --project bokehforge --frozen python research/experiments/splat-generation/prepare_models.py "$archive"
uv run --project bokehforge --frozen bokehforge review --splat-model-archive "$archive"
```

The image client runs in its own Python environment. Configure the
[Images API endpoint](../../../bokehforge/docs/review.md#view-and-generate-gaussian-splats)
in **Generate splats → Advanced settings**. The batch runner uses the host's
`OPENAI_BASE_URL` or the same localhost default. The endpoint must support
one high-quality 2048 × 2048 image generation and eight two-image edits
per prompt. It receives the prompt and images, and may incur usage fees.

TripoSplat infers a Gaussian scaffold from the studio image. The worker
renders eight pose guides, registers the edits to those guides and fits
geometry and pigment with Marigold surface normals. It models directional
radiance over 96 directions. The trial 22 finish uses each Gaussian's visibility
and the registered edits to separate fixed color from moving reflections.
Glass uses a transmission and absorption pass. Glossy, metallic and clear
materials retain degree-four harmonics. Other materials get up to 235,000
additional surface samples per view with degree-three harmonics. The worker
writes a standalone metric PLY with Z up, retaining the full fitted field.
The reconstruction uses the seed. The image service can return different
images on repeated requests. The receipt records the generated image
hashes, model revisions, effective settings and PLY digest.

The pinned TripoSplat inference code and model weights use the MIT license.
[Upstream license](https://github.com/VAST-AI-Research/TripoSplat/blob/d8db9e018b413dd9c4a9fe22463781bf98e8e68d/LICENSE).

## Generator selection

The [macro reconstruction experiment](macro_lab/README.md) compares local
image generators, multi-view texture fitting and directional lighting on
a separate [fixed set of ten cases](macro_lab/results.md). Stackroom uses Chisel,
the highest weighted score on that set.

## Reproduce the ten-case macro benchmark

From the repository root, run the installed generator once on each fixed prompt
and seed. Use a new output directory for each trial.

```sh
uv run --project bokehforge --frozen python research/experiments/splat-generation/macro_batch.py \
  --store /path/to/stackroom-splat-store artifacts/macro-trial
```

The audit checks each PLY against its recorded prompt, seed, output hash,
Gaussian count, and at least degree-two color coefficients before grading.

```sh
uv run --project bokehforge --frozen python research/experiments/splat-generation/audit_macro_batch.py artifacts/macro-trial
```

Each numbered directory contains one standalone `source.ply`, its receipt,
and the calibrated review cameras. The runner stops on a generation failure.
Give an independent grader the [asset rubric](../../../bokehforge/docs/research/synth-asset-grading.md)
and ten PLY paths in numeric order, each paired with its original prompt
from [the fixed cases](macro-cases.json). Keep trial names out of the paths.
Use [review_batch.py](review_batch.py) from the repository root with a JSON
array of `path` and original `prompt` pairs. The
[asset protocol](../../../bokehforge/docs/research/synth-asset-grading.md#prepare-the-review)
documents preparation, per-asset inspection, submission and finalization.

V17 starts with the 64-direction contact sheet, three native views, four
native detail crops and four motion sheets. Resolve diagnostic requests
before locking each assessment. Preserve the full spiral, lossless views
and macro sweeps for escalation. Only after all locks does the helper
use blind trials that can change a rounded grade. Use `--exhaustive`
for explicit full-inspection and blind-statistics studies, and
`--reuse-only` for comparisons with saved trials. Reassess older assets
with fresh v17 technical judgments before comparing methods. Keep
historical results labeled by version and run calibration separately.

Return ten final integers in input order. Take their minimum only if
all ten are complete.

For `-1` due to missing technical evidence, obtain that evidence and submit
the same PLY again. Never repeat a failed blind trial. An incomplete
measurement cannot replace the installed generator.

[Fixed prompts and seeds](macro-cases.json) · [Asset grading rubric](../../../bokehforge/docs/research/synth-asset-grading.md) · [Measured results](macro-results.md)
