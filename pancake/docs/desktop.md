# Stack your photos in Pancake Stacker

[Install Pancake Stacker](install.md), then open the desktop app.

## Make a focus stack

1. Shoot the same composition at several focus distances so every part you want sharp is in focus in at least one frame. For a first stack, use a stationary subject, consistent lighting and exposure, and a tripod if you have one.
2. Click **Open files…** and select two or more frames, or use **Open folder…** to add the originals directly inside one folder. Start with JPEGs or TIFFs of the same dimensions. Use **File → Recent folders** to reopen a folder.
3. In the **Stack** inspector, leave **Parfait** selected and click **Start stack**. The result appears in the viewer when processing finishes.
4. Click **1:1** to check fine detail and **Fit** to see the whole image.
5. Open **Export** for the finished result. Confirm its filename and destination and export a **16-bit TIFF** for editing. Choose **JPEG** for a smaller file to share.

## Open a recent project or sample

In an empty tab, the top half of the first tile opens files and the bottom
half opens a folder. Scroll through recent folders and saved projects, newest
first. Each thumbnail shows the latest available stack or a source photo.
Select a folder to import its current photos or a project to resume its saved
settings and results. **File → Recent folders → Clear recent history** removes
both kinds of shortcut and leaves your files alone.

If a card says **Preview unavailable**, you can still open it. A saved
thumbnail can also remain visible after you disconnect a drive. Check the
status under the name. For folders with the same name, look for the parent
folder or open **Details** to compare locations.

Right-click a card, choose **…**, or focus it and press **Shift+F10**.
Reconnect a drive and choose **Try again**, or use **Locate folder…** or
**Locate project…** after a move. Pancake replaces the shortcut only after
the new location opens. **Refresh thumbnail** updates the picture.
**Remove from recents** leaves the files in place. Choose **Undo** to put
the shortcut back.

If a folder contains unreadable photos, check which frames were skipped
before stacking. If all the photos are in subfolders, use **Import bracket
folders…**. If you need a previous export, use **Open files…**. When a
project opens with missing photos, use **Relink originals…** and choose
the folder that now contains them.

Sample stacks come last. Look for the sparkle in the corner. Hover over
a card or focus it with Tab to see **Sample**. Press Enter or click to
download the photos in capture order, then choose **Start stack**.
You can also choose **File → Open samples…** from a working tab.

Pancake fetches the catalog and sample covers online. Only the selected
sample’s originals are downloaded. Desktop keeps them in the local app
profile so you can reopen a saved sample project. Local files and projects
remain available when the catalog is offline. After a failed download, use
**Retry download** to try the selected sample again.

If a save fails, leave the tab open. Free up space or check write access,
then retry the save or choose another destination. Use **Details** to see
the underlying error and copy it for a bug report.

## Work on several brackets

**Open folder…** and **File → Recent folders** open a separate bracket when the current tab has work. Both skip subfolders and recognized Pancake exports. **Add photos…** adds individual files to the current bracket, including a previous export you explicitly select.

Choose **File → New stack** or **+** beside the tabs to open a blank bracket. Each tab keeps its own photos, settings, and results. Use **×** to close a tab.

While a stack runs, switch to another tab or choose **+** to open a new one.
Choose **Queue stack** to submit that tab’s photos and settings. Pancake runs
one stack at a time in submission order. You can keep working in other tabs.
Select a **Stacking** tab to see progress, pause, resume, or stop it. Choose
**Stop** in a **Waiting** tab to remove just that request. Each result appears
in its own tab. If a tab says **Failed**, select it to see what happened.

Keep the window open until the stacks finish. To save a queue for later,
use **Batch**.

Choose **File → Import bracket folders…** and pick a parent folder with one
subfolder per focus sweep. The **Batch** inspector opens with the imported
stacks selected and explains which folders were skipped. Uncheck any stacks
you want to leave out.

Click **Stack 3 projects** (or the count shown) to start, or **Save for later**
to stage the selection.

To stack your open tabs, open **Batch** and click **Stack all 3 tabs** (the
number reflects your open tabs). Before the first run, **Ready to stack**
lists the included frame count and method for each ready tab. Each becomes
a separate stack. You can stay on the tab you're viewing.

