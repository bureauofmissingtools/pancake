import { PaneViewer } from "./pane-viewer.js";
import { VirtualRail } from "./rail.js";
import { ScoreExplanation } from "./score-explanation.js";
import { ScoreOverlay } from "./score-overlay.js";
import { RatingAutosave } from "./rating-autosave.js";
import { WorkspaceSocket } from "./workspace-socket.js";
import { ViewHistory, readEvaluation, restoreEvaluation } from "./view-state.js";
import { ACCENT_KEY, DEFAULT_ACCENT, applyAccent, rememberedURL, rememberURL, storedAccent } from "./appearance.js";

const splatsLink = document.getElementById("gaussian-splats-link");
const savedSplatsURL = rememberedURL("stackroom-splat-url");
if (savedSplatsURL?.startsWith("/splats?")) splatsLink.href = savedSplatsURL;
splatsLink.addEventListener("click", () => {
  rememberURL("stackroom-focus-url", location.pathname + location.search);
});

const $ = (id) => document.getElementById(id);
const number = new Intl.NumberFormat();
const date = new Intl.DateTimeFormat(undefined, {
  month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit", second: "2-digit",
});
const savedTime = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit", second: "2-digit" });
const viewUrl = new ViewHistory(window);
const tools = new Map();
const runStates = {
  running: "Stacking in progress", completed: "Stacking complete", completed_with_errors: "Stacking finished with failures",
  cancelled: "Stacking stopped", interrupted: "Stacking interrupted", error: "Stacking failed",
};
const unavailable = {
  outside_scope: ["No output for this scene", "Use Run stackers to add this scene to the evaluation."],
  pending: ["Output pending", "It will appear here when the stacker finishes."],
  failed: ["Stacker failed", ""],
  unfinished: ["Output unfinished", "This run ended before this output was available."],
  different_source: ["Dataset snapshot changed", "Run this scene again with the current source images."],
  missing_file: ["Output file missing", "Restore the saved TIFF or run this scene again."],
};
const catalogStages = {
  connecting: ["Connecting to Stackroom", "Waiting for live workspace status."],
  discovering: ["Finding local datasets", "Reading the configured dataset sources."],
  checking: ["Checking local files", "Looking for downloaded originals."],
  verifying: ["Verifying file checksums", ""],
  archive: ["Inspecting archive contents", ""],
  indexing: ["Building the scene catalog", ""],
  finishing: ["Finalizing the scene catalog", "Preparing the scene list."],
};

let scenes = [], visible = [], runs = [], scene = null, details = null;
let sourceIndex = 0, referenceIndex = 0, runId = "", stackerId = "", formKey = "";
let restoringView = null, runsLoaded = false;
let comparisonReference, comparisonHoldKey = "";
let sceneRequest, scoreRevision, stopping = "";
let startingRun = false;
let warmupTimer, warming = [];
let catalogRevision = -1, catalogLoading = true, lastDownload, rateTimeout, startingDownload = false;
let catalogProgress = { phase: "connecting" }, catalogNotice = null;
let catalogDatasets = new Map();
let outputLoading = false;
let runOptions = "", outputState = "", candidateState = "";
let candidateScore = null, candidatePreview = null;
let imageVersion = "";
const readyThumbs = new Map();
const panelImages = new WeakMap();
const HOVER_EXIT_DELAY = 100;
let localAccent = storedAccent();

function datasetName(id) {
  return catalogDatasets.get(id) ?? id;
}

function configureAppearance() {
  const input = $("accent-color");
  const save = () => {
    applyAccent(input.value);
    localAccent = input.value;
    try {
      localStorage.setItem(ACCENT_KEY, input.value);
    } catch {
      // Some browsers disable storage for local origins.
    }
    remember();
  };
  input.oninput = () => {
    applyAccent(input.value);
    remember("continuous");
  };
  input.onchange = save;
  $("reset-accent").onclick = () => {
    input.value = DEFAULT_ACCENT;
    save();
  };
  $("open-appearance").onclick = () => navigate(() => $("appearance").showModal());
}

function stackerLabel(id) {
  const name = id?.split("@", 1)[0];
  return tools.get(name)?.label ?? ({ zerene: "Zerene Stacker", helicon: "Helicon Focus", pancake: "Pancake Stacker",
    openfocus: "OpenFocus", shinestacker: "ShineStacker" })[name] ?? name;
}

function outputDescription(output) {
  const settings = tools.get(output.stacker_name)?.options ?? {};
  const changed = Object.entries(output.options ?? {}).flatMap(([name, value]) => {
    const setting = settings[name];
    if (name === "method" || !setting || value === settingDefault(setting, output.options.method) ||
        (setting.when && ![].concat(setting.when[1]).includes(output.options[setting.when[0]]))) return [];
    const label = setting.choices?.[value] ?? (typeof value === "boolean" ? (value ? "On" : "Off") : value);
    return [`${setting.label} ${label}`];
  });
  const build = output.stacker_version ? `Build ${output.stacker_version.slice(0, 12)}` :
    output.status === "ready" ? "Legacy output" : "";
  return [output.method, ...changed, build].filter(Boolean).join(" · ");
}

function outputLabel(output) {
  return [stackerLabel(output.stacker), outputDescription(output)].filter(Boolean).join(" · ");
}

function url(path, params = {}) {
  return path + "?" + new URLSearchParams(params);
}

