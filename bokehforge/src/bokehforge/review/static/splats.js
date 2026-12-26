import { WorkspaceSocket } from "./workspace-socket.js";
import { ACCENT_KEY, applyAccent, rememberedURL, rememberURL, storedAccent } from "./appearance.js";

applyAccent(storedAccent());
window.addEventListener("storage", (event) => {
  if (event.key === ACCENT_KEY) applyAccent(storedAccent());
});

const $ = (id) => document.getElementById(id);
const formatter = new Intl.NumberFormat();
const entries = new Map();
const batchItems = new Map();
let generation;
let connected = false;
let libraryVersion;
let libraryRequest = 0;
const initialURL = new URL(location.href);
let selectedId = initialURL.searchParams.get("asset");
if (initialURL.searchParams.has("detail")) {
  initialURL.searchParams.delete("detail");
  history.replaceState(null, "", initialURL);
  rememberURL("stackroom-splat-url", initialURL.pathname + initialURL.search);
}
let loadedId;
let viewer;
let currentAsset;
let plyRenderer = "spark";
let viewing = 0;
let submitting = false;

const focusLink = $("focus-stacks-link");
const focusURL = rememberedURL("stackroom-focus-url");
if (focusURL?.startsWith("/?")) focusLink.href = focusURL;

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function query(path, values) {
  return path + "?" + new URLSearchParams(values);
}

async function request(path, body) {
  const response = await fetch(path, body === undefined ? undefined : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error ?? `Request failed (${response.status})`);
  return data;
}

function formMessage(message, error = false) {
  const status = $("splat-form-message");
  status.textContent = message;
  status.hidden = !message;
  status.classList.toggle("inline-error", error);
}

function assetVersion(data) {
  return `${data.revision}/${data.serial}`;
}

function summary(asset) {
  return [asset.method, asset.seed == null ? null : `seed ${asset.seed}`,
    asset.format === "blend" ? ".blend" : `${formatter.format(asset.gaussians)} Gaussians`].filter(Boolean).join(" · ");
}

