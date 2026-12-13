# Macro reconstruction experiment

Stackroom uses **Chisel**, which had the highest weighted score of 64.11.
Its ten grades averaged 66.3 and the lowest was 59 on the integrated
circuit. Compass and Cadence tied for the highest minimum at 60.
The [individual grades](results.md) are from one run per prompt and
method. They do not establish how reliably these scores repeat.

## Run the installed generator

Use the [Stackroom prerequisites and Images API settings](../README.md).
The [ten prompts and seeds](cases.json) stay fixed. From the repository
root, choose a fresh output directory and run the following command once.

```sh
lab=research/experiments/splat-generation/macro_lab
uv run --project bokehforge --frozen python "$lab/../macro_batch.py" \
  --cases "$lab/cases.json" --store /path/to/stackroom-splat-store artifacts/macro-study
```

Every case has one standalone Z-up Gaussian PLY in metres, a receipt,
review cameras and generated images. No mesh is needed for viewing.
The measured machine used a 24 GB RTX 3090 on Linux. Leave room for
models, the Python and CUDA runtime, intermediate data, around 2.6 GB of
PLYs and the grading packets. The image service receives one generation
and eight edits per case. Image results may vary even with fixed seeds.

## Score a batch

Give a fresh independent reviewer only the
[grading rubric](../../../../bokehforge/docs/research/synth-asset-grading.md)
and the ten PLY paths paired with the original prompts in order. Follow
the rubric’s blind protocol. After grading, pass the batch directory
and ten returned integers as positional arguments to `score.py` using
the BokehForge Python environment. The scorer verifies prompt, seed,
image hashes, PLY hashes and Gaussian properties before reporting
the mean, minimum, weakest cases and weighted score. It rejects incomplete
batches. Keep generated files and raw reviews under ignored `artifacts/`.

```sh
uv run --project bokehforge --frozen pytest "$lab/test_score.py"
```

## Methods

The descriptions below record the experiments in this study. Only the
winning method is installed in Stackroom.

The bumblebee pilot used the original Stackroom worker. A second reconstruction
of the generated studio image used TRELLIS.2's 1024 cascade, 393,216 surface
samples, a ray-traced studio and SH3. A third branch adjusted octree centers
and color against 20 sharpened renders. The mesh recovered relief but fused
the wings and darkened the underside. Sharpening amplified the ambiguous
wing attachments. An additional image-only pilot
with a local Z-Image model produced fine wing detail and an unwanted
softbox in frame. These exploratory outputs are excluded from scoring.

**Control** kept the original Qwen3, SANA Sprint, BiRefNet, TripoSplat,
SH2 estimate, registered photograph fit and connected foreground export.
For throughput it disables caption reasoning, limits the caption to 144
tokens and uses 20 shape steps instead of 32. The results apply to this
baseline only.

**Surface** uses the same text encoder inside FLUX.2 Klein. It directly
conditions on the original prompt and a fixed studio brief, lowers shape
guidance from 6 to 4.5 and keeps disconnected components. It subdivides
large opaque Gaussians in their own local frames with matching second moments.
It matches overlapping patches of the generated photograph by coarse color,
contrast and spatial structure. Eighteen camera projections provide competing
estimates of missing texture. A differentiable fit writes the shared residual
into the DC coefficients, leaving opacity, positions and directional terms
fixed during optimization. Local surface covariance steers two degree-three
reflection lobes and a two-sided grazing term. The optical prior uses material
words and local structure. This is an approximation to reflection under
fixed illumination. It cannot recover true refraction or unseen internal
construction. Several factors change together, so the comparison measures the
whole method and cannot assign a gain to any one factor.

**Transport** adds a structure-oriented caption, guidance 5.5 and a
second round of adaptive subdivision up to 980,000 Gaussians. For each
sufficiently supported hue it estimates a monotone chroma transfer from
the generated photo. This limits bleaching on unseen surfaces. For
lighting it differentiates integrated brightness with respect to each
Gaussian's emission from 32 directions. These projected area estimates
capture occlusion. The weighted ratio of direct to total visibility gives
a bounded exposure adjustment, smoothed over nearby like-colored samples.
This method can amplify errors if the caption introduces extra parts.

**Orbit** uses a direct oblique-view brief. A first octree pass renders a grid
of four poses. FLUX.2 Klein restores the contact sheet in one image edit.
Forward and backward optical flow, silhouette coverage and color agreement
weight a differentiable update to the shared field. Overlapping tangent
patches then use the generated photo's fine luminance structure to drive
bounded surface displacement and color. The intermediate scaffold is removed
after export. The stored study is diagnostic and is never used at render time.