**Stack 2 of 3 tabs** means one tab isn't ready. Use **Choose projects…**
to review the brackets or select a subset. Empty tabs are skipped. If jobs
are waiting, **Add 2 tabs and resume** runs the waiting jobs first, then the
new stacks in tab order. A waiting tab won't be queued twice.

Batch checks the included photos as it processes each
bracket. You can look at another project while a stack runs. **Pause after current** finishes the active stack. **Stop current stack** stops it at a safe boundary and puts it back in the waiting queue.
Click **Resume batch** to continue. If you close Pancake during a stack, its
row shows that it was interrupted and it starts again on resume.

**View result** opens that job’s exact render, including when its project tab
was closed. Use **Export finished stacks…** in Batch to choose one folder,
format, and precision for the finished jobs awaiting delivery. File names
include the first source's name, the render timestamp, and the job number. Pancake numbers new copies when a
name is taken and records each successful write on its job. Cancelling leaves
the files already saved in place. A completed stack is available
to export even if it used fallback alignment or could not find a common crop.
Batch shows those warnings beside the bracket. If a file prevents a stack,
Batch names it and proceeds to the next bracket. Use **Relink originals…**
for missing photos. Fix the bracket or remove the unreadable frame from the
filmstrip, then use **Retry** to queue it with its current photos and settings.
Click **Resume batch** when it is paused.
[CLI batch commands](cli.md#work-with-projects-and-queues)

Use **File → Save project…** or **Ctrl+S** (**Cmd+S** on macOS) for the editable bracket. Use **File → Open project…** to resume it. The project keeps source links, processing order,
exclusions, settings, saved renders, and the edit history when saved from
Retouch. Keep the project and its original photos together when you move your
work. Use **Relink originals…** and choose the folder containing the originals
if Pancake needs their new location.

Finished images are cached locally at capture resolution. If a saved image
is missing from the cache, choose **Rebuild result** to recover it using the
verified originals and recorded alignment. For older results without recorded
source identities, choose **Restore settings to render again**.

**Results** names each stack by its completion time in UTC. Hover over a result
to see the settings that produced it. Screen readers can read the same settings
from the result button. On a narrow screen, use the **Results** tab to return to
saved stacks, including ones whose images are unavailable on this device. Select the clock icon beside a result and confirm
**Restore settings** to load its settings, frame order, and exclusions. Press
**Cmd+Z** on macOS or **Ctrl+Z** on Windows and Linux in the Stack workspace to
return to the settings you were using before the restore. The same shortcut undoes the last source edit.

Use the **×** inside a result's tab and confirm **Delete** to remove that result
from the project. Save the project to record these changes in its workfile.

## Work with the keyboard

Use Tab and Shift+Tab to move among visible controls. Press Enter or Space
to activate a button, use arrow keys in choices and the filmstrip, and
press Escape to close a menu or dialog. Press ? to open the shortcut list.
Hover over a button to see its name. Screen readers announce the same names
in the desktop and browser workspaces, including for icon-only buttons.

Press **Ctrl+Tab** for the project tab to the right or **Ctrl+Shift+Tab** for
the tab to the left. Hold either shortcut to keep moving in tab order.
At either end, navigation wraps around. Use Control on macOS too.

In the desktop app, press **Ctrl+W** (**Cmd+W** on macOS) to close the selected
project tab. Press **Ctrl+Shift+W** (**Cmd+Shift+W** on macOS) to close the
window and all its project tabs. Pancake asks for confirmation even if every
project is saved. Choose **Keep working** or press Escape to leave the tabs
open. Once you confirm, the tabs won’t reopen on the next launch. Saved project
files and queued stacks are kept.

**Open project…** also opens older settings saved as JSON. Use
**Save project…** to save the opened bracket as a Pancake project.

## Watch a stack build

The status shows what Pancake is doing, such as **Checking frame 1 of 8**,
**Aligning frame 3 of 8** or **Blending frame 3 of 8**. The filmstrip marks the
active source. Pancake may visit frames out of order while choosing an
alignment reference. The progress bar tracks the work completed.

The live composite uses the same **Fit** and zoom controls as the source.
Scroll over a detail to zoom, drag to pan, or use **+**, **−** and **1:1**.
New previews keep your zoom and position, even after **Hold preview** and
**Back to live**. Large stacks use a reduced-resolution preview, so zooming
in can look softer than the finished image.

**Start stack** checks that included files open, checks their dimensions,
and records alignment outcomes. If a file
cannot be read, use **Exclude and retry** to rerun with the other originals. Relink or replace the unreadable photo if you need it in the stack.
When a fit is uncertain, Pancake shows the placement it used. Auto can use a
nearby verified frame's placement across a short gap. On long Parfait stacks
with automatic reference selection, Pancake can check up to two later frames to
recover a missing placement. The blend keeps your chosen order. On the finished result,
the status below the viewer summarizes alignment or coverage findings.
**Partial blend** shows how many frames or groups the image includes.
An area can look softer until its sharpest source arrives and the final
contrast pass runs. **Check alignment** means at least one included frame
has an unverified placement. Check thin edges for doubling in the result.
Click **Hold preview** to freeze the image or click a thumbnail to pin
that source. Use **Back to live** to catch up or open the finished result.
**Pause** pauses processing at the next safe boundary. When the finished stack
is selected, use **Export result…** or **Stack again** in the Stack inspector.

## Export results

Select a named result under **Results** and open **Export**. The export sheet
shows the selected artifact. Use the export button on a result row to export it while viewing an original.
Wiggle shows the first frame of the exported animation. Closing the sheet
returns to the previous workspace view. Enter a filename, choose an export
folder for the first delivery, and review the format and effective precision. The suggested filename starts with the first original’s filename stem and includes the result’s completion timestamp.
Pancake remembers the last successful destination. For a
fused image, TIFF and PNG offer 8-bit and 16-bit output, JPEG offers adjustable
quality at 8-bit, and OpenEXR writes 32-bit float linear sRGB. The first included
frame determines the stack’s RGB space. Pancake converts frames with a different
ICC profile before blending and embeds the resulting profile in RGB PNG, TIFF,
and JPEG files. Untagged integer images are treated as sRGB, and untagged float
images are treated as linear sRGB.

Previews convert tagged images to sRGB for display. Rendered PNG, TIFF, and JPEG
carry supported capture and attribution fields from the first included JPEG,
PNG, or TIFF, including camera, date, artist, and copyright when present.
Pancake omits GPS, raw-development instructions, and source XMP/IPTC packets from
the new image. Retouched exports use the supported fields from the stack’s base
image.

A result with depth also offers **Relative depth map** and **Wiggle animation**.
The depth PNG uses the fused image to guide interpolation near visible edges.
The depth file is a 16-bit grayscale PNG in the result's crop. White represents
the first focus plane. A Wiggle animation is a looping PNG that uses the current
magnitude, speed, and pivot. Wiggle exports support results up to about
8.4 megapixels per frame. Use an image viewer with animated PNG support to play
the export.

When a result retains per-pixel source data, you can export **Source attribution**.
Its 16-bit RGB data PNG records the dominant frame for each output pixel,
Parfait's contribution weights when available, and the registration back to
the ordered originals. Read the raw samples and embedded PNG metadata to use
the data in other tools. [Source attribution file format](export-plan.md#source-attribution-file).

At an existing filename, choose **Keep both** to save a numbered copy, or
**Replace** to update the existing file. Successful exports show the written
file on the result. Use the reveal action to open its location. If an export
fails, adjust its choices and retry from the same sheet. If you replace the
only recorded file for an earlier result, that result needs delivery again.

**Export all…** writes the project's fused results with one folder, format, and precision. Save the project to keep its editable settings and original links. Export a TIFF, PNG, or JPEG to get a shareable image.

Closing a tab with undelivered renders offers **Save project and close…** or **Export and continue**. **Keep working** and Escape return to the project. For unsaved Retouch work, **Save project only…** keeps the editable projects, and **Save and export…** also offers the remaining fused images.

## Inspect result depth and motion

Select a result and use the buttons in the upper-right corner of the viewer.
**Stacked** shows the fused photo. **Depth map** shows predicted relative
depth.

**Wiggle** renders a circular camera move at the result's full pixel dimensions.
**Magnitude** adjusts the amount of movement and **Speed** adjusts how quickly
it loops. **Pivot depth** sets the depth the camera keeps centered. A pivot of
0% looks at the first focus plane and 100% looks at the last. The motion
preview estimates newly exposed background from visible parts of the photo.
Use the export sheet to choose the fused image or one of its available
diagnostics.

## Browse sources and adjust the workspace

The filmstrip shows source frames in processing order. Hover over a thumbnail
for a temporary preview, or click to keep that frame in the viewer. The viewer
returns to the previous image 100 ms after you move off the thumbnails. Use the
arrow keys to step through frames.

Pancake prepares nearby photographs in the background at the size they
occupy on your display. You can hover before a thumbnail appears. If the
photo is still loading, the viewer names the frame under the pointer and
shows it as soon as the preview is ready. Recently viewed thumbnails stay
available when you scroll back. Zooming past
**Fit** loads more detail for the area in view. Stacking and export still
use the full originals.

Point at a detail in a source, live preview or result and scroll to zoom in or out around
that point. A wheel step changes zoom by about 4%. Scroll lightly on a trackpad
for finer adjustments. Drag to pan. Use the controls in the lower-right corner
of the viewer. **Fit** recenters the whole image, **1:1** shows actual pixels,
and **−** and **+** change the magnification.

Click to select one frame, Shift-click to select a range, or Ctrl-click
(Command-click on macOS) to add or remove individual frames. Shift-click back
toward the anchor to shorten a range. To deselect a block, toggle off one end
and Shift-click the other. To remove a frame from the project, right-click
its thumbnail and choose **Remove source**. The filmstrip marks excluded
frames and shows how many frames are included.

**Start stack** uses all included frames by default. When two or more frames
are highlighted, choose **Stack all frames** or the option showing the number
of selected frames. The selection applies to this render and leaves the
project’s inclusions and order intact.

**Align images** is checked by default. Pancake uses shared detail to choose a
geometric model for each frame and refines the fit at high precision. **Crop to
alignment margins** is also checked by default and keeps the largest rectangle
shared by the frames. Clear it to keep the full canvas. Clear **Align images**
to stack without automatic registration or its default crop.

Pancake chooses the reference automatically and uses the whole image. A loaded
recipe can supply a reference or constrain alignment to a smaller region.
[CLI alignment settings](cli.md#choose-settings)

Pancake Stacker starts in the graphite theme. In **Preferences**, you can choose the
light theme or enter an accent as a six-digit color such as `#dabb91`. Pancake Stacker
adjusts the displayed shade for contrast and saves your original choice. The
default accent is white.

## Review bracket and stack quality

Start with the finished stack. Zoom in on edges that matter in the final
photo, such as an eye, an antenna or a wing vein.

| What you see | What to do |
| --- | --- |
| Clean subject edges and the blur you intended | Check the crop at delivery size and export. A warning alone needs no repair. |
| A stray edge or halo in one spot | Compare nearby originals. If one has clean detail there, use [Retouch](#retouch-a-finished-stack) on that spot. |
| Repeated or shifted edges across the subject | Keep the result for comparison. Try another stack without a visibly displaced frame if other frames cover its focus plane, or try a [different alignment reference](cli.md#choose-settings). |
| No original has the detail you need | A different alignment cannot recover an uncaptured focus plane. Consider a new sweep. |

Select the warning by **Export result…** or open **Review** or **Quality…**
under the viewer. They describe the selected result, even if you later change
the filmstrip. **Guide** explains the measurements and how to act on them.

**Placements** opens first when there are alignment warnings. A **provisional
fit** means Pancake used a placement it could not verify. **Kept in place**
means the frame stayed at its original position. Both can contribute. The
count tells you how many frames to check. Open **Show frames** on a group to
see the original numbers, filenames, reasons and available references.
A crop or coverage warning concerns the edges of the canvas.

**Compare** pins that original next to the stack. Zoom and pan to a detail
you care about. Step through nearby originals with the arrows or use **Ref**
to compare the listed reference. **Source** opens just the original.
**Done** ends the comparison. You can compare placements even when Pancake
could not retain the blend weights.

**Frames** lists the entire sweep. **Sharpness** measures sampled fine
contrast from 0 to 100. Compare frames within the sweep. Background blur and
texture affect the reading. For Parfait, **% dominant** is the share of
covered sample points in the crop where that frame had the largest blend
weight. A small share can cover a fine hair. Other frames can contribute
at the same point. When weights are available, try these checks.

- In **Compare**, **Show share** (**Map** on a phone) highlights where the
  pinned original led the blend. The blocks show approximate coverage on a
  grid of up to 128 × 128 samples. **Leads here** (**Here** on a phone)
  switches to the frame that led most often in the visible part of the crop.
- For an exact pixel, use [CLI pixel inspection](cli.md#review-source-quality)
  or export the source attribution map.

**Areas** lists weak detail, possible movement and local brightness changes.
**Inspect** centers and outlines a finding. **Detail** compares the original
with the strongest sampled fine detail there. **Leads** compares the local
blend leader when known. For a change between frames, compare the named pair
as well. If a defect is visible and a usable source exists, **Retouch area**
opens the same rectangle as a selection. The review never excludes frames
or requires a repair before export.

**Weak focus** means the samples picked up a broad transition but little
fine detail throughout the sweep. A soft background next to a sharp
outline can trigger this check. Look along the outline before painting.
The suggested frame had the strongest sampled fine detail in that cell.
It may still be blurry or have little influence on the result.
A brightness change is measured against the adjacent frames. Exposure fusion
brackets can have intentional differences in brightness.

## Retouch a finished stack

1. Select a finished result and open **Retouch**. The source stays on the
   left and the edited result stays on the right. A fresh stack loads the
   first original automatically.
2. Point at a defect in either pane. Hold **G** and move the pointer to let
   Pancake choose a source for each location. Release **G** to keep the
   chosen frame. You can also hold **Shift** and scroll through originals,
   or click a numbered frame below the viewer. If you change your mind
   while a photo loads, Pancake goes to your latest choice.
3. Scroll to size the brush. Matching circles mark the same spot on both
   images. Paint on either side to edit only the result. Hold **period** or
   **backslash** to see the automatic stack on the right. Release the key
   to resume editing.
4. **Save** keeps the editable project. **Export edited photo** creates the
   finished image.

**Choose what to copy.** Hover over a brush icon in the top bar to see its
name. **Detail** starts selected. It compares the edges in both panes.
Where a narrow feature is clearly sharper in the source, Detail can copy
the source color and brightness across the feature and its edges. Try
brushing over an antenna against a dark background. The brush can restore
its outline while protecting nearby parts of the stack that are sharper
than the source. Weak or conflicting detail may produce little or no change.

Choose **Texture** to transfer fine detail even where the source is softer,
while keeping the result’s local shading. Detail, Texture and Blend edges
keep repaired edges within the brightness range of the two images.
**Replace** copies the source pixels directly. **Blend edges** blends a
patch into its surroundings.
**Lighten** and **Darken** apply the source where it changes the result in
the chosen direction. **Brightness only** and **Color only** let you
transfer one part of the source’s appearance.

**Choose a source.** Pancake uses the stack’s alignment. Where the stack
records which frame contributed at the pointer, **G** compares that frame
and its neighbors. Otherwise it samples the beginning, middle and end of
the bracket. Under **Stack results**, choose **Before** to paint from the
automatic stack or select another result. Press **I** to identify a repair
at the cursor or **R** to reuse its source.

**Navigate and adjust.** Hold Space, Ctrl or Cmd over either image and
drag to pan or scroll to zoom at the pointer. Both panes move together.
In **Brush settings**, enter the diameter in image pixels and press Enter
or use the slider. **Detail scale** sets the neighborhood radius for
Detail, Texture and Blend edges. Detail always checks adjacent pixels and
uses at least two pixels for its wider comparison. At 1 px, only the finest
scale contributes to the edit. Open **Options** to adjust hardness, flow,
opacity and spacing or
enable **Pressure controls size** on a supported device.

**Limit a repair.** When a project or quality finding has a selection,
the brush affects only that area. **Overlay** switches between tint and
outline. **Refine** previews feathering at the displayed radius. Apply the
feather, grow or shrink the area, or cancel. **Export mask…** uses the
committed selection. **Clear** removes it.

**Work from the keyboard.** Focus the viewer. Left or Up selects the previous
original in the filmstrip. Right or Down selects the next one. Use Alt+arrows
(Option+arrows on Mac) to position the brush. Press Enter to start a stroke,
use the arrow keys to paint, then press Enter to finish or Escape to cancel.
Use **[** and **]** for brush size. The Undo and Redo arrows are on the
right of the brush bar.
Use Ctrl+Z or Cmd+Z to undo and add Shift to redo. Press **?** for
shortcuts. **Versions** lets you name and revisit revisions.

**Save** or Ctrl+S (Cmd+S on macOS) keeps the complete edit history and named
versions. Choose a destination on the first save. Later saves reuse that
confirmed location. Use **File → Save project as…** for a new copy. Earlier
workfiles open with their saved appearance, versions, and undo history. The
first save uses a new file in the repair-history format. **File → Recover
edits** opens the latest completed local checkpoint. While **Saving recovery
copy…** is visible, the newest changes may still be waiting for disk storage.
Recovery keeps sources used by the history, including undone strokes.
A frame you only browsed may need to be loaded again.

Use **Relink originals…** if a project cannot open because its photos moved.
While editing, **File → Relink multiple originals…** verifies the contents of
a group of files. **File → Relink original** matches one capture by content.

**Back to Stack** shows the automatic stack and identifies the available
edit. **Export edited photo** and the export button on the selected result
use the edited revision.
The export sheet identifies the revision and previews the flattened image or
the current **Selection mask**. Use **File → Export original stack…** for an
explicit unedited copy. The unsaved badge stays visible until you save the
editable project. [Browser saving](browser.md#save-and-export-retouch-edits)
describes the browser's local storage and download choices.

## Adjust a stack

**Parfait** first combines whole source pixels using focus evidence from nearby detail.
When no frame brings a surface fully into focus, Parfait looks for repeated
changes in brightness across neighboring rows and columns. This helps it
retain soft patterns such as wood grain. When the pattern differs strongly
in color from the current blend, Parfait limits its influence to reduce
ghosts from moving objects. Large patches of noise can also become more visible.

At the end of each stack or slab, Parfait also looks for faint, broad patterns
that line up in consecutive frames. It restores some of the brightness variation
from the clearer frame where the blend lost detail. For example, wood grain
may become clearer when the stack finishes. The correction fades gradually
near sharp outlines, missing coverage and large changes between frames.
A soft highlight can regain contrast when the blend already shows the same
shape. Very faint patterns visible in only one frame can still look smooth.

A sharp object can carry one frame’s grain into the blurred area around it.
Parfait reduces this difference on smooth backgrounds. It checks for fine
lines and repeated texture first to preserve details such as hairs and scales.
Inspect the finished stack at 100% to see these changes.

At overlapping edges, it uses local texture to limit how much neighboring
focus evidence a defocused area can borrow. It favors cleaner observations
to reduce colored fringes in the transition. Resolved outlines help suppress
defocused copies in the surrounding background. Nearby texture preserves tone
in small, smooth areas such as pores. Parfait checks how far color ramps
extend and gives diffuse edges less weight when there is little resolved
detail. This reduces bright fringes and dark shadow skirts.
The blend smooths source weights across gradual ramps to reduce striping.
The guide limits smoothing across abrupt edges.
In Advanced settings, **Kernel size**
adjusts the size of the focus neighborhood.

Choose **Exposure fusion** to blend frames taken at the same focus distance
with different exposures. **Pyramid levels** adjusts the blend in Advanced settings.

To split a focus stack into groups, open **Advanced settings** and turn on
**Use slabs**. Set **Frames per slab** and the number of frames neighboring
slabs share in **Overlap (frames)**. Overlap must be smaller than the slab
size. Pancake stacks each group in order and fuses the slabs into one image.
Pancake starts with slabbing off.

| If you see… | Try… |
| --- | --- |
| A shift, focus breathing, or a small change in viewpoint | Check **Align images**. |
| Uneven edges after alignment | Check **Crop to alignment margins** before stacking. |
| Different brightness across a bracket with the same focus | Choose **Exposure fusion** to blend the bracket. |
| A GPU processing error | Open **Preferences**, set **Processing device** to **CPU**, and try again. |

Both methods blend only the pixels each frame covers. Pancake centers frames
with different aspect ratios and preserves their shape. When a single frame
covers a pixel, the stack uses that frame's color. Areas with no source
coverage appear black. Use **Crop to alignment margins** to keep the area
shared by every frame.

When two **Auto** alignment references disagree, Pancake checks both fits
against the same visible detail in the anchor frame.

If the fits still disagree, Pancake checks matching detail in both
directions before applying a provisional shift. In long Parfait sweeps
it can follow small camera movements from one frame to the next, even
when the sharp detail has moved out of focus in the reference. This can
reduce the shared crop. If the measurements fail, Pancake can reuse a
recent verified placement or keep the original position.

Check flagged frames for double edges, especially around moving limbs
and antennae. Correcting camera shake cannot always bring parts that
moved on their own into the same position.

## File formats

Pancake Stacker opens JPEG, PNG, TIFF, BMP, OpenEXR, NumPy arrays (`.npy`), and supported DNG and Canon CR3 raw files. If your camera files fail to open, export the frames from your raw editor as matching 16-bit TIFFs and use those.

See [Export results](#export-results) for supported deliverables and precision.

### Work at capture resolution

Desktop accepts frames up to 110 megapixels and 32,768 pixels on either
axis. A bracket still needs enough working memory for its selected method,
alignment, and slabs. If your GPU cannot allocate the original-size image,
set **Processing device** in **Preferences** to **CPU** and run the same bracket. Pancake preserves the capture size, subject to the
alignment crop you choose.

Open a browser handoff with **File → Open project…**. Keep the original
files beside the project in their original relative folders, or choose
**Relink originals…** to point Pancake to their location. For
Retouch on large images, save the editable project to disk and choose
**Flattened image → 16-bit TIFF** for a full-resolution rendered copy.

## Lightroom Classic on macOS

1. Keep Pancake Stacker in a stable location. For a packaged `Pancake Stacker.app`, use **Applications**. For a local build, you can use the standalone `pancake-gui` executable.
2. Open Pancake Stacker and choose **Preferences → Install Lightroom plug-in**. Restart Lightroom Classic if it was open.
3. Select at least two photos in Lightroom Classic. Right-click the selection and open **Export**. Choose **Pancake Stacker (Originals)** for supported source files or **Pancake Stacker (With Lightroom Edits)** for full-size 16-bit sRGB TIFFs. Both commands are also available under **File → Plug-in Extras**.
4. Stack and export in Pancake. Use Lightroom Classic's **Import** command to bring the result back into your catalog.

After updating or moving Pancake Stacker, reinstall the plug-in from **Preferences** and restart Lightroom Classic.

Lightroom waits for Pancake to confirm that it opened the selection. If the handoff fails, check the error in Lightroom. For completed exports with edits kept in Pictures, the message includes the folder you can open directly in Pancake.

Send another selection to open a separate tab in the same Pancake window. If a stack is running or a dialog is open, the new tab opens in the background. **Originals** links directly to the files in your catalog.

**With Lightroom Edits** keeps each set of TIFFs in its own folder under `~/Pictures/Pancake Stacker/` by default. Reopen it from **File → Recent folders** or **Open folder…**. Saved projects link to those TIFFs. Delete a stack’s folder in Finder only when you no longer need its sources.

To save disk space, open **File → Plug-in Manager → Pancake Stacker** in Lightroom Classic and clear **Keep TIFFs in Pictures/Pancake Stacker after Pancake quits**. Future edited exports use temporary files until Pancake quits. This leaves previously saved folders intact.
