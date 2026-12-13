# Fixed-prompt macro trials

One fresh PLY per [case](cases.json) and method. Each batch has a separate
independent reviewer using [synth-asset-realism-v15](../../../../bokehforge/docs/research/synth-asset-grading.md).
The aggregate uses 70% of the mean and 30% of the lowest grade. The [method descriptions](README.md)
explain how the trials differ. Stackroom uses the winning Chisel settings.
The scores below belong to the original measured batches.

## Fully local

| Method | Mean | Minimum | Weighted | Lowest case |
| --- | ---: | ---: | ---: | --- |
| Control | 40.7 | 16 | 33.29 | Volcanic rock |
| Surface | 46.3 | 25 | 39.91 | Bumblebee, Scallop shell |
| Transport | 42.8 | 20 | 35.96 | Volcanic rock |
| Orbit | 48.2 | 24 | 40.94 | Mitten |
| Air | 41.2 | 26 | 36.64 | Bumblebee, Padlock, Integrated circuit |
| Elastic | 46.9 | 26 | 40.63 | Bumblebee, Mitten |
| Weave | 48.2 | 26 | 41.54 | Bumblebee, Scallop shell |
| Atlas | 50.5 | 26 | 43.15 | Scallop shell |
| Loom | 42.4 | 25 | 37.18 | Scallop shell |
| Fold | 46.3 | 25 | 39.91 | Scallop shell |
| Facet | 43.0 | 25 | 37.60 | Integrated circuit |
| Prism | 50.3 | 27 | 43.31 | Mitten |
| Fusion | 50.5 | 24 | 42.55 | Scallop shell |
| Echo | 55.3 | 44 | 51.91 | Bumblebee |
| Mosaic | 55.8 | 43 | 51.96 | Strawberry |
| Dye | 53.3 | 43 | 50.21 | Bumblebee |

| Case | Seed | Control | Surface | Transport | Orbit | Air | Elastic | Weave | Atlas | Loom | Fold | Facet | Prism | Fusion | Echo | Mosaic | Dye |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Bumblebee | 5931 | 25 | 25 | 25 | 26 | 26 | 26 | 26 | 33 | 26 | 26 | 43 | 43 | 42 | 44 | 58 | 43 |
| Padlock | 5932 | 25 | 61 | 61 | 50 | 26 | 60 | 56 | 57 | 28 | 27 | 27 | 59 | 59 | 60 | 59 | 61 |
| Strawberry | 5933 | 35 | 43 | 59 | 59 | 52 | 65 | 58 | 52 | 64 | 59 | 60 | 51 | 59 | 52 | 43 | 50 |
| Perfume bottle | 5934 | 68 | 69 | 50 | 62 | 67 | 61 | 62 | 59 | 62 | 62 | 61 | 59 | 62 | 57 | 50 | 58 |
| Pinecone | 5935 | 61 | 50 | 26 | 59 | 41 | 59 | 50 | 61 | 50 | 59 | 50 | 59 | 50 | 60 | 60 | 50 |
| Mitten | 5936 | 23 | 43 | 49 | 24 | 35 | 26 | 49 | 60 | 26 | 60 | 28 | 27 | 57 | 60 | 66 | 60 |
| Scallop shell | 5937 | 65 | 25 | 50 | 33 | 35 | 44 | 26 | 26 | 25 | 25 | 26 | 35 | 24 | 50 | 50 | 50 |
| Orchid | 5938 | 66 | 61 | 61 | 60 | 60 | 61 | 60 | 61 | 60 | 60 | 60 | 60 | 59 | 61 | 60 | 61 |
| Integrated circuit | 5939 | 23 | 36 | 27 | 59 | 26 | 33 | 35 | 36 | 33 | 26 | 25 | 50 | 43 | 50 | 50 | 50 |
| Volcanic rock | 5940 | 16 | 50 | 20 | 50 | 44 | 34 | 60 | 60 | 50 | 59 | 50 | 60 | 50 | 59 | 62 | 50 |

## API-assisted