**Air** uses a floating three-quarter pose to discourage inferred support
planes. A separate low-angle pilot suggested that forcing an open side
could invent openings in solid objects. This method asks Qwen3 for one
silhouette sentence instead. If no final sentence follows its reasoning
within 1,050 tokens the original prompt and studio brief still run.
It uses 28 shape steps with guidance 4.15. A sparse graph connects neighboring
occupied voxels. The generated photograph supplies bounds for a screened
diffusion solve that extends material color into patches clipped to black
or bleached white. The fit interpolates only the low-frequency correction.
After texture and relief fitting, local highlights vote for incident light
directions using the decoder camera and estimated tangent normals.
The fit reallocates a fraction of bright neutral contrast to two moving
third-degree reflection lobes. Rounded normals and a low harmonic degree
limit the sharpness of these reflections.

**Elastic** conditions on the subject without a leading metric size,
keeping the original prompt for calibration and grading. It uses 26 shape
steps with guidance 3.5. After registration a 48 × 48 field moves splats
parallel to the sensor plane, conserving their depth in the matched view.
An Adam solve fits the outline at two scales while penalizing local
stretch and large displacements. The resulting positions are permanent in
3D. The method shares Air's color continuation, relief and reflections.
A two-scale smoothed RGB histogram moves unusual colors toward nearby
colors supported by the synthetic photograph. A deformation can align
an existing part but cannot create a missing one.

**Weave** uses Surface's brief, 32 shape steps with guidance 4.2, Orbit's
four-view reconstruction and Air's reflection fit. Color continuation and
the two-scale palette run before texture fitting. Local regressions measure
how the resulting colors change along each splat's tangent plane. Where
there is a strong preferred direction, nearly circular footprints elongate
along the texture while conserving area. Flat regions stay unchanged.
This can sharpen existing detail but cannot resolve features missing from
the generated views.

**Atlas** changes the studio generator to Qwen-Image-2512. After two
image-only pilot prompts, the batch uses a fixed field-guide brief at 896
pixels with 24 denoising steps and no classifier-free guidance. The text
encoder vacates the GPU before the Q4_K_M transformer loads. TripoSplat
runs 32 steps with guidance 4.6. A single studio view supplies the evidence
for the color, texture, tangent and reflection stages. This tests whether
a larger image prior improves the weakest structural cases.

**Loom** returns to Klein and varies the camera description based on
spatial cues such as an interior or an explicit part count. After 28 steps
at guidance 3.7 it optimizes a six-parameter camera pose, tests close
islands for contact along unbroken silhouette paths, and jointly fits
centers, radii, opacity and pigment for 168 steps. Twelve low-resolution
renders of the inferred object constrain the unobserved sides. For fibrous
materials, local texture gradients and surface frames guide a field of
curved strands with three elongated, tapered splats each. The nap length
depends on material words and the calibrated physical size. The 1.15
million export budget includes those strands.

**Fold** uses the same objective as Loom, with a separate camera guidance
limit and a rise and fall in shape guidance over 36 steps. A paired count
prompts a profile view. A robust plane fit compares occupied surface points
with their reflections. For sufficiently symmetric, balanced objects viewed
from the side, the observed half supplies the opposite half, including the
reflected covariance and directional coefficients. The fit can make real
asymmetries disappear. A sliced distribution match over 48 color directions
uses the generated image to limit bleaching on hidden surfaces. An estimate
of local volume suppresses fibers on thin membranes.

**Facet** combines Fold's shape, camera and symmetry fit with Weave's
four-view study. It uses a shallower viewing angle for interiors. When
a count is explicit, it tests successive slices for a persistent row
of support branches. If a row contains one extra component, the same
undersized spacing outlier must stand out in at least three slices
before exclusion. Marigold predicts normals for the original
synthetic image and the four independently posed quadrants of the generated
study. A screened Poisson solve integrates each normal field to give depth
variations at the scale of a few pixels. Forward and backward image motion
and color agreement weight the observations. Differentiating the splat
renderer accumulates their effects on each visible footprint, so the
displacement stays fixed in world coordinates. The fit limits the movement
to 0.243% of the object extent before further refinement. This method also
uses Fold's pigment correction.

**Prism** uses the Qwen image generator from Atlas with Facet's camera
and repetition rules. Explicitly grouped elements prompt an elevated view.
This method uses the studio image and Fold's camera and pigment fit. The
renderer measures the unoccluded projected area of each Gaussian from 64
directions. The first angular moment helps orient a local normal. A
quadrature fit projects two elongated light panels, overhead bounce and a
grazing term into SH3. It preserves the mean exposure under the measured
visibility. This models broad moving reflections. Refraction, new
environments and sharp mirror images remain out of scope for this fit.

