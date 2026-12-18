# Stackroom

Stackroom is BokehForge’s local app for comparing and rating focus stacks. Launch it from the repository root and open one of the HTTP URLs it prints.

```sh
uv run --project bokehforge --frozen bokehforge review
```

Stackroom uses attention-weighted scores by default. The standard install includes the Inspection runtime. Stackroom downloads missing [model files](benchmark.md#install-the-inspection-models) on first use. Start Stackroom with `--no-attention` for the unweighted score.

## Reload during development

From a checkout, run `uv run --project bokehforge --frozen bokehforge review --reload`. Changes to browser assets refresh open tabs. Python edits restart the server at the same address after any active evaluation or download finishes, then connected tabs refresh. The URL restores the current view, and pending rating edits resume from the browser's session storage.

For edits to the TypeScript URL state, first run `npm --prefix bokehforge/web ci`. Stackroom runs the existing frontend build on changes and refreshes when it succeeds. Build errors appear in the terminal.

The server listens on all IPv4 interfaces by default. From another device, open `http://<hostname>:8765` using any DNS name or IP address that reaches the server. For an HTTPS reverse proxy such as Tailscale Funnel, preserve the public `Host` header and forward WebSocket upgrades. The browser's origin must match the public hostname and port.

**Stackroom has no sign-in.** Anyone who can reach it can view data, change ratings, start jobs and incur image generation charges. Use a trusted network or require authentication at the proxy. Use `--host 127.0.0.1` to limit direct connections to the local machine. A public proxy on that machine can still forward traffic.

Stackroom uses the [shared data directory](data.md#download-verified-originals) used by the BokehForge CLI and Python library. Set `BOKEHFORGE_DATA_ROOT` across worktrees or pass `--root /path/to/datasets` for this server. By default, Stackroom indexes the configured datasets that are available locally. Use `--config` for a different source configuration, repeat `--dataset` to select specific configured datasets, or pass `--lock` for a pinned source snapshot.

After [rendering stacks with Bokehforge Synth](data.md#generate-with-bokehforge-synth), select **Bokehforge Synth (synth)** in **Scenes** or launch Stackroom with `bokehforge review --dataset synth`.

When configured data is missing, select **Download dataset** in Stackroom. The meter shows bytes received and estimated time remaining once there is enough transfer history. You can browse and rate existing scenes during the download. As each dataset is verified and indexed, its scenes appear automatically. Stackroom receives catalog, transfer, and stacking updates over its WebSocket connection. When the browser reconnects, it receives the current state. Downloads continue while the browser is closed. Retrying resumes partial files when the provider supports byte ranges. See the [dataset guide](data.md) for manual downloads and local logs.

Open **Scenes** in the command bar to scroll through scene previews and filter by dataset. Select a scene, enter a scene number, or press Up and Down to switch scenes. Scroll the filmstrip horizontally or press Left and Right to scrub the source frames in focus order.

Stackroom saves a verified scene index after opening a dataset. On later launches it reuses the index while the source files, dataset configuration, and loader match. You can browse indexed scenes while Stackroom verifies new or changed datasets. Checksum progress shows bytes read from the current file, and archive inspection and indexing show counts as they advance.

Choose an **Evaluation** in the scene bar below the command bar, then select an output in the sidebar. The left pane follows your selection in **Sources**. Hover over a source or reference thumbnail to preview it in the left pane, or hover over a ready stacker button to preview its output in the right pane. Move away to return to the selected images. The available reference comes first, followed by the input frames. Use Left and Right to move through the strip. Hold the period key (`.`) to view the reference in the right pane, then release it to return to the stacker output. The scene bar indicates when ground truth is unavailable.

Use the diagonal-arrow button in either image header to collapse the viewer into a vertical strip with its caption. Select the button again to expand it.

Click any comparison image or the expand control on a thumbnail to open it in the zoomable lightbox. Scroll the lightbox strip to browse the source frames, ready outputs from the selected evaluation, and any references. Hover over a thumbnail to preview it and move away to return to the selected image. Click or tap a thumbnail to select it, or use Left and Right to wrap through the strip. Zoom and pan stay fixed as you browse. Select **Swipe reference** and drag the divider to compare the image with its reference, or hold the period key (`.`) to see the reference across the whole view. You can pan while holding the key and the image resumes at the same position when you release it.

Use the rating section beneath the stacker output image to grade an output from 1 to 5, with 5 best, and add an optional comment. Press **1** through **5** in the workspace to grade the active output. Stackroom saves both automatically, including comments entered before a grade. The status shows when the server confirms the save. Pending edits resume when the connection returns. If a save fails, the edit stays in the form and **Retry save** appears. **Export ratings** downloads saved grades and comments for every run as CSV, with a blank grade for comments saved on their own.

Use **Appearance** to set the accent. Stackroom remembers it in your browser and adjusts dark colors for contrast. **Reset accent** restores white.

For scenes with one supported RGB ground-truth image, each ready output shows the benchmark’s per-scene score out of 100 on its stacker button in the sidebar and in the lightbox header while you view or preview the output. Stackroom uses the [benchmark scorer](benchmark.md#the-score). It infers where the output belongs on the sharp reference and grades retained area and native-resolution fidelity. Exact crops earn their share of the reference area. The sidebar shows why an invalid delivery scored zero. In the lightbox, select the **i** beside **Invalid delivery** or press **I** to read the reason. Stackroom saves complete score diagnostics as each scorable output finishes. Older deliveries are scored on demand when opened.

**Score details** in the sidebar shows the inferred area, resolution cap, overlap quality, and match confidence. In the lightbox, select **Explain score** to see the same details. **How alignment was inferred** shows search evidence and the score contribution of each retained placement. An unmatched delivery still has an explanation with the reason.

Use **Heatmaps** in the output sidebar or the floating controls in the lightbox when an output is selected. **Attention** shows which reference regions the scorer emphasizes, on a 0–1 scale. It is available for attention-weighted scores with an aligned output. **All damage** combines the six damage types using the benchmark’s weights. Use the individual icons to view one type at a time. Hover over an icon for its label, and select the active icon again to turn the heatmap off. Use the grid button below the icons to switch between 8- and 32-pixel tiles. The opacity slider shows the original output at 0% and the heatmap at 100%, with the viewer matte filling areas without measurements. Expand a damage family in the score details to see its pooling values and weights.

Damage uses the Inferno palette and attention uses Viridis. The display gives low values more of the color ramp, and the legends show the original values.

The overlay, damage type, tile size, and opacity carry over when you switch outputs or move between the main viewer and the lightbox. Heatmaps use the leading placement and load on demand. The lightbox keeps the heatmap aligned during zoom and pan and confines it to the output side of a reference swipe. The full reference stays clear for comparison.

## Share a review view

Copy Stackroom’s URL to reopen the same scene, evaluation, source frame, reference, and stacker. It also preserves collapsed viewers, heatmap controls, score details, the open lightbox and its viewport, and open control panels, including an unsent evaluation configuration. Back and Forward restore previous selections. The destination Stackroom server needs the same dataset and saved evaluation for the link to resolve those images.

Ratings and comments stay in the Stackroom store. Hover previews and held-key comparisons are temporary. Existing links using `#dataset=…&scene=…&run=…` still open. Stackroom opens older links to Bokehforge Synth scenes using the current `synth` IDs.

<a id="view-and-generate-gaussian-splats"></a>

## View and generate 3D assets

Open **3D assets** in the Stackroom command bar. Select a saved `.blend` or
Gaussian PLY to load it in the viewer. Drag to orbit, right-drag to pan, and
scroll to dolly. **Fly** enables free camera motion and roll. The controls
below the viewer describe the keyboard shortcuts and restore the frame or
switch to a saved camera.

For PLY files, use **Renderer** to switch between **Spark (client)**, the default, and
**Server**. Switching keeps the current camera and mesh visibility.
**Show mesh** toggles a GLB backing mesh. **Save PLY** downloads the original.

### Blender Cycles

Stackroom selects **Blender Cycles** automatically for `.blend` assets.
Install Blender on the Stackroom host (tested with 5.3.1). Stackroom looks
for `blender` on PATH and recognizes the Linux Snap installation. Set the
`BLENDER` environment variable to override the executable. For example,
from the repository root run

```sh
uv run --project bokehforge --frozen bokehforge review --splat-root /path/to/asset.blend
```

Use a trusted, single-scene asset with its textures packed and libraries
made local. Include only the subject geometry you want to inspect. The viewer
loads it at frame 1 in the [Blender grading studio](research/synth-blender-asset-grading.md)
with fixed area lights, its own camera and AgX. Saved lights, world,
compositing and camera settings are excluded. Automatic Python execution
is disabled. Only register files you trust and intend to make downloadable
to viewers. **Save .blend** downloads the original file unchanged.

Each open Blender viewport keeps a background Blender process on the host.
Cycles uses a supported GPU when available and can fall back to CPU.
While moving, Stackroom sends lower-resolution two-sample previews over
the camera connection. After motion stops it renders a denoised still
at viewport resolution with up to 32 samples. Frame rate depends on the
asset and host. This path needs neither Spark conversion nor the WebRTC
runtime. Switching back to a PLY restores the previous PLY renderer.

### Spark client renderer

Spark renders in your browser using WebGL 2. On the first open, Stackroom
prepares a multiresolution RAD file on the server. The progress bar follows
setup, conversion, download and the first draw. You can move the camera as
soon as the first live view appears. **Refining** tracks the pages requested
for the current view and stays active through the final sort and draw.
Spark prioritizes nearby detail in front of the camera and fetches byte ranges
as you move. A view of an entire object can eventually use the whole file.

While you orbit, fly or zoom, Spark temporarily limits the number of splats
and the drawing resolution to keep motion smooth. Slower devices can reduce
both further during a gesture. When you stop, Spark restores the full viewport
resolution and its usual detail budget before saving the view.

Reloading the tab restores the last settled camera. **Restoring** shows a
saved image when the asset, camera, mesh settings and viewport match. Spark
loads the previously visible pages together while rebuilding the live view.
Changing the camera dismisses the image. **Reset camera** returns to the
asset’s starting view. On desktop, switching back to a recently viewed small
scene can also reuse its GPU resources.

Stackroom caches decoded Spark pages and the starting and last views in
IndexedDB for this site. It keeps up to 5 GiB of data, evicting the least
recently used entries first. The browser may limit or clear storage sooner.
Clear site data to remove these copies. If storage is unavailable, Spark
continues streaming from the server. Reloads still contact Stackroom to
check the asset and conversion versions.

The first conversion needs Cargo, Rust and internet access on the server.
Stackroom builds Spark 2.4.0’s CPU converter in the server user's cache.
To use a preinstalled converter, set `STACKROOM_SPARK_BUILD_LOD` to the
path of the [build-lod executable](https://sparkjs.dev/docs/lod-getting-started/).
The browser code ships with Stackroom. Spark needs no video encoder or GPU
on the server.

Stackroom stores the converted files under `spark/` in the splat store.
Reopening an unchanged PLY reuses the conversion, including after a server
restart. Changing the source creates a new cache entry. You can remove the
`spark/` directory while Stackroom is stopped to reclaim space.

For a full-detail comparison or a browser without WebGL 2, choose **Server**.
Spark uses compressed data and a device-dependent detail budget, so fine
edges, shading and mesh intersections can differ between renderers.

### Server renderer

Stackroom renders the splats and any GLB backing mesh together on the server.
For each camera position, the live video and still use the same image. The
video is scaled down and compressed, so fine textures and edges can look
softer while you move. The WebRTC stream targets
30 fps and adapts its bitrate and resolution as bandwidth changes.
While WebRTC connects or if it fails, you can still move the camera using
smaller previews sent over Stackroom’s existing connection.
When the view settles, Stackroom sends a full-detail, lossless still sized to
the viewport in device pixels, up to the server's viewport limits. On a slow
connection it can display a sharper preview while the lossless image arrives.

#### Server renderer setup

Run `uv sync --frozen` in BokehForge, start Stackroom, and select a saved splat.
On Windows x64 and macOS, the sync installs GStreamer and its Python bindings.
On Ubuntu and Debian, Stackroom checks the system runtime on the first view and
downloads any missing packages into the server user's cache using the host's
APT repositories. Releases without the packaged Rust RTP plugin build it with
the Rust toolchain used for the BokehForge source install.

Stackroom uses an existing Chrome or Chromium or downloads Chromium on first
use. First-time downloads need internet access on the server. Progress appears in
the viewport, and later views reuse the browser and runtime on disk. The server
GPU needs hardware WebGPU and working drivers with NVIDIA NVENC on Linux and
Windows or Metal and VideoToolbox on macOS. The viewer needs WebP image
support. For live video, use a browser with WebRTC and H.264 support.

Other Linux distributions can use an existing GStreamer installation with
PyGObject, WebRTC, libnice, `rtpgccbwe`, `capssetter`, `nvh264enc`, and Xvfb
with xauth. Use `--splat-media-python PATH` for custom GStreamer bindings.
Set `STACKROOM_CHROMIUM` if Chrome or Chromium is installed at a custom location. Set
`STACKROOM_CHROMIUM_FLAGS` to a JSON array of additional launch flags when the
host needs different GPU configuration. To reach a viewer outside your local
network, configure `--splat-stun-server` or `--splat-turn-server` when the
network requires ICE discovery or a relay.

### Saved assets

Use `--splat-store DIRECTORY` for a different volume and `--splat-root FILE_OR_DIRECTORY`
to include saved files from other locations. Repeat `--splat-root` as needed.
Use **Refresh** after adding files. The store can also contain a `library.json`
with an `assets` array. Each entry has a `blend` or `ply` path relative to the store or
an absolute path, and optional `label`, `id`, `method`, and PLY `up` (`y` or `z`)
fields. Place `generation.json`, `trajectory.json`, and optionally `backing.glb`
beside a PLY to supply its recipe, OpenGL camera-to-world poses, and mesh.

<a id="generate-a-splat"></a>

### Generate an asset

In the **Generate** sidebar, choose **Gaussian splat** (the default) or
**Blender object** under **Asset type**. Enter a description or pick an
example to fill the prompt, then click **Generate**. Include the subject's longest dimension in the
prompt to set its physical size. For example, describe a green jewel beetle
that is 32 mm long. When you omit the size,
Blender estimates the dimensions and Gaussian splats default to 25 mm.

Open **Advanced settings** to change the **OpenAI base URL**. The default
`http://localhost:8317` refers to the Stackroom host. A server root uses
`/v1` automatically. Enter a path to use a different API prefix. The setting
applies to the next submission and leaves queued jobs unchanged.

Use an endpoint you trust. Both formats request one image from
`gpt-image-2.6` using your prompt. Gaussian splats also request eight
image edits using the studio image and rendered pose guides. Remote services may
charge for these requests. For the OpenAI API, enter `https://api.openai.com/v1`
and set `OPENAI_API_KEY` on the host before starting Stackroom. For a custom
authenticated service, also set `OPENAI_BASE_URL` on the host to the same
endpoint. Stackroom only forwards the host key to its configured endpoint.
The default local service can run without a key.

**Blender object** needs an x86-64 Linux host with a standalone
[Blender](#blender-cycles) distribution (tested with the 5.3 Snap), a user
systemd session with CPU, memory and PID controllers, unprivileged user
namespaces, Bubblewrap, libseccomp and prlimit. These host isolation
facilities must already work. On Ubuntu the relevant packages are
`bubblewrap`, `libseccomp2` and `util-linux`. Stackroom installs the
isolated API client on demand. Use an endpoint with Images, image edits
and Responses. New Blender jobs need no local CUDA models.

Stackroom requests a sheet of observations and sends it, the prompt and
seed to `gpt-6.3-astra`. The agent writes native Blender Python and can
use bpy, bmesh, mathutils and NumPy. It receives Cycles proofs, close-ups,
scene inventory and its own code to revise the same asset. Further calls
can include failed scripts and bounded diagnostics. A geometry-guided
image edit supplies surface variation from four views. Stackroom projects
this detail onto the mesh and adjusts color, roughness, bump and actual
geometry where appropriate. Above four million mesh corners, it stores
the projected detail at vertices to reduce memory use. Fine marks then
depend on local vertex density. The agent inspects the result under
different light and edits the same scene again before export. Check
for alignment errors, repeated patterns and inaccurate relief.

Generated code runs in a fresh CPU-only sandbox without the SDK,
credentials, network, project tree or host home directory. Each invocation
has six CPU equivalents, 6 GiB of memory, 192 tasks, 1 GiB of scratch
space, 384 MiB per file and a five-minute wall limit for artist code
(eight minutes for inspection). A separate isolated Blender process
evaluates geometry and rebuilds the scene before publication. If isolation
fails, generation stops. Use trusted Blender builds and endpoints. OS
isolation does not protect against all kernel or file parser defects.

Use **Open latest** to inspect the result under studio lighting. Choose
**Save .blend**, then use Blender’s **File → Append → Collection** to bring
the whole subject into another scene. The collection contains editable
meshes and, where needed, native strands. Inspect fibers at close range
for detached ends and fused bundles. A varying density field can use
a packed texture for absorption and scattering. Emissive surfaces can
illuminate nearby objects. Materials respond to your scene’s
lights and camera. The saved file needs no scripts or external textures.
Check dimensions, contacts, thin edges and interior surfaces before use.
The generated views can disagree and the constructed parts can intersect
or miss one another. Older jobs with saved reconstruction checkpoints
continue using the original TripoSplat workflow.

**Gaussian splat** reconstructs the subject on the host GPU, fits geometry and color
across the generated views and saves a standalone PLY in metres. It uses
degree-four spherical harmonics for glossy, metallic and clear surfaces.
For other materials it adds fine surface samples from the registered views
and uses degree-three harmonics. Highlights, iridescence and transmission
change as you orbit under fixed studio lighting. A clear object cannot refract
a new background through this PLY. Use **Server** to see the full angular
detail. **Spark (client)** previews the first three degrees and leaves the
downloadable PLY unchanged.

Leave **Seed** blank to choose a random reconstruction
seed. Images and construction plans can vary even with the same seed. Stackroom records
the seed, model revisions and image hashes alongside the asset.
[Pinned CUDA model setup](../../research/experiments/splat-generation/README.md)

The first click on **Generate** queues the prompt and installs missing
dependencies on the host. For Gaussian splats this includes model files
and the pinned CUDA environment. Setup progress appears
in the job list while the files install. The job starts as soon as setup
finishes. Later jobs reuse the installed environment and models. Initial CUDA setup
needs a working NVIDIA driver, build tools and internet access on the Linux
x86-64 host. Stackroom installs its own copy of uv when the host lacks one.
TripoSplat and Marigold weights use the host’s shared Hugging Face Hub
cache, usually `~/.cache/huggingface/hub`. Worktrees using the same cache
reuse those files. Set `HF_HOME` or `HF_HUB_CACHE` before starting Stackroom
to change the cache location.

Each prompt generates one asset. Up to three Blender jobs can be active
together. They plan independently and take turns exporting in Blender.
Each retains its own prompt, seed, files and progress.
Cancelling one leaves the others running. Gaussian splat jobs run alone.

Stackroom tries setup and planning up to three times each, waiting
one then two seconds between attempts. The same applies to the additional
pose photos, surface fitting and calibration for splats. If a
stage still fails, Stackroom retries the pipeline once. Open **Log** to see
the attempts. If the job fails, select **Retry** beside it to queue the same
asset type, prompt, seed, size and API endpoint again. Changes to the form apply only to
new jobs.

When Stackroom restarts, it automatically resumes interrupted jobs in queue
order. Retries and restarts reuse completed stages and saved photos. An image
request interrupted before its result was saved may be billed again. Select
**Cancel** to stop a job and discard its unfinished work. Cancelled jobs stay
cancelled. Older jobs without saved generation settings cannot be resumed.

Completed objects and splats appear in **Saved assets**. The splat store
keeps each `source.blend` or `source.ply` with its generation receipt under
`generated/` in a separate job directory.

## Set up the stackers

Choose the stackers in **New evaluation** or **Run stackers**. Stackroom selects and identifies each build once at batch startup, then uses it for every scene in the batch. First-time setup may download dependencies. The progress banner shows setup progress, and failures include a log for the affected stacker. Other selected stackers can continue when one setup fails.

In a source checkout, Stackroom asks Cargo to build Pancake Stacker with its pinned Rust toolchain and lockfile. Cargo reuses up-to-date build outputs and rebuilds when inputs change. The host needs [Rust with rustup and the platform's build tools](../../pancake/DEVELOPING.md#build-from-source) for this step. For Lapstack and OpenFocus, Stackroom reads the checkout's current submodule pins at batch startup, including after a checkout update while the server is running. It reuses the installations for those exact revisions under the Stackroom store’s `tools/` folder. When setup is needed, it builds Lapstack with the upstream Cargo lockfile and wgpu support for Vulkan, Metal, and DirectX 12, and installs OpenFocus in a separate Python environment.

Use `--pancake`, `--lapstack`, or `--openfocus` to explicitly select an existing executable. When source or revision information is unavailable, Stackroom looks in the standard build and submodule environment paths and then on `PATH`. Pancake offers Parfait for focus stacks and Exposure Fusion for exposure brackets.

On Linux, macOS, and Windows, **Zerene Stacker** uses the licensed or trial installation on the computer running Stackroom. Sign in to the desktop on that computer, open Zerene once to record its launch settings, then quit the interactive app before starting an evaluation. On Linux, Stackroom reads `~/.ZereneStacker/zerenstk.launchcmd`. Stackroom runs the local Java batch process and saves the result alongside the other stackers. See the [Zerene Batch API](https://zerenesystems.com/cms/stacker/docs/batchapi).

**Helicon Focus** uses an active trial or license on the computer running Stackroom. Stackroom finds the app in Applications on macOS and in Program Files on Windows. Use `--helicon` to point to a custom executable or macOS `.app` bundle. [Helicon Focus downloads](https://www.heliconsoft.com/software-downloads/)

On Linux, install the Windows build in Wine. Stackroom uses `WINEPREFIX` when set, or searches `~/.local/share/wineprefixes/helicon-focus` (under `XDG_DATA_HOME` when set) and `~/.wine`. Set `WINELOADER` to select a Wine executable. Wine 11 was used to verify Linux rendering.

If the Linux Stackroom server starts without `DISPLAY`, it gives each Zerene or Helicon Focus run a private X11 display. Install `xvfb` and `xauth` on Debian or Ubuntu, or provide `xvfb-run`, `Xvfb`, and `xauth` on the server's `PATH`.

## Configure an evaluation

Use **New evaluation** to start a separate evaluation. To add outputs to the selected evaluation, choose **Run stackers** beside the evaluation selector. Stackroom opens with the stackers and settings from that evaluation's latest batch. Choose the current scene, selected scenes, the current dataset, selected datasets, or all indexed datasets. Open a stacker's **Settings** to adjust its processing options.

| Stacker | Quick-run settings | Options |
| --- | --- | --- |
| Pancake Stacker | Parfait fusion with automatic alignment and cropping to the registered area, automatic device | Fusion method, alignment, cropping, CPU or GPU selection |
| Lapstack | Laplacian pyramid fusion with alignment, cropping, and automatic device selection | Alignment, cropping, CPU or automatic GPU with CPU fallback |
| OpenFocus | StackMFF V3 with soft blending and exposure matching, OpenFocus alignment, automatic device | Fusion method, alignment, exposure matching, V3 blend mode, CPU or automatic acceleration for supported methods |
| Zerene Stacker | Aligned PMax fusion | PMax or DMap, alignment, DMap contrast percentile and filtering radii |
| Helicon Focus | Aligned Method B (depth map), radius 8, smoothing 4 | Methods A, B, and C, alignment, radius for A and B, and smoothing |

With **Align frames** selected, Helicon Focus uses its local alignment limits. Stackroom sends the source frames in focus order and saves the resulting TIFF alongside the other stackers. [Helicon Focus command-line guide](https://www.heliconsoft.com/focus/help/english/HeliconFocus.html#HF_COM_LINE)

Stackroom skips saved outputs when the evaluation, scene, stacker, installed build, and settings match and the source images and saved TIFF are still available. Different builds or settings appear as separate outputs with their own ratings. Legacy outputs, including those from retired stackers, remain reviewable. Stacking the same scene again records a versioned output alongside the legacy one.

Batches run serially in the background while you browse. The progress banner shows the active scene and stacker, the current step, and the numbers of outputs saved, skipped, and failed. Stackroom prepares full-resolution 16-bit sRGB TIFFs from BokehForge's linear frames, clipping to the SDR range for the external tools. Select **Stop stacking** in the banner to end the current batch. Saved outputs are available for review and are skipped if you run the batch again with matching settings.

## Local files

By default Stackroom writes to `artifacts/bokehforge-review/`. Use `--store` to choose a different location. **Export ratings** downloads `stackroom-ratings.csv`. A saved rating belongs to one evaluation, scene, and output configuration.

```text
ratings.sqlite3
scene-index-v1/                                 # Verified scene indexes, rebuilt as needed
previews-v2/                                    # Bounded display cache, rebuilt as needed
tools/                                          # Automatically installed stackers
runs/<evaluation-id>/
  run.json                                      # Output IDs, stacker builds, settings, and interchange format
  batches/<batch-id>/
    batch.json                                  # Scene scope and requested stacker settings
    progress.json                               # Batch state, output totals, and batch timings
    timings/<scene-id>.json                     # Scene staging and per-output phase timings
    <stacker-name>-setup.log                     # Setup output, when needed
  <output-id>/
    images/<scene-id>.tif                       # Full-resolution float32 linear-sRGB RGB
    results/<scene-id>.json                     # Outcome, input fingerprint, and relative file paths
    score-explanations/<scene-id>.json          # Full diagnostics for new evaluations
    scores/<scene-id>.json                      # On-demand benchmark cache for older evaluations
    logs/<scene-id>.log                         # Tool command and output
```

A scene ID includes the dataset ID. The `images/` directory for any output configuration can be passed to [`bokehforge bench --candidate-dir`](benchmark.md) for automated scoring. Select the matching scenes or dataset and a scoring profile appropriate to the output dimensions. The ratings CSV columns `run_id`, `scene_id`, and `stacker` refer to the evaluation ID, scene ID, and output ID.

Batch timings record wall-clock and tool setup seconds, including setup by stacker. Each scene timing records wall-clock seconds and the shared input staging time, including source decoding and TIFF conversion and writing. Its `outputs` entries use the output IDs from `run.json`. They record time in the stacker, normalized TIFF save, and reference scoring. Diagnostic JSON time is included in scoring and is also recorded separately. Each batch keeps its own timings, and a skipped output keeps its previous result. Timing fields are present for phases the batch reached.