| Method | Mean | Minimum | Weighted | Lowest case |
| --- | ---: | ---: | ---: | --- |
| Stereo | 48.7 | 27 | 42.19 | Mitten |
| Concord | 51.6 | 28 | 44.52 | Mitten |
| Turntable | 48.1 | 25 | 41.17 | Padlock |
| Lens | 55.2 | 27 | 46.74 | Mitten |
| Aperture | 58.9 | 35 | 51.73 | Integrated circuit |
| Vista | 59.8 | 49 | 56.56 | Mitten |
| Spectrum | 58.1 | 50 | 55.67 | Perfume bottle, Mitten, Scallop shell, Integrated circuit |
| Vault | 60.5 | 50 | 57.35 | Perfume bottle |
| Bounce | 64.2 | 59 | 62.64 | Strawberry |
| Lustre | 54.4 | 26 | 45.88 | Scallop shell |
| Anchor | 61.9 | 50 | 58.33 | Scallop shell |
| Glaze | 59.9 | 28 | 50.33 | Mitten |
| Chisel | 66.3 | 59 | 64.11 | Integrated circuit |
| Duet | 63.7 | 28 | 52.99 | Bumblebee |
| Dolly | 58.5 | 27 | 49.05 | Mitten |
| Cadence | 63.4 | 60 | 62.38 | Bumblebee, Mitten |
| Mineral | 60.0 | 29 | 50.70 | Mitten |
| Compass | 65.4 | 60 | 63.78 | Strawberry |
| Weft | 61.5 | 27 | 51.15 | Integrated circuit |
| Alloy | 66.3 | 58 | 63.81 | Bumblebee |
| Polar | 54.4 | 35 | 48.58 | Orchid |
| Snell | 59.7 | 27 | 49.89 | Bumblebee |

| Case | Seed | Stereo | Concord | Turntable | Lens | Aperture | Vista | Spectrum | Vault | Bounce | Lustre | Anchor | Glaze | Chisel | Duet | Dolly | Cadence | Mineral | Compass | Weft | Alloy | Polar | Snell |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Bumblebee | 5931 | 43 | 42 | 43 | 44 | 60 | 60 | 66 | 61 | 61 | 61 | 60 | 67 | 60 | 28 | 58 | 60 | 50 | 61 | 60 | 58 | 59 | 27 |
| Padlock | 5932 | 59 | 35 | 25 | 50 | 72 | 66 | 67 | 60 | 66 | 50 | 66 | 58 | 75 | 66 | 60 | 70 | 59 | 68 | 66 | 67 | 60 | 61 |
| Strawberry | 5933 | 43 | 50 | 50 | 60 | 64 | 60 | 60 | 59 | 59 | 60 | 60 | 60 | 61 | 66 | 61 | 61 | 61 | 60 | 68 | 71 | 59 | 61 |
| Perfume bottle | 5934 | 61 | 68 | 61 | 66 | 50 | 62 | 50 | 50 | 61 | 61 | 62 | 61 | 61 | 67 | 61 | 62 | 61 | 62 | 61 | 61 | 50 | 62 |
| Pinecone | 5935 | 50 | 61 | 50 | 66 | 61 | 59 | 60 | 60 | 61 | 60 | 61 | 59 | 61 | 60 | 61 | 61 | 61 | 61 | 61 | 61 | 60 | 61 |
| Mitten | 5936 | 27 | 28 | 32 | 27 | 50 | 49 | 50 | 62 | 61 | 28 | 62 | 28 | 67 | 58 | 27 | 60 | 29 | 63 | 68 | 71 | 50 | 30 |
| Scallop shell | 5937 | 42 | 51 | 35 | 59 | 60 | 50 | 50 | 60 | 75 | 26 | 50 | 61 | 75 | 75 | 61 | 61 | 75 | 66 | 67 | 67 | 50 | 66 |
| Orchid | 5938 | 59 | 61 | 60 | 59 | 70 | 65 | 61 | 60 | 67 | 60 | 67 | 74 | 60 | 75 | 66 | 67 | 66 | 75 | 66 | 75 | 35 | 75 |
| Integrated circuit | 5939 | 50 | 61 | 66 | 60 | 35 | 61 | 50 | 66 | 60 | 65 | 61 | 60 | 59 | 71 | 63 | 61 | 67 | 71 | 27 | 61 | 60 | 83 |
| Volcanic rock | 5940 | 53 | 59 | 59 | 61 | 67 | 66 | 67 | 67 | 71 | 73 | 70 | 71 | 84 | 71 | 67 | 71 | 71 | 67 | 71 | 71 | 61 | 71 |