**Fusion** uses Facet with Prism's group framing. It replaces footprint
subdivision with an additional layer of surface samples. Twenty-eight
depth and color renders at 864 pixels provide rays through the reconstructed
volume. The first two depth moments detect footprints that mix layers.
An adaptive voxel grid combines estimates from distinct cameras when
color and surface orientation agree. The underlying splats are retained
at thin edges and through transparent regions. The shared texture,
displacement and angular fits run on both layers in one PLY.

**Echo** pairs Atlas's 32-step shape prior and studio lighting with
Prism's repetition constraints. For an interior it requests an axial
view. Instead of matching aggregate color distributions, it compares
DINOv3 patch embeddings from the current image against sixteen renders.
Grayscale and full-color features from two depths provide complementary
matches. Local uncertainty, visibility and color disagreement weight the
pigment change for each Gaussian. The encoder already ships with the
shape prior. No external texture library is used.

**Stereo** initializes the shape from the first camera. It registers
each generated quadrant to the same object, checks image motion in both
directions and excludes failed registrations from the color loss. The fit
adjusts the shared DC term for 176 steps with a robust color and high-pass
loss. An unsupported view cannot introduce new geometry in that pass.

**Concord** jointly denoises one object latent and four separate camera
latents. Each observation predicts a velocity for the shared shape and
its own camera. Guidance initially follows the first view, then the
other three contribute up to 62% of the conditional prediction. One
octree decode follows 24 steps with guidance 4.4. The multi-camera
photometric fit follows. This method uses a profile view first and
does not impose the bilateral completion step.

**Turntable** uses Concord's shared shape and an 88-step color fit.
It renders eight additional views as two interleaved grids and requests
a photographic edit of each. Bidirectional optical flow registers the
edits. The fit downweights large motions, failed round trips and changes
in coarse appearance. It leaves at most 1.6 pixels of residual motion
for a 48³ deformation grid to explain. A 248-step differentiable solve
fits that grid, opacity, footprint sizes and pigment while retaining
the original silhouette as a constraint. The result is baked into
the exported Gaussian parameters.

**Mosaic** starts with Echo's image and geometry. It uses a second
subdivision pass up to 1.18 million splats. An unbalanced transport solve
matches DINOv3 descriptors from sixteen rendered views to regions of the
generated photograph. Local patches compete under rotations and mirror
transforms. Overlapping windows transfer material color and fine intensity
structure. A ten-epoch fit bakes the result into the shared radiance field.
For transparent materials, a separate fit adjusts optical depth from
eighteen views. Local occupancy and covariance distinguish thin membranes
from rods and solid volumes. The fit preserves dark inclusions. Glass
receives a smaller transmission adjustment across the entire body.
The final pass uses Prism's visibility-aware studio lighting.

**Lens** uses a single high-resolution API photograph with Echo's camera
brief, octree and pigment fit. Four virtual cameras look inward from a
regular tetrahedron. Their focal lengths adjust to the projected extent.
The edited views provide supervision for two rounds of adaptive subdivision.
The derivative of image brightness with respect to emitted light estimates
each Gaussian's visible contribution to fine detail missing from the render.
Up to 1.56 million splats share a 220-step fit of position, opacity, radii and
color. Twelve extra views of the preliminary shape constrain drift. The
last stage adds studio lighting and, for fibrous materials, surface strands.

**Aperture** adds two cameras along the longest principal axis, facing
each other. It asks the image model to show functional openings wherever
applicable. A structure tensor identifies the image motion components
that can be resolved in each local patch. The renderer's derivatives
lift those components to the visible splats. A regularized least-squares
fit across all six cameras estimates a 52³ displacement field. A second
fit allows limited silhouette changes along the original contour and
allocates up to 1.12 million Gaussians before surface fibers. It also uses
the transmission model from Mosaic.

**Dye** keeps Mosaic's shape and texture solve. Interior patches of the
generated photograph estimate diffuse color ratios across 64 hue angles.
A smoothed field over occupied 3D cells estimates where the same pigment
has lost saturation. A bounded correction reduces the white admixture in
these areas. The transfer decreases near neutral surfaces, highlights,
shadows and weakly represented hues. The transmission target for glass is
54% of Mosaic's to test the effect on darkened surfaces.