function renderLibrary() {
  const terms = $("splat-filter").value.toLowerCase().split(/\s+/).filter(Boolean);
  const matches = [...entries.values()].filter((asset) => {
    const value = `${asset.label} ${summary(asset)}`.toLowerCase();
    return terms.every((term) => value.includes(term));
  });
  const list = $("splat-assets");
  const focused = document.activeElement?.dataset.asset;
  list.replaceChildren(...matches.map((asset) => {
    const item = node("li");
    const button = node("button");
    button.type = "button";
    button.dataset.asset = asset.id;
    button.setAttribute("aria-pressed", String(asset.id === selectedId));
    button.append(node("strong", asset.label), node("span", summary(asset), "muted"));
    button.addEventListener("click", () => openAsset(asset.id));
    item.append(button);
    return item;
  }));
  if (focused) list.querySelector(`[data-asset="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
  $("splat-library-status").textContent = terms.length
    ? `${formatter.format(matches.length)} of ${formatter.format(entries.size)} saved`
    : `${formatter.format(entries.size)} saved`;
}

function selectRenderer(asset) {
  const blend = asset?.format === "blend";
  const renderer = $("splat-renderer");
  for (const option of renderer.options) {
    option.disabled = option.hidden = (option.value === "cycles") !== blend;
  }
  renderer.value = blend ? "cycles" : plyRenderer;
  renderer.disabled = blend;
}

function applyLibrary(data) {
  libraryVersion = assetVersion(data);
  entries.clear();
  for (const asset of data.assets) entries.set(asset.id, asset);
  const missing = $("splat-missing");
  missing.hidden = !data.unavailable.length;
  $("splat-missing-list").replaceChildren(...data.unavailable.map((message) => node("li", message)));
  if (currentAsset?.format === "blend" &&
      currentAsset.blend_version !== entries.get(selectedId)?.blend_version) loadedId = undefined;
  if (selectedId && !entries.has(selectedId)) {
    ++viewing;
    viewer?.clear();
    currentAsset = undefined;
    loadedId = undefined;
    selectedId = undefined;
  }
  renderLibrary();
  if (selectedId && loadedId !== selectedId) openAsset(selectedId);
  else if (!selectedId) {
    selectRenderer(null);
    $("splat-active-title").textContent = "3D viewer";
    $("splat-active-meta").textContent = "";
    $("splat-view-mode").hidden = true;
    $("download-splat").hidden = true;
    $("splat-camera").disabled = true;
    setViewport(entries.size ? "Select a saved asset to inspect it in 3D."
      : "Add PLY or Blender files to the library or generate an asset.");
  }
}

async function readLibrary(expected) {
  if (libraryVersion === assetVersion(expected)) return;
  const run = ++libraryRequest;
  try {
    const data = await request("/api/splats");
    if (run === libraryRequest) applyLibrary(data);
  } catch (error) {
    if (run === libraryRequest) $("splat-library-status").textContent = error.message;
  }
}

function setViewport(message, percent) {
  $("splat-placeholder").hidden = !message;
  if ($("splat-message").textContent !== message) $("splat-message").textContent = message;
  const progress = $("splat-progress");
  progress.hidden = percent === undefined;
  if (percent === null) progress.removeAttribute("value");
  else if (percent !== undefined) {
    progress.max = 100;
    progress.value = percent;
  }
}

function setViewMode(mode) {
  for (const label of $("splat-view-mode").children) {
    label.setAttribute("aria-hidden", String(label.dataset.mode !== mode));
  }
}

const cameraControls = { fov: $("camera-fov"), views: $("camera-views"), mode: $("camera-mode") };

async function renderAsset(asset, run) {
  $("splat-active-meta").textContent = summary(asset);
  setViewport(asset.format === "blend" ? "Opening Blender Cycles…" : "Opening Gaussian splats…", null);
  const ready = await viewer.load(asset, (percent, message) => {
    if (run !== viewing) return;
    setViewport(message ?? (percent === 100 ? "Decoding Gaussian splats…" : "Loading Gaussian splats…"), percent);
  }, (mode, fraction) => {
    if (run !== viewing) return;
    if (mode === "restore") $("splat-restoration").value = fraction;
    if (mode === "refine") $("splat-refinement").value = fraction;
    setViewMode(mode);
  }, $("splat-renderer").value);
  if (!ready || run !== viewing) return;
  setViewport("");
  $("camera-mesh").checked = viewer.meshVisible;
  $("splat-camera").disabled = false;
}

async function openAsset(id) {
  if (loadedId === id) return;
  selectedId = id;
  const run = ++viewing;
  currentAsset = undefined;
  const preview = entries.get(id);
  loadedId = preview ? id : undefined;
  if (!preview) {
    viewer?.clear();
    setViewport("Opening the completed asset…", null);
    return;
  }
  const url = new URL(location.href);
  url.searchParams.set("asset", id);
  history.replaceState(history.state?.spark?.asset === id ? history.state : null, "", url);
  rememberURL("stackroom-splat-url", url.pathname + url.search);
  renderLibrary();
  viewer?.clear();
  $("splat-active-title").textContent = preview.label;
  $("splat-active-meta").textContent = summary(preview);
  setViewMode(null);
  $("splat-view-mode").hidden = false;
  $("splat-camera").disabled = true;
  const download = $("download-splat");
  download.hidden = false;
  const blend = preview.format === "blend";
  selectRenderer(preview);
  download.textContent = blend ? "Save .blend" : "Save PLY";
  download.href = query("/api/splats/file", { id, part: blend ? "blend" : "ply", download: "1" });
  download.download = preview.filename;
  setViewport("Opening asset…", null);
  try {
    const [asset, module] = await Promise.all([
      request(query("/api/splats/asset", { id })), import("./splat-viewer.js"),
    ]);
    if (run !== viewing) return;
    viewer ??= new module.SplatViewer($("splat-viewport"), $("splat-video"), $("splat-still"), cameraControls, (message) => {
      loadedId = undefined;
      $("splat-camera").disabled = true;
      setViewMode(null);
      setViewport(message);
    });
    currentAsset = asset;
    const views = $("camera-views");
    const assetViews = node("optgroup");
    assetViews.label = "Asset cameras";
    assetViews.append(...asset.views.map((view, index) => new Option(view.label, String(index))));
    const poles = node("optgroup");
    poles.label = "Spherical review";
    poles.append(new Option("Overhead (+90°)", "overhead"), new Option("Underside (−90°)", "underside"));
    views.replaceChildren(new Option("Current view", ""), ...(asset.views.length ? [assetViews] : []), poles);
    views.value = asset.views.length ? "0" : "";
    $("camera-mesh-control").hidden = !asset.mesh;
    await renderAsset(asset, run);
  } catch (error) {
    if (run === viewing) {
      loadedId = undefined;
      setViewport(error.message || "The viewer could not open this asset.");
    }
  }
}

$("splat-renderer").addEventListener("change", async () => {
  if ($("splat-renderer").value === "cycles") return;
  plyRenderer = $("splat-renderer").value;
  if (!currentAsset) return;
  const run = ++viewing;
  loadedId = currentAsset.id;
  $("splat-camera").disabled = true;
  setViewMode(null);
  try {
    await renderAsset(currentAsset, run);
  } catch (error) {
    if (run === viewing) {
      loadedId = undefined;
      setViewport(error.message);
    }
  }
});

$("splat-filter").addEventListener("input", renderLibrary);
$("refresh-splats").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const data = await request("/api/splats/refresh", {});
    ++libraryRequest;
    applyLibrary(data);
  } catch (error) {
    $("splat-library-status").textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
$("camera-fit").addEventListener("click", () => {
  $("camera-views").value = "";
  viewer?.fit();
});
$("camera-reset").addEventListener("click", () => {
  $("camera-views").value = currentAsset?.views.length ? "0" : "";
  viewer?.reset();
});
$("camera-views").addEventListener("change", (event) => {
  const value = event.target.value;
  if (value === "overhead" || value === "underside") viewer?.showPole(value === "overhead" ? 1 : -1);
  else if (value) viewer?.applyView(Number(value));
});
$("camera-fov").addEventListener("input", (event) => viewer?.setFov(Number(event.target.value)));
$("camera-mesh").addEventListener("change", (event) => viewer?.setMeshVisible(event.target.checked));
$("camera-mode").addEventListener("change", (event) => {
  const mode = event.target.value;
  viewer?.setMode(mode);
  $("camera-help").textContent = mode === "fly"
    ? "Drag or use arrow keys to look. W/S moves forward and back, A/D moves sideways, R/F moves vertically, and Q/E rolls."
    : "Drag to orbit, right-drag to pan, and scroll to dolly. With the viewer focused, use arrow keys to orbit and A/D, R/F, W/S to pan and dolly.";
});

const example = $("splat-example");
const assetType = $("asset-type");
assetType.addEventListener("change", () => {
  formMessage("");
  $("blender-job-note").hidden = assetType.value !== "blender";
  $("splat-endpoint-note").textContent = assetType.value === "blender"
    ? "Astra uses this endpoint for a reference sheet and multiple calls with your prompt and renders."
    : "The Stackroom host sends your prompt and generated views to this endpoint.";
});
const prompt = $("splat-prompt");
const baseUrl = $("splat-base-url");
baseUrl.addEventListener("invalid", () => { $("splat-advanced").open = true; });

function generationState() {
  $("splat-start").disabled = !connected || !generation || submitting || !prompt.value.trim();
}

example.addEventListener("change", () => {
  if (example.value) prompt.value = generation.examples[example.value];
  formMessage("");
  generationState();
});
prompt.addEventListener("input", () => {
  if (example.value && generation.examples[example.value] !== prompt.value) example.value = "";
  generationState();
});

$("splat-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if ($("splat-start").disabled) return;
  submitting = true;
  generationState();
  try {
    const input = { asset_type: assetType.value, prompt: prompt.value.trim(), openai_base_url: baseUrl.value.trim() };
    const seed = $("splat-seed");
    if (seed.value !== "") input.seed = seed.valueAsNumber;
    await request("/api/splats/batches", input);
    formMessage("Added to generation jobs.");
  } catch (error) {
    formMessage(error.message, true);
  } finally {
    submitting = false;
    generationState();
  }
});

async function readGeneration() {
  try {
    generation = await request("/api/splats/generation");
    example.append(...Object.keys(generation.examples).map((title) => new Option(title, title)));
    example.disabled = false;
    generationState();
  } catch (error) {
    formMessage(error.message, true);
  }
}

const statusLabels = {
  queued: "Queued", running: "Running", stopping: "Stopping", completed: "Completed",
  cancelled: "Cancelled", failed: "Failed", interrupted: "Interrupted",
};

function renderBatches(jobs) {
  $("splat-batches-empty").hidden = !!jobs.length;
  const list = $("splat-batch-list");
  for (const job of [...jobs].reverse()) {
    let parts = batchItems.get(job.id);
    if (!parts) {
      const item = node("li", null, "splat-batch");
      const title = node("strong", job.label);
      const detail = node("p", null, "muted");
      const progress = node("progress");
      progress.setAttribute("aria-label", `Assets saved for ${job.label}`);
      const error = node("p", null, "inline-error");
      const actions = node("div", null, "splat-batch-actions");
      const open = node("button", "Open latest", "quiet");
      open.type = "button";
      open.addEventListener("click", () => openAsset(open.dataset.asset));
      function jobAction(label, path) {
        const button = node("button", label, "quiet");
        button.type = "button";
        button.setAttribute("aria-label", `${label} generation for ${job.label}`);
        button.addEventListener("click", async () => {
          button.disabled = true;
          button.setAttribute("aria-busy", "true");
          try {
            await request(path, { id: job.id });
            formMessage("");
          } catch (err) {
            formMessage(err.message, true);
          } finally {
            button.removeAttribute("aria-busy");
            renderBatches(latestJobs);
          }
        });
        return button;
      }
      const cancel = jobAction("Cancel", "/api/splats/cancel");
      const retry = jobAction("Retry", "/api/splats/retry");
      const log = node("a", "Log", "button quiet");
      log.href = query("/api/splats/log", { id: job.id });
      log.target = "_blank";
      log.rel = "noopener";
      actions.append(open, cancel, retry, log);
      item.append(title, detail, progress, error, actions);
      parts = { detail, progress, error, open, cancel, retry };
      batchItems.set(job.id, parts);
      list.prepend(item);
    }
    const { detail, progress, error, open, cancel, retry } = parts;
    detail.textContent = `${job.asset_type === "blender" ? "Blender" : "Splat"} · ${statusLabels[job.status]} · ${formatter.format(job.completed)} / ${formatter.format(job.count)} · ${job.stage}`;
    progress.max = job.count;
    progress.value = job.completed;
    error.hidden = !job.error;
    error.textContent = job.error ?? "";
    open.hidden = !job.last_asset;
    open.dataset.asset = job.last_asset ?? "";
    cancel.hidden = !["queued", "running", "stopping"].includes(job.status);
    cancel.disabled = !connected || job.status === "stopping" || cancel.hasAttribute("aria-busy");
    retry.hidden = !job.can_retry;
    retry.disabled = !connected || retry.hasAttribute("aria-busy");
  }
}

let latestJobs = [];
const socket = new WorkspaceSocket((event, data) => {
  if (event === "splats") {
    latestJobs = data.jobs;
    renderBatches(latestJobs);
    readLibrary(data);
  } else if (event === "reload" && data !== document.querySelector('meta[name="stackroom-reload"]')?.content) {
    location.reload();
  }
}, (online) => {
  connected = online;
  const message = $("splat-connection");
  message.hidden = online;
  message.textContent = online ? "" : "Reconnecting to Stackroom…";
  renderBatches(latestJobs);
  generationState();
});

readGeneration();
socket.connect();