## Incomplete trial

Parallax produced one audited PLY for each case. The independent reviewer
reported that the disk filled while saving the final blind ranking.
The rubric prohibits resubmitting that trial. The rock has no valid grade
and the batch has no aggregate. These values are in the same prompt order
as the complete trials.

| Method | Bumblebee | Padlock | Strawberry | Perfume bottle | Pinecone | Mitten | Scallop shell | Orchid | Integrated circuit | Volcanic rock |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Parallax | 60 | 60 | 59 | 50 | 59 | 28 | 43 | 59 | 60 | −1 |

The nine graded PLYs were retired. Even the maximum possible remaining
grade could not raise the minimum above 28 or the weighted score above
48.86. The ungraded rock was retained.

## Development observations

These are separate from the independent grades. Each prompt has only one
seed. The benchmark measures performance on those ten cases and does
not estimate variation across seeds. A comparison between methods changes
several settings at once. No result combines different methods per case.

**Control** exported 144,999–261,456 Gaussians with SH2. The rock had a
flat dark base and abrupt changes in pore structure. The captioner introduced
a flower under the bee. The generated chip had pins protruding from its
top and the connected foreground filter dropped 116,428 of 261,427 splats.
The mitten lacked a clear thumb. These failures motivated direct text
conditioning, keeping disconnected geometry and transferring texture
across multiple views.

**Surface** exported 285,014–594,998 Gaussians with SH3. The padlock now
had convincing thickness, and the mitten acquired a thumb. The strawberry
and wool looked washed out on the far side. The shell lacked an open
interior and the underside of the rock was pale and flat. These observations
motivated the hue transfer, occlusion estimate and description experiment.

**Transport** exported 743,230–980,000 Gaussians with SH3. The strawberry
retained more red on its reverse side. The shell had a distinct interior.
The language model invented finger anatomy and extra openings in its
captions. The image generator produced two thumbs on the mitten and hollow
tubes where the pinecone needed scales. The rock still had an abrupt, dark
plane underneath. These errors motivated a direct prompt and additional
image synthesis conditioned on a four-view render.

**Orbit** exported 248,846–594,998 Gaussians with SH3. The integrated
circuit had two rows of pins, and its grade rose from 36 on Surface to 59.
The mitten looked like a hollow tube without a distinct thumb. The bee still
had poorly resolved appendages. The additional views raised the batch mean
while leaving the weakest grade one point below Surface. Image editing,
camera direction and surface relief changed together. Their individual
contributions remain uncertain.

**Air** exported 233,070–595,000 Gaussians with SH3. Its weakest grade
rose to 26, with three ties. The image had two keyways, missing or
overlapping insect anatomy and pins on adjacent edges of the chip. The
pinecone turned pale gray on one side, and the mitten still lacked a
distinct thumb. Two captions exceeded the token budget. The orchid and
rock used the original text plus the same studio brief. These errors
motivated testing direct conditioning, a continuous silhouette fit and
a color prior from the generated photograph.

**Elastic** exported 276,889–595,000 Gaussians with SH3. It tied Air for
the highest minimum in the first six runs and improved the mean by 5.7
points. The padlock had a clearer keyway, the strawberry had more distinct
seed pits and the chip had two opposed pin rows. The mitten still had no
thumb. The rock still had a smooth cut face, and the shell looked closed.
The outline solve can refine boundaries of visible structures. It does
not supply missing parts or reconstruct the far side. The last two
reconstructions resumed from their original conditioning images after
a worker interruption.

**Weave** exported 296,470–595,000 Gaussians with SH3. Each of its
ten independently generated studio images had the same SHA-256 digest
as the corresponding Surface image. The comparison therefore holds the
input images fixed. It changes shape inference, multi-view fitting, color
continuation, lighting, relief and footprint orientation. The strawberry
improved by 15 points, the rock by 10 and the mitten by 6. The perfume
bottle fell by 7. Matched close-ups show stronger shell texture but less
regular knit stitches. The bee still has ambiguous leg and wing attachments,
and the shell lacks a visible pearly interior. A worker interruption after
five intermediate reconstructions was recovered from those saved arrays
and the ten original studio images.