**Vista** requests a shallow three-quarter angle for grouped features.
Because the shape decoder uses a Z-up coordinate system, this method
rejects a bilateral fit if the absolute vertical component of its plane
normal exceeds 0.5. The aim is to protect attachments on the underside.
The subdivision budget is 640,000 before surface strands. Glass uses
42% of the original transmission target. To limit storage, a damped
least-squares fit projects the cubic lighting term onto SH2 using each
splat's measured visibility. An unpenalized constant term preserves the
mean brightness over those visible directions.

**Spectrum** uses the same views as Vista. It estimates a color distribution
from the interiors of the six generated images. Where optical flow rejected
a patch, a second test checks whether its rendered color is absent across
the images and whether the edited color has support in multiple views.
Such patches get a new color target inside the silhouette. The fit runs
315 steps with a subdivision budget of 960,000 plus surface strands.

For transmissive materials the solver first renders a low-opacity probe.
It measures optical depth along 24 directions through the selected splats.
For each splat, the sixth percentile of those measurements approximates a
short path. The target transmittance falls exponentially with the relative
path length. Training starts with those probes to keep gradients available
even through dense regions. The last four passes use full opacity.
This estimates how much background should be visible. It cannot bend a
ray through a lens. To reproduce the three-layer sheet diagnostic with the
prepared Stackroom CUDA Python, set `PYTHONPATH` to
`bokehforge/src/bokehforge/review/splat_models`, use the runtime environment
from `ModelRuntime.environment()`, and run `check_extinction.py`.

**Parallax** uses the same color and transmission models as Spectrum.
Before transmission fitting, it renders 22 views with depth. Each view has
four nearby cameras about 3.5 degrees away. Depth reprojection distinguishes
color outliers from changes in occlusion. A five-pass fit penalizes color
disagreement above 0.011 between each view and a rotating fifth camera,
along with departures from the outlier-corrected targets. The displacement
and opacity stay fixed in this pass. The subdivision budget is 780,000.
The image prompts omit the leading overall dimension to reduce unwanted
engraved numbers. The original dimension still sets the PLY scale.

**Vault** starts from Spectrum and adds two opposing cameras on the shortest
principal axis. The photography brief asks for openings to face the camera
at an angle. Successive cuts of the surface depth map look for a closed
rim, a dark floor and clearance behind it. If there is enough evidence,
an axial stretch increases the depth of the existing depression, compressing
the volume behind it. The local derivative adjusts the Gaussian footprints.
The method performs 396 fitting steps, with 1.45 million splats before
fibers, SH3 and Vista's lower transmission setting for glass.

**Bounce** retains the eight cameras. Its brief asks for an assembled subject
unless the prompt specifies otherwise. It omits Vault's depth deformation.
For each occupied cell in a 128³ grid, the solver traces 128 directions
through successively coarser opacity fields. It integrates visible light over
the two hemispheres of each surface element. A cubic SH lobe joins the two
estimates, so the inside of a thin wall can be darker than its exterior.
The fit attenuates this effect on translucent and glossy materials. The
subdivision budget is 1.05 million plus strands.

**Lustre** uses the assembled-object brief, with additional separation
instructions for counted pairs. It first fits studio lighting without the
two-sided occlusion pass. The renderer's adjoint measures visible area
and color error for each splat in the eight generated views. An 80³ grid
pools the measurements locally. Centered, regularized angular regression
fits the changing part of those residuals. Trilinear interpolation transfers
these corrections back to the degree-three coefficients. The subdivision
budget is 1.19 million plus strands.

**Anchor** uses the same cameras and photography brief as Lustre.
It fits a smooth displacement field to half-resolution silhouettes
and brightness before sampling the original edits. This lets repetitive
textures survive when individual texels cannot be matched reliably.
The slower variation in surface color still constrains the fit. For each
patch of the surface, the renderer measures how much each camera can see
and how well the photograph registers. A 96³ grid smooths the camera
weights before projecting them back to the images. In a 450-step solve,
all views contribute to broad shading. The best resolved views constrain
the high frequencies more strongly to avoid averaging incompatible details.
The fit uses 1.08 million splats before strands and the studio reflection
and occlusion model from Bounce. The receipt records the RMS color disagreement in
overlapping cells before the final fit.

**Glaze** asks for flared ends to point up and for open ends to reveal
their inside walls. It extends Anchor's reflection model. On a 112³
grid, it estimates body color from nearby saturated samples and extracts
the white contribution where the hue agrees. It redistributes part of
that light spatially and increases the directional response nearby.
Pooling normals helps reflections move across a continuous surface.
The subdivision budget is 1.16 million before fibers.