async function api(path, body, { signal } = {}) {
  const response = await fetch(path, body === undefined ? { signal } : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}

function part(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function showMessage(node, message) {
  node.textContent = message;
  node.hidden = !message;
}

function remember(mode = "replace") {
  if (restoringView) return;
  viewUrl.write({
    dataset: $("dataset").value || null,
    scene: scene?.id ?? null,
    run: runId || null,
    stacker: stackerId || null,
    source: filmRail.items[sourceIndex]?.frame.id ?? null,
    reference: comparisonReference?.id ?? null,
    sourceCollapsed: $("source-viewport").hidden,
    outputCollapsed: $("output-viewport").hidden,
    overlay: overlaySettings.mode,
    family: overlaySettings.family,
    tiles: overlaySettings.side,
    opacity: overlaySettings.opacity,
    accent: $("accent-color").value,
    scenes: $("scene-browser").matches(":popover-open"),
    details: candidateExplanation.expandedDetails(),
    appearance: $("appearance").open,
    evaluation: $("new-run").open ? readEvaluation($("run-form")) : null,
    sourceCenter: sourceViewer.center,
    outputCenter: outputViewer.center,
  }, mode);
}

function navigate(action, mode = "push") {
  restoringView = null;
  if (mode === "push") viewUrl.flush();
  action();
  remember(mode);
}

function setViewerCollapsed(viewer, collapsed) {
  const button = $(viewer + "-viewer-toggle");
  const viewport = $(viewer + "-viewport");
  if (collapsed && viewport.contains(document.activeElement)) button.focus({ preventScroll: true });
  viewport.hidden = collapsed;
  button.setAttribute("aria-expanded", String(!collapsed));
  button.title = `${collapsed ? "Expand" : "Collapse"} ${viewer} viewer`;
  button.setAttribute("aria-label", button.title);
}

function restoreView(state) {
  clearMainHovers();
  setViewerCollapsed("source", state.sourceCollapsed);
  setViewerCollapsed("output", state.outputCollapsed);
  restoringView = { state, started: false };
  sourceViewer.center = state.sourceCenter;
  outputViewer.center = state.outputCenter;
  for (const id of ["appearance", "new-run"]) {
    if ($(id).open) $(id).close();
  }
  $("scene-browser").hidePopover();
  candidateOverlay.hideTooltip();
  $("accent-color").value = state.accent ?? localAccent;
  applyAccent($("accent-color").value);
  if (state.appearance) $("appearance").showModal();
  candidateExplanation.setExpandedDetails(state.details);
  Object.assign(overlaySettings, { mode: state.overlay, family: state.family, side: state.tiles, opacity: state.opacity });
  candidateOverlay.paint();
  beginRestore();
}

function beginRestore() {
  const restore = restoringView;
  if (!restore || restore.started || !runsLoaded || !scenes.length) return;
  const { state } = restore;
  const waitingForScene = state.scene && !scenes.some(item => item.id === state.scene);
  const waitingForDataset = state.dataset && !scenes.some(item => item.dataset === state.dataset);
  if (catalogLoading && (waitingForScene || waitingForDataset)) return;
  restore.started = true;
  const dataset = $("dataset");
  dataset.value = state.dataset ?? "";
  if (dataset.selectedIndex < 0 || (dataset.value && !scenes.some(item => item.dataset === dataset.value))) {
    dataset.value = "";
  }
  const run = runs.find(item => item.id === state.run)?.id ?? runs[0]?.id ?? "";
  if (run !== runId) {
    details = null;
    outputLoading = true;
  }
  runId = run;
  stackerId = state.stacker ?? "";
  renderRuns();
  const previousScene = scene?.id;
  filterScenes(state.scene);
  if (scene?.id !== previousScene) return;
  if (!details) {
    renderOutput();
    loadScene();
    return;
  }
  sceneRequest?.abort();
  sceneRequest = null;
  restoreScenePicks(state);
  renderOutput();
  finishRestore(restore);
}

function restoreScenePicks(state) {
  referenceIndex = Math.max(0, details.references.findIndex(frame => frame.id === state.reference));
  renderReference();
  const index = filmRail.items.findIndex(item => item.frame.id === state.source);
  selectSource(index < 0 ? Number(Boolean(comparisonReference)) : index);
}

function finishRestore(restore) {
  if (restoringView !== restore) return;
  const { state } = restore;
  sourceViewer.paint();
  outputViewer.paint();
  if (!$("appearance").open) {
    if (state.evaluation && (!state.evaluation.run || runs.some(run => run.id === state.evaluation.run))) {
      openRunDialog(state.evaluation.run, state.evaluation);
    }
    else if (state.scenes) $("scene-browser").showPopover({ source: $("show-scenes") });
  }
  restoringView = null;
  remember();
}

function placeholder(well, title, description, log) {
  clearImageRequest(well);
  const content = part("div", undefined, "empty-image");
  content.append(part("strong", title));
  if (description) content.append(part("div", description));
  if (log) {
    const link = part("a", "View stacker log");
    link.href = log;
    link.target = "_blank";
    link.rel = "noopener";
    content.append(link);
  }
  well.replaceChildren(content);
}

function imageURL(params, size) {
  return url("/api/image", { ...params, size, v: imageVersion });
}

function outputParams(sceneId, run, stacker, revision) {
  const params = { scene: sceneId, run, stacker };
  if (revision) params.rev = revision;
  return params;
}

function previewElement(params, size, { title = "", priority = "auto", lazy = false } = {}) {
  const image = part("img");
  image.alt = title;
  image.decoding = "async";
  image.fetchPriority = priority;
  if (lazy) image.loading = "lazy";
  image.src = imageURL(params, size);
  return image;
}

function createThumbnail(params, alt = "") {
  const key = imageURL(params, "thumb");
  const image = previewElement(params, "thumb", { title: alt, priority: "low", lazy: true });
  image.classList.add("preview-thumb");
  const failed = () => image.classList.add("preview-failed");
  image.addEventListener("load", () => {
    image.decode().then(() => {
      image.classList.add("preview-loaded");
      readyThumbs.delete(key);
      readyThumbs.set(key, image.currentSrc || image.src);
      if (readyThumbs.size > 120) readyThumbs.delete(readyThumbs.keys().next().value);
    }, failed);
  }, { once: true });
  image.addEventListener("error", failed, { once: true });
  return image;
}

function copyPreview(src) {
  const image = part("img");
  image.alt = "";
  image.src = src;
  return image;
}

function decodeHoverThumbnail(thumbnail, signal, reveal) {
  const useThumbnail = () => {
    if (!thumbnail.naturalWidth) return;
    const image = copyPreview(thumbnail.currentSrc || thumbnail.src);
    image.decode().then(() => {
      if (!signal.aborted) reveal(image);
    }, () => {});
  };
  if (thumbnail.complete) useThumbnail();
  else thumbnail.addEventListener("load", useThumbnail, { once: true, signal });
}

class PanelHover {
  constructor(layer, viewer, paint, score = null) {
    this.viewer = viewer;
    this.layer = layer;
    this.paint = paint;
    this.score = score;
    this.pending = null;
    this.shown = null;
  }

  preview(entry, thumbnail) {
    if (!entry) {
      this.restore();
      return;
    }
    const key = imageURL(entry.params, "panel");
    clearTimeout(this.timer);
    if (this.pending?.entry.key === key) return;
    this.cancel();
    this.paint();
    if (this.shown?.key === key && this.shown.full) return;

    const controller = new AbortController();
    const { signal } = controller;
    const image = previewElement(entry.params, "panel");
    this.pending = { entry: { ...entry, key }, controller, image };
    let decoded = false;
    const show = (ready, full) => {
      const reveal = () => this.present({ ...entry, key, image: ready, full });
      if (this.score) this.score.overlay.stage("hover", () => this.score.lookup(entry.params), reveal);
      else reveal();
    };
    const cached = readyThumbs.get(imageURL(entry.params, "thumb"));
    const fallback = thumbnail ?? (cached ? copyPreview(cached) : null);
    if (fallback) decodeHoverThumbnail(fallback, signal, ready => {
      if (!decoded && this.shown?.key !== key) show(ready, false);
    });
    image.decode().then(() => {
      if (signal.aborted) return;
      decoded = true;
      show(image, true);
    }, () => {});
  }

  present(preview) {
    if (this.shown !== preview) {
      this.shown = preview;
      this.layer.hidden = !preview;
      this.layer.replaceChildren(...(preview ? [preview.image] : []));
    }
    if (preview) this.viewer.layout(this.layer);
    this.paint();
  }

  cancel() {
    clearTimeout(this.timer);
    this.score?.overlay.cancelPresentation("hover");
    const pending = this.pending;
    this.pending = null;
    pending?.controller.abort();
    if (pending && !pending.image.complete) pending.image.removeAttribute("src");
  }

  clear() {
    this.cancel();
    this.present(null);
  }

  take(key) {
    const preview = this.shown?.key === key ? this.shown : null;
    this.clear();
    return preview;
  }

  restore() {
    this.cancel();
    if (this.shown && this.score) {
      this.score.overlay.stage("hover", this.score.selected, () => this.present(null));
    } else {
      this.present(null);
    }
  }

  scheduleRestore() {
    clearTimeout(this.timer);
    if (this.pending || this.shown) this.timer = setTimeout(() => this.restore(), HOVER_EXIT_DELAY);
  }
}

function trackPanelHover(element, panel, entry, thumbnail) {
  element.addEventListener("pointerenter", event => {
    if (event.pointerType !== "touch" && !event.buttons) panel.preview(entry(), thumbnail);
  });
  element.addEventListener("pointerleave", event => {
    if (event.pointerType !== "touch") panel.scheduleRestore();
  });
}

function prefetchImage(params) {
  const pending = new AbortController();
  fetch(imageURL(params, "panel"), {
    signal: pending.signal, priority: "low", headers: { "X-BokehForge-Prefetch": "1" },
  }).then((response) => response.ok && response.arrayBuffer()).catch(() => {});
  return () => pending.abort();
}

function clearImageRequest(well) {
  if (well === $("candidate-image")) candidateOverlay.cancelPresentation("image");
  const request = panelImages.get(well);
  panelImages.delete(well);
  if (request && !request.image.isConnected) request.image.removeAttribute("src");
  if (request?.native && !request.native.isConnected) request.native.removeAttribute("src");
}

function holdPanelImage(well) {
  clearImageRequest(well);
  const button = well.querySelector(".pane-image-button");
  if (button) {
    button.setAttribute("aria-disabled", "true");
  } else {
    well.replaceChildren();
  }
  return button;
}

function showImage(well, title, params, priority = "high") {
  const src = imageURL(params, "panel");
  const candidate = well === $("candidate-image");
  const hover = candidate ? candidateHover : well === $("source-image") ? sourceHover : null;
  const current = panelImages.get(well);
  if (current?.src === src && current.button.isConnected) {
    current.title = title;
    if (current.shown) {
      current.button.setAttribute("aria-label", "Zoom " + title);
      current.shown.alt = title;
    }
    return;
  }
  const promoted = hover?.take(src);
  let button = holdPanelImage(well);
  if (!button) {
    button = part("button", undefined, "pane-image-button");
    button.type = "button";
    button.setAttribute("aria-label", "Zoom " + title);
    button.setAttribute("aria-disabled", "true");
    well.append(button);
  }
  const image = promoted?.full ? promoted.image : previewElement(params, "panel", { title, priority });
  delete button.dataset.previewOnly;
  const request = { src, params, button, image, title, shown: null, decoded: false };
  panelImages.set(well, request);
  const reveal = (ready) => {
    if (panelImages.get(well) !== request || (request.native && request.shown === request.native)) return;
    request.decoded = true;
    const show = () => {
      ready.alt = request.title;
      const old = button.querySelector("img");
      if (old) old.replaceWith(ready);
      else button.prepend(ready);
      request.shown = ready;
      button.removeAttribute("aria-disabled");
      (well === $("source-image") ? sourceViewer : outputViewer).layout(button);
      if (candidate) {
        candidatePreview = { src, params, image: ready, host: button };
        paintCandidateOverlay();
      }
    };
    if (candidate) candidateOverlay.stage("image", () => candidateScore, show);
    else show();
  };
  request.reveal = reveal;
  const thumbnail = readyThumbs.get(imageURL(params, "thumb"));
  if (promoted) {
    reveal(promoted.image);
  } else if (thumbnail) {
    const fallback = copyPreview(thumbnail);
    fallback.decode().then(() => {
      if (!request.decoded) reveal(fallback);
    }, () => {});
  }
  if (!promoted?.full) image.decode().then(() => reveal(image), () => {
    if (panelImages.get(well) === request && !request.decoded) {
      placeholder(well, "Image unavailable", "Stackroom could not render this image.");
    }
  });
}

function requestNative(well, entering) {
  const request = panelImages.get(well);
  if (!request?.shown || request.native) return;
  const { button } = request;
  if (entering) delete button.dataset.previewOnly;
  if (button.dataset.previewOnly) return;
  const image = previewElement(request.params, "native", { priority: "high" });
  request.native = image;
  image.decode().then(() => request.reveal(image), () => {
    if (panelImages.get(well) !== request) return;
    request.native = null;
    button.dataset.previewOnly = "Full resolution unavailable. Showing preview.";
    if (button.ariaPressed === "true") button.title = button.dataset.previewOnly;
  });
}

function railItem(className) {
  const item = part("div", undefined, "rail-item " + className);
  item.setAttribute("role", "listitem");
  return item;
}

function extendThumbnailTarget(tile, button) {
  tile.addEventListener("click", (event) => {
    if (event.target.closest("button")) return;
    button.focus({ preventScroll: true });
    button.click();
  });
}

function sceneEntry(item, index) {
  const row = railItem("scene-row");
  const button = part("button", undefined, "scene-entry");
  button.type = "button";
  button.title = item.name;
  button.onclick = () => navigate(() => goTo(index));
  const params = { frame: item.preview_frame };
  const image = createThumbnail(params);
  const preview = part("span", undefined, "scene-preview preview-thumbnail");
  preview.append(image);
  const text = part("span", undefined, "scene-entry-text");
  text.append(part("strong", item.name), part("small", `${datasetName(item.dataset)} · ${number.format(item.frames)} frames`));
  button.append(preview, text);
  row.append(button);
  return row;
}

function sourceEntry(item, index) {
  const { frame, frameIndex } = item;
  const reference = frameIndex === undefined;
  const tile = railItem(reference ? "frame-tile reference-tile" : "frame-tile");
  const title = reference ? referenceTitle(frame) : sourceFrameTitle(frame, frameIndex);
  tile.title = title;
  const button = part("button", undefined, "thumb preview-thumbnail");
  button.type = "button";
  button.setAttribute("aria-label", title);
  button.onclick = () => navigate(() => selectSource(index));
  const params = { frame: frame.id };
  const image = createThumbnail(params);
  button.append(image, part("span", reference ? "Reference" : String(frameIndex + 1).padStart(3, "0")));
  trackPanelHover(tile, sourceHover, () => index === sourceIndex ? null : { params, item }, image);
  const filename = part("span", frame.name, "frame-filename");
  filename.setAttribute("aria-hidden", "true");
  filename.title = frame.name;
  tile.append(button, filename);
  extendThumbnailTarget(tile, button);
  return tile;
}

function filterScenes(requested) {
  const dataset = $("dataset").value;
  visible = dataset ? scenes.filter((item) => item.dataset === dataset) : scenes;
  sceneRail.setItems(visible);
  $("sidebar-count").textContent = number.format(visible.length);
  const current = visible.findIndex((item) => item.id === requested);
  goTo(Math.max(current, 0));
}

function goTo(position) {
  if (!visible.length || !Number.isFinite(position)) return;
  const index = Math.min(Math.max(Math.trunc(position), 0), visible.length - 1);
  const next = visible[index];
  sceneRail.select(index);
  $("scene-position").textContent = `Scene ${number.format(index + 1)} of ${number.format(visible.length)}`;
  $("scene-name").textContent = next.name;
  $("active-scene-name").textContent = next.name;
  $("active-scene").title = next.name;
  $("scene-meta").textContent = `${datasetName(next.dataset)} · ${number.format(next.frames)} source frames`;
  $("jump").value = index + 1;
  $("jump").max = visible.length;
  $("previous").disabled = visible.length <= 1;
  $("next").disabled = visible.length <= 1;
  if (scene?.id === next.id) {
    scene = next;
    return;
  }
  clearMainHovers();
  if (!restoringView) sourceViewer.center = outputViewer.center = null;
  scene = next;
  cancelWarmup();
  details = null;
  sourceIndex = Number(Boolean(next.first_reference));
  referenceIndex = 0;
  filmRail.setItems([]);
  $("film-range").textContent = `${number.format(next.frames)} frames`;
  $("reference-control").hidden = true;
  setReferenceAvailability(Boolean(next.first_reference));
  $("source-title").textContent = "Source frame";
  $("source-meta").textContent = "";
  $("source-meta").title = "";
  showImage($("source-image"), "source frame 1", { frame: next.first_frame });
  setComparisonReference(next.first_reference ? { id: next.first_reference } : null);
  renderOutput();
  loadScene();
}

function moveScene(step) {
  const current = visible.indexOf(scene);
  goTo((current + step + visible.length) % visible.length);
}

async function loadScene() {
  if (!scene) return;
  sceneRequest?.abort();
  sceneRequest = new AbortController();
  const { signal } = sceneRequest;
  const revision = scoreRevision;
  let loaded = false;
  try {
    const data = await api(url("/api/scene", { scene: scene.id, run: runId }), undefined, { signal });
    if (signal.aborted) return;
    const firstLoad = !details;
    details = data;
    loaded = true;
    outputLoading = false;
    showMessage($("scene-error"), "");
    const restore = restoringView?.started ? restoringView : null;
    if (restore) {
      restoreScenePicks(restore.state);
    } else if (firstLoad) {
      renderReference();
      selectSource(sourceIndex);
    }
    renderOutput();
    if (restore) finishRestore(restore);
    else remember();
  } catch (error) {
    if (signal.aborted) return;
    outputLoading = false;
    renderOutput();
    showMessage($("scene-error"), error.message);
    if (!details) placeholder($("source-image"), "Scene unavailable");
    if (restoringView?.started) finishRestore(restoringView);
  } finally {
    if (!signal.aborted) {
      sceneRequest = null;
      // A score may finish while the scene response is still in flight.
      if (loaded && revision !== scoreRevision && pendingScores()) loadScene();
    }
  }
}

function pendingScores() {
  return details?.outputs.some((output) => output.benchmark?.status === "pending");
}

function applyScores(revision) {
  if (revision === scoreRevision) return;
  scoreRevision = revision;
  candidateOverlay.scoresChanged(revision);
  if (!sceneRequest && pendingScores()) loadScene();
}

function sourceFrameTitle(frame, index) {
  return `source frame ${index + 1} · ${frame.name}`;
}

function paintSourceCaption() {
  const item = sourceHover.shown?.item ?? filmRail.items[sourceIndex];
  if (!details || !item) return;
  const { frame, frameIndex } = item;
  const reference = frameIndex === undefined;
  $("source-title").textContent = reference ? "Reference" : "Source frame";
  const metadata = $("source-meta");
  const focal = frame.focus_distance_m === undefined ? `Frame ${frameIndex + 1} / ${details.frames.length}`
    : `${number.format(frame.focus_distance_m)} m`;
  const aperture = frame.aperture_f_number === undefined ? "" : `ƒ/${number.format(frame.aperture_f_number)}`;
  const rail = frame.rail_offset_m === undefined ? "" : `${number.format(frame.rail_offset_m * 1000)} mm rail`;
  metadata.textContent = reference ? frame.name : [focal, aperture, rail].filter(Boolean).join(" · ");
  metadata.title = metadata.textContent;
}

function selectSource(index) {
  const item = filmRail.items[index];
  if (!item) return;
  const { frame, frameIndex } = item;
  const reference = frameIndex === undefined;
  const direction = index < sourceIndex ? -1 : 1;
  if (index === sourceIndex) sourceHover.clear();
  sourceIndex = index;
  filmRail.select(index);
  const total = number.format(details.frames.length);
  $("film-range").textContent = reference ? `${total} frames` : `${number.format(frameIndex + 1)} of ${total}`;
  showImage($("source-image"), reference ? referenceTitle(frame) : sourceFrameTitle(frame, frameIndex), { frame: frame.id });
  paintSourceCaption();
  cancelWarmup();
  warmupTimer = setTimeout(() => {
    if (document.hidden) return;
    const adjacentFrame = filmRail.items[sourceIndex + direction] ?? filmRail.items[sourceIndex - direction];
    const adjacentScene = visible[(visible.indexOf(scene) + 1) % visible.length];
    const frameIds = new Set([adjacentFrame?.frame.id, adjacentScene !== scene && adjacentScene?.first_frame]);
    warming = [...frameIds].filter(Boolean).map((frame) => prefetchImage({ frame }));
  }, 240);
}

function cancelWarmup() {
  clearTimeout(warmupTimer);
  for (const cancel of warming) cancel();
  warming = [];
}

function referenceTitle(frame) {
  return `reference · ${frame.name}`;
}

function setReferenceAvailability(available, explanation = "") {
  $("reference-shortcut").hidden = !available;
  const status = $("reference-availability");
  status.hidden = available;
  status.title = explanation;
}

function setComparisonReference(frame) {
  const well = $("comparison-reference");
  if (frame?.id !== comparisonReference?.id) {
    clearImageRequest(well);
    well.replaceChildren();
  }
  comparisonReference = frame;
  if (frame) showImage(well, frame.name ? referenceTitle(frame) : "reference", { frame: frame.id }, "low");
}

function selectReference() {
  sourceHover.clear();
  const frame = details.references[referenceIndex];
  setReferenceAvailability(Boolean(frame), details.reference_semantics);
  setComparisonReference(frame);
  const sources = details.frames.map((frame, frameIndex) => ({ frame, frameIndex }));
  if (frame) sources.unshift({ frame });
  filmRail.setItems(sources);
}

function renderReference() {
  const refs = details.references;
  $("reference-control").hidden = refs.length < 2;
  $("reference-control").title = details.reference_semantics;
  $("reference-select").replaceChildren(...refs.map((ref, index) =>
    new Option(`${index + 1} · ${ref.name}`, index)));
  $("reference-select").value = String(referenceIndex);
  selectReference();
}

function releaseComparisonReference(event) {
  if (!comparisonHoldKey || (event && comparisonHoldKey !== (event.code || event.key))) return;
  comparisonHoldKey = "";
  if (scene) renderOutput();
}

const benchmarkNumber = new Intl.NumberFormat(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const invalidDeliveryReason = "The delivery failed the benchmark's image requirements.";

function renderCandidateScoreStatus(benchmark) {
  let text = "";
  if (benchmark?.status === "invalid_output") {
    text = "Invalid delivery. " + (benchmark.error || invalidDeliveryReason);
  } else if (benchmark?.status === "pending") {
    text = "Calculating benchmark score…";
  } else if (benchmark && benchmark.score == null) {
    text = "Benchmark score unavailable.";
  }
  const status = $("candidate-score-status");
  if (status.textContent !== text) status.textContent = text;
}

function readyOutputScore(stacker) {
  const output = details?.outputs.find(output => output.stacker === stacker);
  return output?.status === "ready" ? {
    params: outputParams(scene.id, runId, stacker, output.artifact_revision),
    benchmark: output.benchmark,
  } : null;
}

function hoverOutputScore(params) {
  const score = readyOutputScore(params.stacker);
  return score && imageURL(score.params, "panel") === imageURL(params, "panel") ? score : null;
}

function paintCandidateOverlay() {
  if (!candidatePreview?.image.isConnected) candidatePreview = null;
  if (candidatePreview && candidateScore && candidatePreview.src === imageURL(candidateScore.params, "panel")) {
    candidatePreview.benchmark = candidateScore.benchmark;
  }
  const reference = comparisonHoldKey && comparisonReference;
  const hover = candidateHover.shown;
  const score = hover && hoverOutputScore(hover.params);
  const stacker = hover?.params.stacker ?? stackerId;
  const row = details?.outputs.find(output => output.stacker === stacker);
  $("comparison-reference").hidden = !reference;
  if (reference) outputViewer.paint();
  $("candidate-title").textContent = reference ? "Reference" : "Stacker output";
  $("candidate-meta").textContent = reference ? reference.name ?? "" : row ? stackerLabel(stacker) : "";
  $("candidate-meta").title = reference ? [reference.name, details?.reference_semantics].filter(Boolean).join(" · ") :
    row ? outputDescription(row) : "";
  const context = score ? { ...score, image: hover.image, host: candidateHover.layer } : candidatePreview;
  candidateOverlay.update(candidateScore, reference ? null : context);
}

function renderOutput() {
  ratingAutosave.setScene(runId, scene.id);
  const outputs = (details?.outputs ?? []).map((output) => output.status === "ready"
    ? { ...output, rating: ratingAutosave.rating(output.stacker, output.rating) } : output);
  if (outputs.length && !outputs.some((output) => output.stacker === stackerId)) {
    stackerId = (outputs.find((output) => output.status === "ready") ?? outputs[0]).stacker;
  }
  const row = outputs.find((output) => output.stacker === stackerId);
  const tabsKey = JSON.stringify([stackerId, outputs.map((output) =>
    [output.stacker, output.status, outputDescription(output), output.rating?.grade, output.benchmark?.score])]);
  if (tabsKey !== outputState) {
    const tabStrip = $("output-tabs");
    const focused = tabStrip.contains(document.activeElement) ? document.activeElement.dataset.stacker : null;
    const tabs = outputs.map((output) => {
      const button = part("button");
      button.type = "button";
      const caption = part("span", stackerLabel(output.stacker));
      const settingText = outputDescription(output);
      if (settingText) caption.append(part("span", settingText, "output-tab-details muted"));
      button.append(caption);
      button.dataset.stacker = output.stacker;
      button.title = [unavailable[output.status]?.[0], settingText].filter(Boolean).join(" · ");
      button.setAttribute("aria-pressed", output === row);
      if (output.benchmark?.score != null) {
        const badge = part("small", benchmarkNumber.format(output.benchmark.score) + "/100", "benchmark-badge");
        badge.title = "Benchmark score";
        badge.setAttribute("aria-label", "Benchmark score " + badge.textContent);
        button.append(badge);
      }
      if (output.rating?.grade != null) button.append(part("small", output.rating.grade + "/5"));
      trackPanelHover(button, candidateHover, () => output.stacker === stackerId ? null : readyOutputScore(output.stacker));
      button.onclick = () => navigate(() => {
        if (output.stacker === stackerId || output.status !== "ready") candidateHover.clear();
        stackerId = output.stacker;
        renderOutput();
      });
      return button;
    });
    tabStrip.replaceChildren(...tabs);
    tabs.find((tab) => tab.dataset.stacker === focused)?.focus();
    outputState = tabsKey;
  }

  const readyCount = outputs.filter((output) => output.status === "ready").length;
  const ratedCount = outputs.filter((output) => output.rating?.grade != null).length;
  $("rating-count").textContent = readyCount ? `${ratedCount} of ${readyCount} available outputs rated` : "";
  const params = outputParams(scene.id, runId, stackerId, row?.artifact_revision);
  candidateScore = row?.status === "ready" ? { params, benchmark: row.benchmark } : null;
  for (const hover of [candidateHover.pending?.entry, candidateHover.shown]) {
    if (hover && !hoverOutputScore(hover.params)) {
      candidateHover.clear();
      break;
    }
  }
  const currentImage = JSON.stringify([params, row?.status, row?.image, row?.error, !details || outputLoading]);
  if (candidateState !== currentImage) {
    const well = $("candidate-image");
    if (row?.status === "ready") {
      showImage(well, outputLabel(row), params);
    } else if (row) {
      const [title, description] = unavailable[row.status];
      placeholder(well, title, row.error || description, row.log ? url("/api/log", params) : "");
    } else if (!details || outputLoading) {
      holdPanelImage(well);
    } else {
      placeholder(well, "No evaluation output", runId ? "Run stackers to add outputs for this scene." :
        "Start an evaluation to compare a stacked image.");
    }
    candidateState = currentImage;
  }
  renderCandidateScoreStatus(candidateScore?.benchmark);
  candidateExplanation.update(candidateScore);
  paintCandidateOverlay();
  renderRating(row);
}

function ratingKey() {
  return JSON.stringify([runId, scene.id, stackerId]);
}

function renderRating(row) {
  const ready = row?.status === "ready";
  $("rating-title").textContent = ready ? "Rate " + stackerLabel(row.stacker) : "Rate outputs";
  $("rating-form").hidden = !ready;
  $("rating-shortcut").hidden = !ready;
  $("rating-empty").hidden = ready;
  $("rating-empty").textContent = row || outputLoading || !details
    ? "Ratings open when this output is available."
    : "Ratings are available for saved outputs.";
  formKey = ready ? ratingKey() : "";
  const draft = ratingAutosave.pending.get(formKey);
  if (ready) {
    const data = draft ?? row.rating;
    for (const input of $("rating-form").elements.grade) input.checked = Number(input.value) === data?.grade;
    if ($("comment").value !== (data?.comment ?? "")) $("comment").value = data?.comment ?? "";
  }
  const failed = draft?.error ? formKey : [...ratingAutosave.pending].find(([, entry]) => entry.error)?.[0];
  const saved = ready && row.rating?.updated_at;
  const pendingElsewhere = ratingAutosave.pending.size - Number(Boolean(draft));
  let status = saved ? `Last saved at ${savedTime.format(new Date(saved))}` : "";
  if (draft?.error) status = `Not saved. ${draft.error}`;
  else if (draft) status = ratingAutosave.ready ? "Saving…" : "Save pending. Reconnecting…";
  if (pendingElsewhere) {
    const other = failed && failed !== formKey ? "Other rating edits need attention." :
      ratingAutosave.ready ? "Saving other rating edits…" : "Other rating edits are pending.";
    status = [status, other].filter(Boolean).join(" ");
  }
  if ($("rating-status").textContent !== status) $("rating-status").textContent = status;
  $("rating-retry").hidden = !failed;
  $("rating-retry").onclick = () => ratingAutosave.retry(failed);
}

function captureDraft() {
  if (!formKey) return;
  const grade = Number($("rating-form").elements.grade.value) || null;
  const old = details.outputs.find((output) => output.stacker === stackerId)?.rating;
  ratingAutosave.edit(formKey, { grade, comment: $("comment").value }, ratingAutosave.rating(stackerId, old));
}

function changeRun(id) {
  if (id === runId) return;
  candidateHover.clear();
  runId = id;
  outputLoading = true;
  if (details) details.outputs = [];
  if (scene) {
    renderOutput();
    loadScene();
  }
  renderRuns();
}

function renderRuns() {
  const active = runs.find((run) => run.status === "running");
  const current = runs.find((run) => run.id === runId);
  const banner = active ?? current;
  $("run-banner").hidden = !banner;
  $("open-run").disabled = !scenes.length || Boolean(active) || startingRun;
  $("open-stack").disabled = !scene || !current || Boolean(active) || startingRun;
  $("start-run").disabled = Boolean(active) || startingRun;
  if (!active || stopping !== (active.batch_id ?? active.id)) stopping = "";
  if (banner) {
    const setup = banner.setup;
    const stacker = stackerLabel(banner.current_stacker);
    const phaseTitle = {
      preparing: setup ? `Setting up ${stackerLabel(setup.stacker)}` : "Preparing stackers",
      checking: "Checking for saved outputs",
      staging: "Preparing source frames",
      stacking: `Stacking with ${stacker}`,
      saving: `Saving ${stacker} output`,
      scoring: `Scoring ${stacker}`,
    }[banner.phase];
    const title = stopping ? "Stopping stacking…" : active && phaseTitle ? phaseTitle : runStates[banner.status];
    if ($("run-status").textContent !== title) $("run-status").textContent = title;
    const skipped = banner.skipped ?? 0;
    const processed = banner.ready + skipped + banner.failed;
    const counts = [
      `${number.format(processed)} of ${number.format(banner.total)} outputs processed`,
      `${number.format(banner.ready)} saved`,
      skipped ? `${number.format(skipped)} skipped` : "",
      banner.failed ? `${number.format(banner.failed)} failed` : "",
      banner.diagnostics_failed ? `${number.format(banner.diagnostics_failed)} score explanations failed` : "",
    ];
    $("run-detail").textContent = [
      banner === current ? "" : evaluationLabel(banner), banner.scope.label, ...counts,
    ].filter(Boolean).join(" · ");
    const currentScene = banner.current_scene && scenes.find(item => item.id === banner.current_scene);
    const steps = banner.steps;
    const phaseMeter = $("run-phase-progress");
    if (steps?.total > 0) {
      phaseMeter.max = steps.total;
      phaseMeter.value = steps.completed;
    } else {
      phaseMeter.removeAttribute("value");
    }
    const sceneText = currentScene ? `${currentScene.name} · ${datasetName(currentScene.dataset)}` : banner.current_scene;
    const stepText = steps?.total > 0 ?
      `${number.format(steps.completed)} of ${number.format(steps.total)} ${banner.phase === "staging" ? "frames" : "steps"}` : "";
    showMessage($("run-scene"), [
      banner.error, active && sceneText, active && setup?.message, active && stepText,
    ].filter(Boolean).join(" · "));
    $("run-meters").hidden = !active;
    $("run-progress").max = banner.total;
    $("run-progress").value = processed;
    $("stop-run").disabled = Boolean(stopping);
    $("stop-run").hidden = banner !== active;
  }
  const labels = runs.map((run) => [run.id, evaluationLabel(run) + (run === active ? " · Running" : "")]);
  const optionsKey = JSON.stringify(labels);
  if (optionsKey !== runOptions) {
    $("run-select").replaceChildren(...(labels.length ? labels.map(([id, label]) => new Option(label, id))
      : [new Option("No evaluations yet", "")]));
    runOptions = optionsKey;
  }
  $("run-select").disabled = !runs.length;
  $("run-select").value = runId;
}

function evaluationLabel(run) {
  return `Evaluation · ${date.format(new Date(run.created_at))}`;
}

function applyRuns(history) {
  const previous = runs;
  runs = history;
  runsLoaded = true;
  if (restoringView) {
    renderRuns();
    beginRestore();
    return;
  }
  if (!runs.some((run) => run.id === runId)) {
    changeRun(runs[0]?.id ?? "");
  } else if (changed(runId)) {
    loadScene();
  }
  renderRuns();

  function changed(id) {
    const current = history.find(run => run.id === id);
    const old = previous.find(run => run.id === id);
    return current && (current.batch_id !== old?.batch_id || current.status !== old?.status ||
      current.ready !== old?.ready || current.failed !== old?.failed || current.prepared?.length !== old?.prepared?.length);
  }
}

function settingDefault(setting, method) {
  return setting.method_defaults?.[method] ?? setting.default;
}

function toolSetting(key, setting, saved) {
  const label = part("label", undefined, "tool-setting");
  const control = part(setting.choices ? "select" : "input");
  control.dataset.setting = key;
  if (setting.choices) {
    control.append(...Object.entries(setting.choices).map(([value, text]) => new Option(text, value)));
    control.value = Object.hasOwn(setting.choices, saved) ? saved : setting.default;
  } else if (typeof setting.default === "boolean") {
    control.type = "checkbox";
    control.checked = saved ?? setting.default;
    label.classList.add("tool-flag");
  } else {
    control.type = "number";
    control.min = setting.minimum;
    control.max = setting.maximum;
    control.step = setting.step;
    control.value = saved ?? setting.default;
    control.required = true;
  }
  const text = part("span", setting.label);
  label.append(...(control.type === "checkbox" ? [control, text] : [text, control]));
  return { label, control, setting, followsMethod: Boolean(setting.method_defaults && saved === undefined) };
}

function toolOption(tool, prepared, previous) {
  const card = part("div", undefined, "tool-option");
  const label = part("label", undefined, "tool-option-label");
  const checkbox = part("input");
  checkbox.type = "checkbox";
  checkbox.name = "stacker";
  checkbox.value = tool.id;
  const ready = tool.available || (!tool.setup_hint && prepared.has(tool.id));
  checkbox.checked = previous ? previous.stackers.includes(tool.id) : ready;
  const subtitle = part("span");
  label.append(checkbox, part("strong", tool.label), subtitle);

  const details = part("details", undefined, "tool-settings");
  const summary = part("summary", "Settings");
  summary.setAttribute("aria-label", tool.label + " settings");
  const grid = part("div", undefined, "tool-settings-grid");
  const saved = previous?.options?.[tool.id];
  const settings = new Map(Object.entries(tool.options).map(([key, setting]) =>
    [key, toolSetting(key, setting, saved?.[key])]));
  grid.append(...Array.from(settings.values(), ({ label }) => label));
  const update = () => {
    const fusion = settings.get("method")?.control;
    for (const { label, control, setting, followsMethod } of settings.values()) {
      const { when } = setting;
      if (followsMethod) control.checked = settingDefault(setting, fusion?.value);
      const hidden = Boolean(when && ![].concat(when[1]).includes(settings.get(when[0]).control.value));
      label.hidden = hidden;
      control.disabled = hidden;
    }
    const method = fusion?.selectedOptions[0]?.text ?? tool.method;
    const hint = ready ? "" :
      tool.setup_hint ? " · Local installation required" : " · Sets up on first run";
    subtitle.textContent = method + hint;
    subtitle.title = tool.setup_hint && !tool.available ? tool.setup_hint : subtitle.textContent;
  };
  details.addEventListener("change", (event) => {
    const entry = settings.get(event.target.dataset.setting);
    if (entry) entry.followsMethod = false;
    update();
  });
  details.append(summary, grid);
  if (tool.setup_hint && !tool.available) details.append(part("p", tool.setup_hint, "tool-setup-hint muted"));
  card.append(label, details);
  update();
  return card;
}

function configureScope() {
  const scope = $("scope");
  const summary = $("scope-summary");
  const search = $("scope-search");
  const targets = $("scope-list");
  const datasets = [...$("dataset").options].filter(option => option.value);
  const datasetNames = new Map(datasets.map(option => [option.value, option.text]));
  const datasetCounts = new Map();
  for (const item of scenes) datasetCounts.set(item.dataset, (datasetCounts.get(item.dataset) ?? 0) + 1);
  const lists = new Map();

  function choices(kind) {
    if (!lists.has(kind)) {
      const forScenes = kind === "scenes";
      const entries = forScenes ? scenes.map(item => [item.id, `${item.name} · ${datasetName(item.dataset)}`]) :
        [...datasetNames];
      lists.set(kind, entries.map(([id, text]) => {
        const row = part("label");
        const checkbox = part("input");
        checkbox.type = "checkbox";
        checkbox.name = "target";
        checkbox.value = id;
        checkbox.checked = id === (forScenes ? scene.id : scene.dataset);
        row.append(checkbox, part("span", text));
        return row;
      }));
    }
    return lists.get(kind);
  }

  function filterTargets() {
    const query = search.value.trim().toLocaleLowerCase();
    let matched = false;
    for (const row of targets.children) {
      row.hidden = !row.textContent.toLocaleLowerCase().includes(query);
      matched ||= !row.hidden;
    }
    $("scope-empty").hidden = matched;
  }

  function countText(count, noun) {
    return `${number.format(count)} ${noun}${count === 1 ? "" : "s"}`;
  }

  function summarize() {
    const selected = [...targets.querySelectorAll(":checked")].map(checkbox => checkbox.value);
    const count = selected.reduce((total, id) => total + (datasetCounts.get(id) ?? 0), 0);
    summary.textContent = {
      scene: scene.name,
      scenes: `${countText(selected.length, "scene")} selected`,
      dataset: `${datasetNames.get(scene.dataset) ?? scene.dataset} · ${countText(datasetCounts.get(scene.dataset), "scene")}`,
      datasets: `${countText(selected.length, "dataset")} selected · ${countText(count, "scene")}`,
      all: countText(scenes.length, "scene"),
    }[scope.value];
    summary.title = summary.textContent;
  }

  scope.onchange = () => {
    const multiple = scope.value === "scenes" || scope.value === "datasets";
    $("scope-targets").hidden = !multiple;
    $("scope-target-label").textContent = scope.value === "scenes" ? "Scenes" : "Datasets";
    search.value = "";
    targets.replaceChildren(...(multiple ? choices(scope.value) : []));
    if (multiple) filterTargets();
    summarize();
  };
  search.oninput = filterTargets;
  targets.onchange = summarize;
  scope.value = "scene";
  scope.onchange();
}

function openRunDialog(target, draft = null) {
  const previous = runs.find(run => run.id === target);
  const form = $("run-form");
  form.dataset.run = previous?.id ?? "";
  $("new-run-title").textContent = previous ? "Run stackers" : "New evaluation";
  $("start-run").textContent = previous ? "Start stacking" : "Start evaluation";
  showMessage($("run-target"), previous ? evaluationLabel(previous) : "");
  configureScope();
  const prepared = new Set(runs.flatMap((run) => run.prepared ?? []));
  $("available-tools").replaceChildren(...Array.from(tools.values(), (tool) => toolOption(tool, prepared, previous)));
  showMessage($("run-error"), "");
  if (draft) restoreEvaluation(form, draft);
  renderRuns();
  $("new-run").showModal();
}

async function startRun(event) {
  event.preventDefault();
  if (startingRun) return;
  const form = event.target;
  const data = new FormData(form);
  const stackers = data.getAll("stacker");
  const scope = $("scope").value;
  const selected = data.getAll("target");
  if (["scenes", "datasets"].includes(scope) && !selected.length) {
    showMessage($("run-error"), `Select one or more ${scope}.`);
    return;
  }
  if (!stackers.length) {
    showMessage($("run-error"), "Choose at least one stacking program.");
    return;
  }
  const options = {};
  for (const checkbox of form.querySelectorAll('input[name="stacker"]:checked')) {
    const details = checkbox.closest(".tool-option").querySelector(".tool-settings");
    const settings = {};
    for (const input of details.querySelectorAll("[data-setting]:enabled")) {
      if (!input.validity.valid) {
        details.open = true;
        input.reportValidity();
        return;
      }
      settings[input.dataset.setting] = input.type === "checkbox" ? input.checked :
        input.type === "number" ? input.valueAsNumber : input.value;
    }
    options[checkbox.value] = settings;
  }
  startingRun = true;
  renderRuns();
  try {
    const request = { scope, scene: scene.id, dataset: scene.dataset, stackers, options };
    if (form.dataset.run) request.run = form.dataset.run;
    if (["scenes", "datasets"].includes(scope)) request[scope] = selected;
    const result = await api("/api/runs", request);
    navigate(() => {
      $("new-run").close();
      changeRun(result.id);
    });
  } catch (error) {
    showMessage($("run-error"), error.message);
  } finally {
    startingRun = false;
    renderRuns();
  }
}

async function stopRun() {
  const run = runs.find((item) => item.status === "running");
  if (!run) return;
  stopping = run.batch_id ?? run.id;
  renderRuns();
  try { await api("/api/cancel", { run: run.id, batch: run.batch_id }); }
  catch (error) {
    stopping = "";
    showMessage($("scene-error"), error.message);
    renderRuns();
  }
}

function applyCatalog(catalog) {
  catalogLoading = catalog.status === "indexing";
  const indexedScenes = catalog.scenes ?? [];
  ratingAutosave.setReady(catalog.status === "ready" || indexedScenes.length > 0,
    catalogLoading ? new Set(indexedScenes.map(item => item.id)) : null);
  if (catalog.revision === catalogRevision && catalog.image_version === imageVersion) return;
  const selectedScene = scene?.id;
  if (imageVersion && catalog.image_version !== imageVersion) {
    scene = null;
    details = null;
  }
  catalogRevision = catalog.revision;
  imageVersion = catalog.image_version;
  catalogDatasets = new Map(Object.entries(catalog.datasets ?? {}));
  for (const tool of catalog.stackers) tools.set(tool.id, tool);
  scenes = indexedScenes;
  $("show-scenes").disabled = !scenes.length;
  $("scene-bar").hidden = !scenes.length;
  $("active-scene").hidden = $("scene-navigation").hidden = !scenes.length;
  if (!scenes.length) $("scene-browser").hidePopover?.();
  const workspace = $("workspace");
  const dataset = $("dataset");
  const selected = dataset.value;
  workspace.hidden = !scenes.length;
  catalogNotice = null;
  if (scenes.length) {
    dataset.replaceChildren(new Option("All datasets", ""), ...Array.from(catalogDatasets,
      ([id, name]) => new Option(name === id ? id : `${name} (${id})`, id)));
    dataset.value = selected ?? "";
    if (dataset.selectedIndex < 0) dataset.value = "";
    if (restoringView) {
      beginRestore();
      if (restoringView && !restoringView.started && runsLoaded) filterScenes(selectedScene);
    } else {
      filterScenes(selectedScene);
      remember();
    }
  } else if (catalog.status === "missing") {
    catalogNotice = ["Download a dataset to get started", "Scenes appear after their dataset has been downloaded and verified."];
  } else if (catalog.error) {
    catalogNotice = ["Could not open the scene catalog", catalog.error];
  } else if (!catalogLoading) {
    catalogNotice = ["No scenes available", "The local datasets contain no usable scenes."];
  }
  if (!scenes.length && restoringView && !catalogLoading) {
    restoringView = null;
    remember();
  }
  renderCatalogNotice();
  renderRuns();
}

function applyCatalogProgress(progress) {
  catalogProgress = progress;
  renderCatalogNotice();
}

function renderCatalogNotice() {
  const message = catalogProgress ? catalogStages[catalogProgress.phase] : catalogNotice;
  $("catalog-state").hidden = !message;
  if (!message) return;
  const [title, note] = message;
  if ($("catalog-title").textContent !== title) $("catalog-title").textContent = title;
  const location = [datasetName(catalogProgress?.dataset), catalogProgress?.file].filter(Boolean).join(" · ");
  $("catalog-note").textContent = location || note;
  $("catalog-meter").hidden = !catalogProgress;
  if (!catalogProgress) return;
  const { phase, completed, total } = catalogProgress;
  const meter = $("catalog-progress");
  let count = "";
  if (total > 0) {
    meter.max = total;
    meter.value = completed;
    if (phase === "verifying") {
      count = `${byteSize(completed)} of ${byteSize(total)} read`;
    } else {
      const unit = phase === "archive" ? "entries inspected" : "scene candidates processed";
      count = `${number.format(completed)} of ${number.format(total)} ${unit}`;
    }
    meter.setAttribute("aria-valuetext", count);
  } else {
    meter.removeAttribute("value");
    meter.removeAttribute("aria-valuetext");
    if (completed > 0) count = `${number.format(completed)} entries inspected`;
  }
  $("catalog-count").textContent = count;
}

function byteSize(bytes) {
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let unit = 0;
  while (bytes >= 1024 && unit < units.length - 1) {
    bytes /= 1024;
    unit++;
  }
  return `${bytes.toLocaleString(undefined, { maximumFractionDigits: unit ? 1 : 0 })} ${units[unit]}`;
}

function remainingTime(seconds) {
  if (seconds < 60) return `~${Math.max(1, Math.ceil(seconds))} sec left`;
  const minutes = Math.ceil(seconds / 60);
  if (minutes < 60) return `~${minutes} min left`;
  const hours = Math.floor(minutes / 60);
  return `~${hours} hr ${minutes % 60} min left`;
}

function renderDownload(status) {
  const names = Object.entries(status.missing).map(([id, name]) => name === id ? id : `${name} (${id})`);
  const active = status.status === "running";
  const indexing = status.status === "complete" && status.indexing;
  const banner = $("download-banner");
  banner.hidden = !names.length && !active && !indexing && !status.error && !status.catalog_error;
  const button = $("download-start");
  button.hidden = !names.length || active || indexing;
  button.disabled = startingDownload || status.indexing;
  button.textContent = status.status === "failed" ? "Retry download" : names.length === 1 ? "Download dataset" : "Download datasets";

  const phases = {
    preparing: "Resolving dataset files…",
    checking: "Checking existing files…",
    downloading: "Downloading dataset files…",
    retrying: "Retrying the transfer…",
    verifying: "Verifying downloaded files…",
  };
  const message = active ? phases[status.phase] : indexing ? "Download complete"
    : names.length ? `Available to download · ${names.join(", ")}` : "Dataset download";
  if ($("download-state").textContent !== message) $("download-state").textContent = message;
  showMessage($("download-error"), status.error || status.catalog_error || "");

  const meter = $("download-meter");
  meter.hidden = !active;
  const progress = $("download-progress");
  if (status.total > 0) {
    progress.max = status.total;
    progress.value = Math.min(status.received, status.total);
  } else {
    progress.removeAttribute("value");
  }
  const details = status.total > 0
    ? [`${byteSize(status.received)} of ${byteSize(status.total)}`,
       `${Math.floor(100 * progress.value / status.total)}%`]
    : status.received > 0 ? [byteSize(status.received) + " received"] : [];
  if (status.rate) details.push(byteSize(status.rate) + "/s");
  if (status.seconds_remaining > 0) details.push(remainingTime(status.seconds_remaining));
  $("download-detail").textContent = details.join(" · ");
}

function applyDownload(status) {
  lastDownload = status;
  renderDownload(status);
  clearTimeout(rateTimeout);
  if (status.rate) {
    // The estimate expires once if transfer events go quiet.
    rateTimeout = setTimeout(() => renderDownload({ ...status, rate: null, seconds_remaining: null }), 4000);
  }
}

async function startDownload() {
  startingDownload = true;
  $("download-start").disabled = true;
  showMessage($("download-error"), "");
  try {
    await api("/api/download", {});
  } catch (error) {
    showMessage($("download-error"), error.message);
  } finally {
    startingDownload = false;
    $("download-start").disabled = Boolean(lastDownload?.indexing);
  }
}

const loadedRevision = document.querySelector('meta[name="stackroom-reload"]')?.content;
let reloadingWorkspace = false;
const workspaceEvents = new Map([
  ["reload", revision => {
    if (loadedRevision && loadedRevision !== revision) {
      reloadingWorkspace = true;
      viewUrl.flush();
      location.reload();
    }
  }],
  ["runs", applyRuns], ["scores", applyScores], ["catalog", applyCatalog],
  ["catalog-progress", applyCatalogProgress], ["download", applyDownload],
  ["ratings", (state) => ratingAutosave.receive(state)],
]);
const workspaceSocket = new WorkspaceSocket(
  (name, data) => { if (!reloadingWorkspace) workspaceEvents.get(name)?.(data); },
  (connected) => {
    showMessage($("connection-status"), connected ? "" : "Live updates disconnected. Reconnecting…");
    if (!connected) {
      ratingAutosave.setReady(false);
      if (catalogProgress) applyCatalogProgress({ phase: "connecting" });
    }
  },
);
const ratingAutosave = new RatingAutosave(workspaceSocket, () => { if (scene) renderOutput(); });

const sceneRail = new VirtualRail($("scene-list"), "y", 74, sceneEntry);
const filmRail = new VirtualRail($("filmstrip"), "x", 112, sourceEntry, { itemPadding: 5 });
const requestScoreOverlay = (mode, params, signal) =>
  api(url(mode === "attention" ? "/api/score-attention" : "/api/score-tiles", params), undefined, { signal });
const candidateExplanation = new ScoreExplanation($("candidate-explanation"), remember);
const overlaySettings = { mode: "off", family: "all", side: 8, opacity: 100 };
function changeOverlaySettings(changes) {
  navigate(() => {
    Object.assign(overlaySettings, changes);
    candidateOverlay.paint();
  }, Object.hasOwn(changes, "opacity") ? "continuous" : "push");
}
const candidateOverlay = new ScoreOverlay(
  $("candidate-overlay"), $("candidate-image").parentElement, overlaySettings, changeOverlaySettings, requestScoreOverlay,
);
const sourceViewer = new PaneViewer($("source-viewport"), remember, requestNative);
const outputViewer = new PaneViewer($("output-viewport"), remember, requestNative);
const sourceHover = new PanelHover($("source-hover"), sourceViewer, paintSourceCaption);
const candidateHover = new PanelHover($("candidate-hover"), outputViewer, paintCandidateOverlay, {
  overlay: candidateOverlay, lookup: hoverOutputScore, selected: () => candidateScore,
});

function clearMainHovers() {
  sourceHover.clear();
  candidateHover.clear();
}

for (const [id, panel] of [["filmstrip", sourceHover], ["output-tabs", candidateHover]]) {
  $(id).addEventListener("pointerleave", event => {
    if (event.pointerType !== "touch") panel.scheduleRestore();
  });
}
for (const [viewer, hover] of [["source", sourceHover], ["output", candidateHover]]) {
  $(viewer + "-viewer-toggle").onclick = () => navigate(() => {
    setViewerCollapsed(viewer, !$(viewer + "-viewport").hidden);
    hover.clear();
  });
}
$("scene-browser").addEventListener("toggle", ({ newState }) => {
  if (newState === "open") sceneRail.select(visible.indexOf(scene));
  remember();
});
candidateOverlay.opacity.addEventListener("change", () => viewUrl.flush());
$("dataset").onchange = () => navigate(() => filterScenes(scene?.id));
$("previous").onclick = () => navigate(() => moveScene(-1));
$("next").onclick = () => navigate(() => moveScene(1));
$("jump").onchange = () => navigate(() => goTo($("jump").valueAsNumber - 1));
$("reference-select").onchange = (event) => navigate(() => {
  referenceIndex = Number(event.target.value);
  selectReference();
  selectSource(0);
  renderOutput();
});
$("run-select").onchange = () => navigate(() => changeRun($("run-select").value));
$("rating-form").oninput = captureDraft;
$("rating-form").onsubmit = (event) => event.preventDefault();
$("open-run").onclick = () => navigate(() => openRunDialog());
$("open-stack").onclick = () => navigate(() => openRunDialog(runId));
$("download-start").onclick = startDownload;
$("stop-run").onclick = stopRun;
$("run-form").onsubmit = startRun;
$("run-form").addEventListener("input", () => remember("continuous"));
$("run-form").addEventListener("change", () => remember());
$("run-form").addEventListener("toggle", () => remember(), true);
document.addEventListener("keyup", releaseComparisonReference);
window.addEventListener("blur", () => releaseComparisonReference());
document.addEventListener("visibilitychange", () => {
  if (document.hidden) releaseComparisonReference();
});
for (const id of ["appearance", "new-run"]) {
  $(id).addEventListener("close", () => {
    if (!$(id).open) remember("push");
  });
}
for (const button of document.querySelectorAll("[data-close]")) button.onclick = () => $(button.dataset.close).close();
document.addEventListener("keydown", (event) => {
  if (!scene || document.querySelector("dialog[open]") || event.defaultPrevented || event.isComposing ||
      event.altKey || event.ctrlKey || event.metaKey) return;
  const field = event.target.closest?.("input, textarea, select, [contenteditable], .overlay-action-bar");
  if (/^[1-5]$/.test(event.key)) {
    if (!formKey || event.repeat || (field && !field.matches("#rating-form input[name=grade]"))) return;
    event.preventDefault();
    $("rating-form").querySelector(`input[name=grade][value="${event.key}"]`).click();
    return;
  }
  if (field || event.shiftKey) return;
  if (event.key === "." && comparisonReference && !event.repeat) {
    event.preventDefault();
    comparisonHoldKey = event.code || event.key;
    renderOutput();
  } else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    event.preventDefault();
    navigate(() => selectSource(sourceIndex + (event.key === "ArrowLeft" ? -1 : 1)),
      event.repeat ? "continuous" : "push");
  } else if (event.key === "ArrowUp" || event.key === "ArrowDown") {
    event.preventDefault();
    navigate(() => moveScene(event.key === "ArrowUp" ? -1 : 1), event.repeat ? "continuous" : "push");
  }
});
window.addEventListener("beforeunload", (event) => {
  if (ratingAutosave.pending.size) {
    event.preventDefault();
    event.returnValue = true;
  }
});
const commandBar = document.querySelector(".command-bar");
new ResizeObserver(([entry]) => {
  const height = entry.borderBoxSize[0].blockSize;
  document.documentElement.style.setProperty("--command-height", `${height + 4}px`);
}).observe(commandBar);
configureAppearance();
window.addEventListener("popstate", () => restoreView(viewUrl.read()));
restoreView(viewUrl.read());
workspaceSocket.connect();