**Atlas** exported 267,788–595,000 Gaussians with SH3. The generated
mitten has a distinct thumb and cuff. The chip has pins extending along
extra edges, and the shell is open but has a bulky, curved profile.
The strawberry is red in the synthetic photograph and pale over much
of the reverse surface. The conditioning and reconstruction stages were
interrupted. They resumed with the same jobs and retained their completed
images and exports. Each case produced one final PLY.

**Loom** exported 284,723–1,091,131 Gaussians with SH3. Across the ten
fits, mean absolute silhouette error fell from 0.0748 to 0.0620. None of
the islands passed the contact test. The bee gained fibers even on its
wings. The cuff and thumb became visible but the mitten lost knit detail
and color toward the back. Several pins ended in hairlike streaks. The
shell resembled a coiled shell with a deep opening.

**Fold** exported 309,636–1,101,279 Gaussians with SH3. Eight studio
images matched Loom's by digest. The profile brief changed the bee and
the integrated circuit. The bilateral fit ran on both and accepted only
the bee. A view from below shows four projections per side. The wings
are less hairy, and the mitten and strawberry retain more red on the
reverse side. The padlock shackle also acquired an unwanted brass cast.
The parent shell exited before the last two exports. Its surviving worker
finished the original jobs.

**Facet** exported 305,757–1,099,674 Gaussians with SH3. The generated
front of the shell shows a broad pearly interior. Its reverse still
tapers to a narrow base. The fitted bee has three long projections
per side, but an indistinct face. Mean displacements from the normal fit
ranged from 0.0255% to 0.0733% of object extent. The chip's pins remain
short on the far side. A GPU allocation failed before the first photo
was created. The original requests ran after the prior worker exited.

**Prism** exported 268,057–974,110 Gaussians with SH3. Seven studio images
matched Atlas by digest. The three changed images are the three cases
with the largest gains over Atlas. Prompt framing, shape and radiance fitting
changed together. The bee now shows three paired legs and the chip has
two rows of pins on opposite sides. The shell is open but still rounded.
The mitten shows a dark break around the tip, the shackle is tinted, and
the strawberry has a pale area around the reverse. Compared with Atlas,
the 33-point drop on the mitten offsets much of the improvement elsewhere.

**Fusion** exported 248,406–1,124,401 Gaussians with SH3. Nine of the
ten generated images matched Facet. The chip is now a small board with
upright pins. Depth agreement added only 3,200 samples on the translucent
bottle and 669,712 on the shell. The additional surface density preserves
the unusual tapered base of the shell and the flat cut in the rock.

**Echo** exported 279,998–989,729 Gaussians with SH3. The overhead
photograph produced a fan-shaped scallop with a fluted outer edge.
The back remains dark. The shackle looks more neutral. The strawberry
has the largest mean magnitude of the learned pigment correction at
0.0748 before scaling. Its reverse is still pale.

**Stereo** exported 304,043–1,002,322 Gaussians with SH3. Each generated
sheet measured 1,254 pixels per side. The first view had the largest mean
registration weight in all ten cases. For the mitten the first view averaged
0.0763 over the image, compared with 0.0046–0.0111 for the other three.
The reverse sides of the strawberry and pinecone were pale, and the shell
appeared closed. The reviewer found a web of fibers just inside the mitten's
rim, along with a sharp seam between areas of different color and a loss
of knit definition. Interrupted jobs resumed from the saved input images.
Each job produced exactly one PLY.

**Concord** exported 260,631–983,986 Gaussians with SH3. The strawberry
retains more color on the far side. The reviewer identified a plug inside
the cuff and a slit through the ribbing, a distorted keyway underneath the
padlock and opaque wings on the bee. The integrated circuit rose from 50
to 61, but the cuff kept the minimum at 28. The last four jobs resumed
from their original images after a worker interruption.

**Turntable** exported 256,610–1,000,855 Gaussians with SH3. The edited
poses had mean registration weights ranging from 0.055 on the padlock
to 0.312 on the pinecone. The strawberry retained more red across the
back, while the undersides of its leaves were pale. The bee still showed
a bright streak along the back and opaque wings. The shell appeared
closed in the three diagnostic views. The padlock had the lowest grade
at 25 and no clear keyway in the diagnostic views. The extra guidance
did not raise the batch minimum above that of Concord.