**Chisel** uses Anchor's lighting and color fitting with Marigold Normals
on the eight registered edits. It requires another 2.6 GB of local model
weights, installed by the runner. The camera intrinsics convert the
predicted normals into derivatives of log depth. A second loss matches
those derivatives against the rendered expected depth at two scales.
Low-opacity regions, grazing views and large depth discontinuities have
reduced influence. The solver allows 80% more displacement than Anchor
and uses up to 1.03 million splats before fibers. Its image brief asks
for an intact subject and directional light to reveal surface relief.

**Duet** requests a second full-size photograph of the opposite side
before inferring shape. One diffusion trajectory has a shared shape and
two camera states. Each camera has its own conditional and unconditional
predictions. The principal photograph controls the initial pose. The
weight of the opposite camera peaks at 46% in the middle of the trajectory
and falls to 18% at the end. A per-token bound limits large disagreements.
One octree decode feeds Bounce's eight-view workflow with 414 steps and
1.06 million splats before strands. The runner retains the reverse
photograph and its digest.

**Dolly** builds on Chisel. Every other pass, each camera acquires a
second camera at a moving offset within 6.4 degrees. The solver uses
expected depth to map between them and suppresses disagreement in RGB
where both cameras see the same surface. The depth used for reprojection
is held fixed for differentiation. The surface slope and original color
losses remain active. The method uses 468 steps and up to 1.11 million
splats before fibers.

**Cadence** adds two steps to Chisel. It looks for a shared period
across parallel strips of the generated shape. When at least 20% of the
spectral energy concentrates near a single frequency, it registers
supported surfaces to their neighbors one period away. This small
displacement field introduces no additional parts. In the lighting
pass the projected area of each Gaussian determines how much it can
learn from each camera's normal map. Pooling outer products preserves
the orientation of thin surfaces illuminated on both sides.

**Compass** combines the two conditioning views of Duet with Chisel's
surface fitting. At each denoising step it estimates the clean direction
of the main camera. It draws the estimated reverse camera direction 79%
of the way toward the opposite direction, keeping the other camera
parameters free. The constraint uses the requested turn angle. The actual
viewpoint in a generated image can differ.

**Mineral** replaces the octree with a 1024-cascade TRELLIS.2 mesh
and material volume. This method used a separate CUDA runtime
and Marigold. The adapter, sampling and setup routines adapt general utilities
from the material pilot. The worker draws 475,000 stratified samples
across the generated triangles. It interpolates color, metalness,
roughness and coverage in the generated volume, sets tangent footprints
from the sampled area and releases the mesh. Eight edited views refine
the footprints with Chisel's camera, color and surface losses. The
standalone PLY has no mesh dependency.

**Weft** tests whether the material texture in Chisel can survive
disagreement between cameras. At spacings of one, two and four pixels,
it forms a local second moment matrix of the RGB gradients. The solver
compares the positive square roots of those matrices in registered
interior patches. This constrains contrast and orientation even when
individual marks have shifted. The loss ramps up over the first third
of 540 steps. The subdivision budget is 1.73 million before strands.

**Alloy** starts from Mineral and retains its predicted metalness and
roughness. Six nearby samples transfer the properties to each displaced
splat. It combines the camera normal estimates as in Cadence and traces
192 directions through the opacity field. Each visible incident ray
reflects about the surface normal. The fitter projects the result onto
SH3, damps high bands in rough areas and tints reflections according
to local metalness. A final correction preserves the original mean
exposure over observed views. This is an approximation under fixed
lighting. It uses 1.21 million splats before fibers.

**Polar** uses the camera constraint from Compass. Before reflecting
a repeated structure it checks its projected extent in 48 directions.
A fit quality below 0.72 or a 95th percentile change in extent above
5% of the longest dimension leaves the original intact. All eight pose guides
use expected depth to render a neutral matte surface. The shorter of the
two one-sided depth differences estimates each local slope to limit
bleeding across occlusions. Each edit receives both initial color images
and the neutral pose guide. The prompt requests cross-polarized lighting
to reduce baked reflections. This is a photography instruction to the
image model, with no guarantee of optical accuracy. The fit uses a
subdivision budget of 1.19 million before fibers.

**Snell** revisits Alloy with an underside camera for prompts counting
individual paired parts. It adjusts local metalness according to the
evidence for metal or a clear dielectric in the prompt. For clear
surfaces, 96 camera directions sample a 112³ field of surface normals.
Rays refract at the first interface, march to the next surface and
refract again toward the studio. Direct paths undergoing total internal
reflection contribute no transmitted light. The solver fits the angular
variation to SH3 after subtracting the mean over visible views.
This approximates a homogeneous material with a refractive index of
1.49 and fixed lighting. A standalone PLY cannot refract an arbitrary
background placed behind it at render time.

[Measured results and failure analysis](results.md)