**Lens** exported 1,559,708–1,988,139 Gaussians with SH3. Its reference
photographs measured 1,312 × 1,199 or 1,536 × 1,024. The first attempt
at obtaining references encountered a square-image validation check
before any input had been saved. The single-view path now accepts
rectangular responses. Four separate image edits per object retained
more of the strawberry's red color and the directional finish of the
padlock. The reviewer found six attached legs on the bee, but opaque wings.
The keyway had intersecting plug outlines, and the mitten again had
a visible plug inside its cuff.

**Mosaic** exported 314,584–1,567,262 Gaussians with SH3. Its ten local
photographs matched Echo's by digest. The transmission fit modified
161,752 splats on the bee and 328,189 on the bottle. The wings and glass
look darker. The fruit continues to lose most of its color on the back.

**Aperture** exported 840,759–1,544,007 Gaussians with SH3. The generated
views showed a clear keyway and a recessed cuff. A depth render of the
initial fit showed an actual depression behind the ribbing. The padlock
rose from 50 on Lens to 72, and the mitten improved from 27 to 50. The
chip had short, nearly flush contacts. Its grade fell from 60 to 35.
Image editing resumed after interruption using the existing poses and
completed edits. No finished PLY was regenerated.

The camera recovered for the chip pointed almost
straight down. Its vertical component was 0.99, and the accepted symmetry
plane had a normal aligned to the camera at 0.98. A top-to-bottom reflection
can copy the flat upper package over the underside. For Lens those values
were 0.77 and 0.63. The experiment changed both the
studio image and the fit. It cannot establish the effect of symmetry alone.

**Dye** exported 325,414–1,566,631 Gaussians with SH3. All ten freshly
generated photographs matched Mosaic by SHA-256. The mean absolute color
adjustment was greatest on the strawberry at 0.0360 on a unit RGB scale.
The reverse surface became redder but retained a broad yellow patch.
The pigment adjustment was zero on the integrated circuit and the rock.
After an interruption the last five jobs continued from their original
photographs. Compared with Mosaic, the strawberry rose from 43 to 50
while the bee fell from 58 to 43. The minimum stayed at 43.

**Vista** exported 637,982–884,865 Gaussians with SH2. The inferred
camera on the chip had a vertical component of 0.24. The fitted symmetry
plane had a nearly horizontal normal. Both rows of pins projected well
below the package. Its grade increased from 35 on Aperture to 61 and
the bottle rose from 50 to 62. The shell fell from 60 to 50. The
lowest grade was 49 on the mitten. All six edited views showed red
knitting, but the PLY retained a pale band across the reverse side.
One interrupted worker resumed from the two completed initial shapes
and previously saved views.

The existing optical flow test downweights a patch when its color
disagrees with the edited photograph. A diagnostic using colors observed
in multiple edits flagged 47% of one mitten projection for recovery,
and less than 1% of each chip and padlock projection. A separate test
of a three-layer sheet used bright and dark bands with normal-incidence
transmittance targets of 80% and 9.4%. The previous opacity fit gave
58.0% and 0.01%. The new path-length fit gave 83.2% and 9.0%. These
diagnostics do not contribute to the ten grades.

**Spectrum** exported 773,515–1,264,571 Gaussians with SH2. The
mitten regained its red color, with a softer stitch pattern opposite the
studio camera. The bee improved from 60 to 66. To check transmission,
I measured the fraction of pixels with opacity over 95% among pixels
classified as thin sheets in three fixed views. The fractions were
62%, 27% and 30% for Vista and 9%, 1% and below 1% for Spectrum.
Occlusion by the body can also increase these fractions. The wings
showed a network of veins but also dark speckling. Glass and the chip
dropped from 62 and 61 to 50 each. The mitten and shell also scored 50.

**Parallax** exported 702,218–1,084,491 Gaussians with SH2. The
padlock had a visible keyway but a distorted outline around the opening
and additional marks on the back. The mitten regained its saturated
color but still lost knit definition. Among the nine valid grades the
largest decline from Spectrum was the mitten, from 50 to 28. In a
separate diagnostic, adding a paired-view loss reduced mean absolute
color disagreement on a noisy synthetic sphere from 0.00835 to 0.00773.
That result did not predict a higher minimum on the prompt set.

**Vault** exported 1,368,546–1,788,963 Gaussians with SH3 and eight
individual edited views per case. The camera setup included both sides
of the thinnest axis. The shell rose from 50 on Spectrum to 60, the chip
from 50 to 66 and the mitten from 50 to 62. The bottle remained at 50.
Its stopper was separate from the bottle in the studio photograph and
floated next to it in the reconstruction. The estimated depth of the
mitten opening was about 96% of its full length. Bright material at
the far end could make that recess look shallow. None of the ten
initial shapes met the criteria for depth adjustment, so this trial
does not measure the effect of that deformation.

**Bounce** exported 474,747–1,354,821 Gaussians with SH3. The bottle
stopper stayed seated, and the bottle rose from 50 to 61. The shell
rose from 60 to 75 and showed different inner and outer surfaces.
The chip fell from 66 to 60. The lowest grade was 59 for the strawberry.
Its seed cavities are visible but the skin texture breaks up at native
scale. Several generated views had sharper material detail than their
fitted counterparts. On one bottle view, mean registration confidence
over the estimated interior of the initial render was just 0.059.
The assembled-object brief, lighting, subdivision budget and generated
images changed together. This comparison cannot isolate the contribution
of indirect illumination.

**Lustre** exported 485,522–1,522,379 Gaussians with SH3. The rock
rose to 73 and the strawberry reached 60. The shell dropped from 75 to
26 and the mitten from 61 to 28. In the preliminary shapes the shell
had a large folded projection at its narrow end and the cuff contained
a rounded obstruction. Both were absent from the corresponding studio
images. The shell had a mean silhouette discrepancy of 0.137 after
registration, compared with 0.083 on Bounce. Local fitting of the
reflections did not resolve these construction errors.

**Anchor** exported 1,050,853–1,356,282 Gaussians with SH3.
RMS disagreement in RGB across overlapping camera views ranged from
0.045 on the mitten to 0.082 on the glass, using 0–1 channel values.
The glass facets were sharper, and the bottle rose by one point from
Bounce to 62. The strawberry showed a recess at the center of its
leafy cap in the initial image and in the reconstruction. The shell had
a sharp bend near its hinge. The grade of 50 there accounted for most
of the weighted difference from Bounce. The camera changes and new
conditioning images make this a comparison between complete pipelines.

**Glaze** exported 1,158,899–1,483,835 Gaussians with SH3. The bee
reached 67 and the orchid 74. The shell had a continuous side profile
and returned to 61. The mitten was open at the cuff but the other end
had a deep indentation with a pale edge. One edited view presented it
as another cuff. Both the indentation and pale bands were visible on
the preliminary splats, before the color separation step. A single
grade of 28 brought the weighted score down to 50.33.

**Chisel** exported 1,029,185–1,340,429 Gaussians with SH3. Incorporating
surface slope predictions from eight photographs coincided with
the highest grade for the rock at 84. The shell and padlock reached
75, the mitten rose to 67, and the integrated circuit was the weakest
at 59. The mitten retained its thumb and showed a closed tip. In a
close-up, stitch structure was visible but fine strands blurred together
in places. The pilot on a tilted plane checks the sign of the perspective
correction. The full trial changed the initial photographs too.

**Duet** exported 503,726–1,367,921 Gaussians with SH3. The
integrated circuit rose to 71 and the orchid and shell each reached
75. The bee fell to 28. Some leg segments appeared disconnected.
The inferred camera directions were only 7 degrees apart for the bee
and 3 degrees apart for the shell, despite clear differences in the
generated images. Across the ten cases the separations ranged from
3 to 61 degrees.

The independent reviewer reported one transcription error in the first
selector's output reminder. It omitted the initial A when specifying the
letter range. The list of ten images was complete. The selector returned
each of A through J once and the rubric script validated the result.
The published aggregate includes that grade. There was no repeat.

**Dolly** exported 1,109,025–1,397,827 Gaussians with SH3.
The integrated circuit improved from 59 on Chisel to 63. The
mitten again showed a cavity at the tip, clearly visible in end-on
views. Its grade fell from 67 to 27. Most studio images of the
mitten shared a similar diagonal pose, including several that yielded
a closed tip. Matching nearby views cannot by itself tell which
end should be hollow.

**Cadence** exported 1,028,192–1,337,072 Gaussians per asset with SH3.
Only the integrated circuit had sufficient periodic structure to activate
spacing correction. Its peak contained 59.8% of the measured energy.
The mean adjustment was 0.047% of object length. Its grade rose from
59 to 61. The bee and mitten each scored 60. The change in grade cannot
be attributed to spacing alone because the normal estimator and the
conditioning photographs also changed.

**Mineral** exported 1,030,000–1,351,243 Gaussians per asset with SH3.
The integrated circuit rose from 59 on Chisel to 67, while the shell
matched its 75. The mitten fell to 29. The thumb and cuff are visible
in the overview. End-on views 031–033 show a rounded tip, so those
renders do not establish the same open-tip defect observed in Dolly.
The bee has uneven, foreshortened appendages and scored 50.

**Compass** exported 1,058,102–1,329,833 Gaussians per asset with SH3.
The inferred directions were 171–178 degrees apart, compared with
3–61 for Duet. These are model predictions, not verified camera poses.
The bee rose from 28 on Duet to 61. The lowest grade was 60 on the
strawberry. A blue and white patch appeared on the mitten thumb. It
was absent in both conditioning images but present in the preliminary
renderings and two subsequent edits. Independent camera edits can
reinforce errors from their common input.

**Weft** exported 1,729,380–2,007,707 Gaussians per asset with SH3.
The strawberry and mitten each reached 68. The chip fell to 27. It
had two notches at one end and a bent outline across the middle.
The accepted bilateral fit had quality 0.614, compared with 0.900 on
Chisel and 0.979 on Compass. Adding texture resolution did not prevent
an error in the earlier geometric reconstruction.

**Alloy** exported 1,209,978–1,537,021 Gaussians per asset with SH3.
The mitten and strawberry both reached 71. The mean matched Chisel
but the minimum was one point lower. Median predicted metalness was
1.00 on the padlock, 0.42 on the bee and 0.62 on the glass bottle.
The estimates can confuse a glossy dielectric with a conductor.
The fifth mesh exhausted GPU memory at the handoff from PyTorch
to CuMesh. The runtime now releases unused PyTorch blocks at this
point. It completed that job with the same seed and initial photograph
and retained the four completed PLYs without resampling.

**Polar** reached 60 on the chip. The silhouette check accepted
the chip with a change of 0.8% and the bee with 2.7%. It cannot
establish the effect of rejecting a weak fit. The orchid fell to 35.
Without the colored pose guides, the generated views could differ
in their placement of the surface features.

**Snell** exported 1,209,974–1,546,585 Gaussians with SH3. The
integrated circuit reached 83 and the orchid 75. The bee scored 27
and the mitten 30. The bee’s appendages are difficult to distinguish
from multiple angles. The result on the glass bottle was 62, one point
above Alloy. The large variation between subjects left the weighted
score at 49.89.

## Interpretation

Across 38 complete trials, Compass and Cadence share the highest
minimum of 60. Compass scored 65.4 on average and 63.78 weighted,
compared with 63.4 and 62.38 for Cadence. Chisel leads on weighted
score at 64.11, with a minimum of 59 and mean of 66.3. All three
use API-generated images. Compared with Control, Chisel
improved the minimum by 43 and the weighted score by 30.82. Echo had
the highest minimum among fully local methods. Mosaic has the highest
local weighted score. The difference in weighted score is 0.05 points,
small compared with the changes in individual grades. Between Echo and
Mosaic the bee rose from 44 to 58, but the strawberry fell from 52 to
43.
The generated images came from different models and changed from run
to run. The measurements cannot isolate the effect of the API alone.

For Echo relative to Control the mean
improved by 14.6 points and the minimum improved by 28. Relative to Prism,
the mitten rose from 27 to 60 and the shell from 35 to 50. Echo’s weakest
case is the bee at 44. Its lower appendages still merge in some
views. The Qwen images alone do not explain the difference between the
two runs. Reconstruction and pigment fitting changed as well.

A local vision-language pilot identified a missing thumb
but incorrectly proposed separate fingers as well. That edit was excluded
from measured runs.

The original Compass and Chisel PLYs remain available locally. The other
36 complete batches were retired after verification to free storage.
Their grades, hashes, previews and generation receipts remain in the local
experiment directory. The temporary orbit videos and full-resolution
frame sequences for 36 retired batches were removed after verification.
Their contact sheets and grading records remain available.
