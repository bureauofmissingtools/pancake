// The build includes the classic wasm-bindgen bindings and both worker helpers.
const { BrowserImage, BrowserRetouch, BrowserStacker, app_version, decode_stack_camera, preview_file, source_order } = wasm_bindgen;

// Leave room for the shared stack working set, preview conversion and exports.
const maxRetainedBytes = 512 * 1024 * 1024;
const maxSingleResultBytes = 768 * 1024 * 1024;
const retained = new Map();
const resultBackings = new Map();
const retainedFiles = new Map();
const captureIds = new Map();
const retouch = new Map();
const exportsInProgress = new Map();
const projectNames = new Map();
const journals = new Map();
const pendingCheckpoints = new Map();
let writingCheckpoint = false;
let retouchTail = Promise.resolve();
let retainedBytes = 0;
let active = null;
let previewing = null;
let sourceInspector = null;
// Retain only the current thumbnail band and latest preview per target until answered.
const inspecting = new Map();
let viewport = [1, 1];
const previews = new Map();
let wiggle = null;
let fileDecoders = null;
const thumbnails = new Map();
const nearby = new Map();

// Source inspection can decode on a separate worker while this one owns a stack.
const workerMode = new URL(self.location.href).searchParams;
const sourceOnly = workerMode.has("sources");
const decodeOnly = workerMode.has("decode");
let inspectLocally = sourceOnly;
const engineUrl = new URL("./engine_bg.wasm", self.location.href);
const bindings = wasm_bindgen({
    // Let the workspace preload lead while both modules are downloading.
    module_or_path: (sourceOnly || decodeOnly) ? engineUrl : fetchStartupWasm(engineUrl,
        received => postMessage({ type: "startup-download", received }), "low"),
});
const wasm = bindings.then(() => {
    if (!sourceOnly && !decodeOnly) postMessage({ type: "version", version: app_version() });
});
if (sourceOnly) void wasm.catch(() => postMessage({ type: "inspector-unavailable" }));
let engine = (sourceOnly || decodeOnly) ? null : openDevice();

function openDevice() {
    const opening = wasm.then(() => {
        if (!navigator.gpu) {
            throw new Error("This browser doesn’t provide WebGPU for stacking. Open the workspace to preview photos and save a project for desktop.");
        }
        return BrowserStacker.open();
    });
    opening.then(
        (stacker) => postMessage({ type: "ready", maxBufferBytes: stacker.max_buffer_bytes }),
        (error) => postMessage({ type: "unavailable", message: diagnostic(error) }),
    );
    return opening;
}

self.addEventListener("message", ({ data }) => {
    if (decodeOnly) {
        void prepareCameraFile(data);
        return;
    }
    switch (data.type) {
        case "order-sources":
            void wasm.then(() => {
                const indices = source_order(data.paths);
                postMessage({ type: "source-order", id: data.id, indices }, [indices.buffer]);
            }).catch(error => {
                postMessage({ type: "source-order", id: data.id, message: diagnostic(error) });
            });
            break;
        case "preview-viewport":
            viewport = data.viewport;
            break;
        case "preview":
            nearby.delete(data.id);
            if (inspecting.get("neighbor")?.id === data.id) {
                // Promotion keeps the same token. The helper already owns its reply.
                previews.delete(data.target);
                break;
            }
            if (active && !inspectLocally) {
                inspectSource(data);
                break;
            }
            if (previewing?.request.type === "preview" && previewing.request.id === data.id) {
                previews.delete(data.target);
            } else {
                previews.set(data.target, data);
            }
            decodeNextPreview();
            break;
        case "warm-previews":
            nearby.clear();
            for (const request of data.requests) {
                if (inspecting.get("neighbor")?.id === request.id) continue;
                if (previewing?.request.type !== "preview" || previewing.request.id !== request.id) {
                    nearby.set(request.id, request);
                }
            }
            decodeNextPreview();
            break;
        case "drop-preview":
            previews.delete(data.target);
            inspecting.delete(data.target);
            sourceInspector?.postMessage(data);
            decodeNextPreview();
            break;
        case "thumbnail":
            if (!inspectLocally && (active || !paired(data.sourceId))) {
                inspectSource(data);
                break;
            }
            thumbnails.set(data.id, data);
            decodeNextPreview();
            break;
        case "drop-thumbnails":
            for (const id of data.ids) {
                thumbnails.delete(id);
                inspecting.delete(id);
            }
            sourceInspector?.postMessage(data);
            break;
        case "retry-device":
            if (!sourceOnly && !active) engine = openDevice();
            break;
        case "stack":
            void stack(data);
            break;
        case "live-preview-received":
            if (active?.id === data.id) {
                active.previewInFlight = false;
                sendLatestPreview(active);
            }
            break;
        case "pause":
        case "resume":
        case "cancel":
            if (active?.id === data.id) control(data.type, active);
            break;
        case "export":
        case "export-preview":
        case "result-preview":
        case "retouch-result-thumbnail":
            enqueueResult(() => deliver(data));
            break;
        case "inspect-pixel":
            enqueueResult(async () => {
                const { result, point } = data;
                const sample = JSON.parse((await cachedResult(result))?.source_at(...point) ?? "null");
                postMessage({ type: "inspected-pixel", result, point, sample });
            });
            break;
        case "restore-result":
            resultBackings.set(data.result, { key: data.backing, size: data.size, names: data.names });
            retainedFiles.set(data.result, data.files);
            captureIds.set(data.result, data.sourceIds);
            break;
        case "drop-results":
            enqueueResult(() => {
                for (const id of data.ids) forgetResult(id);
                for (const id of data.documents || []) forgetEditor(id);
            });
            break;
        case "result-effect":
            enqueueResult(() => renderEffect(data));
            break;
        case "clear-result-effect":
            releaseEffect();
            break;
        case "cancel-retouch-export": {
            const exporting = exportsInProgress.get(data.id);
            if (exporting) exporting.cancelled = true;
            break;
        }
        case "retouch-start":
        case "retouch-input":
        case "retouch-samples":
        case "retouch-view":
        case "retouch-export-preview":
        case "retouch-project":
        case "retouch-recover":
        case "retouch-export":
        case "retouch-saved":
        case "retouch-alternate":
            if (data.type === "retouch-export") exportsInProgress.set(data.id, data);
            retouchTail = retouchTail.then(async () => {
                if (data.input?.action !== "capture" || data.input.text === "initial") return edit(data);
                try {
                    await edit(data);
                } finally {
                    postMessage({ type: "retouch-capture-finished", document: data.document,
                        index: data.input.numbers[0] });
                }
            }).catch(error => {
                if (data.type === "retouch-export") {
                    postMessage({ type: "operation-error", id: data.id, message: diagnostic(error) });
                } else if (data.type === "retouch-export-preview") {
                    postMessage({ type: "export-preview-error", id: data.id, message: diagnostic(error) });
                } else if (error?.name === "MissingProjectOriginals") {
                    postMessage({ type: "retouch-needs-originals", document: data.document, message: diagnostic(error) });
                } else {
                    postMessage({ type: "retouch-error", document: data.document, message: diagnostic(error) });
                }
            }).finally(() => {
                if (data.type === "retouch-export") exportsInProgress.delete(data.id);
                if (data.previewId) postMessage({ type: "retouch-settled", previewId: data.previewId });
            });
            break;
        case "clear":
            retouchTail = retouchTail.then(() => {
                for (const editor of retouch.values()) editor.free();
                retouch.clear();
                projectNames.clear();
                for (const { snapshot } of pendingCheckpoints.values()) snapshot.free();
                pendingCheckpoints.clear();
                journals.clear();
                retainedFiles.clear();
                captureIds.clear();
                resultBackings.clear();
                for (const { image } of retained.values()) image.free();
                retained.clear();
                retainedBytes = 0;
            });
            thumbnails.clear();
            previews.clear();
            inspecting.clear();
            sourceInspector?.terminate();
            sourceInspector = null;
            nearby.clear();
            releaseEffect();
            break;
    }
});

function diagnostic(error) {
    return error instanceof Error ? error.message : String(error);
}

function sendBytes(message, bytes) {
    postMessage({ ...message, bytes }, [bytes.buffer]);
}

function sendRaster(message, raster) {
    try {
        const [previewWidth, previewHeight] = raster.raster_dimensions();
        sendBytes({ ...message, previewWidth, previewHeight }, raster.take_bytes());
    } finally {
        raster.free();
    }
}

// A sandbox can reject nested workers synchronously or fail their script load
// later. Reuse this worker's Wasm and defer decoding until any stack has finished.
function useLocalInspector() {
    sourceInspector?.terminate();
    sourceInspector = null;
    inspectLocally = true;
    for (const request of inspecting.values()) {
        if (request.type === "thumbnail") thumbnails.set(request.id, request);
        else if (!previews.has(request.target)) previews.set(request.target, request);
    }
    inspecting.clear();
    decodeNextPreview();
}

function inspectSource(request) {
    inspecting.set(request.type === "thumbnail" ? request.id : request.target, request);
    try {
        if (!sourceInspector) {
            const inspector = new Worker(new URL("./worker.js?sources", self.location.href));
            sourceInspector = inspector;
            inspector.addEventListener("error", event => {
                event.preventDefault();
                if (sourceInspector === inspector) useLocalInspector();
            });
            inspector.addEventListener("message", ({ data }) => {
                if (sourceInspector !== inspector) return;
                if (data.type === "inspector-unavailable") return useLocalInspector();
                if (data.type === "thumbnail" || data.type === "thumbnail-error") {
                    inspecting.delete(data.id);
                } else {
                    for (const [key, pending] of inspecting) {
                        if (pending.type === "preview" && pending.id === data.id) inspecting.delete(key);
                    }
                }
                if (data.bytes) publishPhoto(data);
                else postMessage(data);
                decodeNextPreview();
            });
        }
        sourceInspector.postMessage(request);
    } catch {
        useLocalInspector();
    }
}

function sendLatestPreview(request) {
    if (request.previewInFlight || !request.latestPreview) return;
    const { bytes, ...info } = request.latestPreview;
    request.latestPreview = null;
    request.previewInFlight = true;
    sendBytes({ ...info, type: "live-preview", id: request.id }, bytes);
}

// The workspace file token identifies one original across the independent
// viewport and thumbnail requests. Names and timestamps need not be unique.
function fitsSource(request) {
    return request?.type === "preview" && request.sourceId !== undefined
        && request.target !== "inspect" && !request.region;
}

function paired(sourceId) {
    if (sourceId === undefined) return false;
    const matches = request => fitsSource(request) && request.sourceId === sourceId;
    return matches(previewing?.request) || matches(inspecting.get("neighbor"))
        || [...previews.values()].some(matches) || [...nearby.values()].some(matches);
}

function publishPhoto({ tile, sourceId, ...photo }) {
    if (tile && sourceOnly) {
        postMessage({ ...photo, sourceId, tile }, [photo.bytes.buffer, tile.bytes.buffer]);
        return;
    }
    sendBytes(photo, photo.bytes);
    if (tile) {
        for (const [id, request] of thumbnails) {
            if (request.sourceId === sourceId) {
                thumbnails.delete(id);
                sendBytes({ type: "thumbnail", id, geometry: photo.geometry, ...tile }, tile.bytes);
                break;
            }
        }
    }
}

function decodeNextPreview() {
    if (active) return;
    // Share the existing thumbnail worker. Keep at most one fitted neighbor
    // there so a direction change can discard the rest of the pending band.
    if (!inspectLocally && !inspecting.has("neighbor")) {
        // Keep the closest neighbor on the direct delivery path.
        const [, next] = nearby.values();
        if (next) {
            nearby.delete(next.id);
            inspectSource({ ...next, target: "neighbor" });
        }
    }
    // A reversal or failed preview can orphan a paired tile. Restore it to
    // normal service as soon as its matching preview leaves the queue.
    for (const [id, tile] of thumbnails) {
        if (inspectLocally) break;
        if (!paired(tile.sourceId)) {
            thumbnails.delete(id);
            inspectSource(tile);
        }
    }
    if (previewing) return;
    const request = previews.get("source") || previews.get("inspect") || previews.get("hover")
        || previews.get("detail") || previews.get("neighbor")
        || (inspectLocally && [...thumbnails.values()].find(tile => !paired(tile.sourceId)))
        || nearby.values().next().value;
    if (!request) return;
    if (request.type === "preview") {
        nearby.delete(request.id);
        for (const [target, queued] of previews) {
            if (queued.id === request.id) previews.delete(target);
        }
    } else {
        thumbnails.delete(request.id);
    }

    const { id, file, type } = request;
    const done = wasm.then(async () => {
        const withTile = fitsSource(request);
        const preview = await preview_file(file, withTile ? undefined : type === "thumbnail", ...(request.viewport ?? [1, 1]),
            true, request.target === "inspect", request.region ? new Uint32Array(request.region) : undefined);
        const [width, height] = preview.dimensions();
        const geometry = { width, height, baseWidth: width, baseHeight: height, x: 0, y: 0 };
        const companion = withTile && preview.take_thumbnail();
        if (!companion) {
            sendRaster({ type, id, geometry }, preview);
            return;
        }
        try {
            const [previewWidth, previewHeight] = preview.raster_dimensions();
            const [w, h] = companion.raster_dimensions();
            const tile = { previewWidth: w, previewHeight: h, bytes: companion.take_bytes() };
            publishPhoto({ type, id, geometry, previewWidth, previewHeight, bytes: preview.take_bytes(),
                sourceId: request.sourceId, tile });
        } finally {
            companion.free();
            preview.free();
        }
    }).catch((error) => {
        postMessage({ type: `${type}-error`, id, message: diagnostic(error) });
    }).finally(() => {
        previewing = null;
        decodeNextPreview();
    });
    previewing = { request, done };
}

async function control(action, request) {
    try {
        if (!request.task) {
            if (action === "cancel") request.cancelled = true;
            return;
        }
        if (action === "pause") await request.task.pause();
        else if (action === "resume") request.task.resume();
        else if (action === "cancel") request.task.cancel();
    } catch (error) {
        postMessage({ type: "control-error", id: request.id, message: diagnostic(error) });
    }
}

async function prepareCameraFile(file) {
    try {
        await wasm;
        const frame = await decode_stack_camera(file);
        if (frame) postMessage(frame, frame.filter(ArrayBuffer.isView).map(array => array.buffer));
        else postMessage(null);
    } catch {
        postMessage(null);
    }
}

function openFileDecoders() {
    const count = Math.min(3, Math.max(0, (navigator.hardwareConcurrency ?? 1) - 2));
    const readers = [];
    for (let index = 0; index < count; ++index) {
        try {
            const worker = new Worker(new URL("./worker.js?decode", self.location.href));
            let received = null;
            let available = true;
            function finish(frame) {
                const notify = received;
                received = null;
                notify?.(frame ?? undefined);
            }
            worker.addEventListener("message", ({ data }) => finish(data));
            worker.addEventListener("error", () => {
                available = false;
                finish(undefined);
            });
            readers.push(async (file) => {
                if (!available || received || !/\.jpe?g$/i.test(file.name)) return undefined;
                return new Promise(resolve => {
                    received = resolve;
                    try {
                        worker.postMessage(file);
                    } catch {
                        finish(undefined);
                    }
                });
            });
        } catch {
            break;
        }
    }
    return readers;
}

async function stack({ id, files, settings, sourceIds, background = false, replay }) {
    const request = { id, task: null, cancelled: false, previewInFlight: false, latestPreview: null };
    let prefetch;
    active = request;
    try {
        await previewing?.done;
        await retouchTail;
        const stacker = await engine;
        const serializedSettings = JSON.stringify(settings);
        for (const [index, file] of files.entries()) {
            const message = await stacker.capacity_error(file, serializedSettings, files.length, index === 0);
            if (request.cancelled) {
                postMessage({ type: "cancelled", id });
                return;
            }
            if (message) {
                postMessage({ type: "stack-error", id, needsDesktop: true, message });
                return;
            }
        }
        evictResults(0, [], true);
        if (!settings.check_frames && files.length >= 8 && files.some(file => /\.jpe?g$/i.test(file.name))) {
            fileDecoders ??= openFileDecoders();
            prefetch = stackDecodeQueue(files, fileDecoders);
        }
        request.task = stacker.start(files, serializedSettings, (serialized) => {
            const snapshot = JSON.parse(serialized);
            request.cancelled = snapshot.state === "Idle" && snapshot.cancel_acknowledged;
            postMessage({ type: "job-state", id, snapshot });
        }, background ? undefined : (info, bytes) => {
            request.latestPreview = { ...JSON.parse(info), bytes };
            sendLatestPreview(request);
        }, background, replay ? JSON.stringify(replay) : undefined, prefetch?.load);
        const image = await request.task.done;
        // Commit ownership only after the stack fits and its preview is ready.
        try {
            const review = JSON.parse(image.frame_review());
            const provenance = JSON.parse(image.provenance());
            const geometry = JSON.parse(image.geometry());
            const size = geometry.width * geometry.height * 12 + geometry.depthBytes + geometry.inspectionBytes;
            const names = files.map(file => file.name);
            const key = await writeResult(image);
            if (background) {
                if (!key) throw new Error("Could not save the full-resolution result. Free browser storage and retry.");
                postMessage({
                    type: "result", id, geometry, review, provenance, backing: key,
                    embeddedProfile: image.has_embedded_profile(),
                });
                image.free();
                return;
            }
            await retouchTail;
            evictResults(size);
            if (!key && retainedBytes + size > Math.max(maxSingleResultBytes, size)) {
                throw new Error("Browser storage is full. Close a project whose results you have saved, then retry this stack.");
            }
            sendRaster({
                type: "result", id, geometry, viewport, total: files.length, review, provenance,
                embeddedProfile: image.has_embedded_profile(), backing: key,
            }, image.preview_raster(...viewport));
            if (key) resultBackings.set(id, { key, size, names });
            retained.set(id, { image, size });
            retainedFiles.set(id, files);
            captureIds.set(id, sourceIds);
            retainedBytes += size;
        } catch (error) {
            image.free();
            throw error;
        }
    } catch (error) {
        const message = diagnostic(error);
        if (request.cancelled) {
            postMessage({ type: "cancelled", id });
        } else {
            postMessage({ type: "stack-error", id, message, frame: error?.frame });
        }
    } finally {
        prefetch?.close();
        request.task?.free();
        active = null;
        decodeNextPreview();
    }
}

function enqueueResult(action) {
    retouchTail = retouchTail.then(action).catch(error => {
        postMessage({ type: "error", message: diagnostic(error) });
    });
}

function forgetResident(id) {
    const entry = retained.get(id);
    if (entry) {
        entry.image.free();
        retained.delete(id);
        retainedBytes -= entry.size;
    }
}

function forgetEditor(id) {
    retouch.get(id)?.free();
    retouch.delete(id);
    projectNames.delete(id);
    releaseCheckpoint(id);
    journals.delete(id);
}

function forgetResult(id) {
    forgetResident(id);
    forgetEditor(id);
    resultBackings.delete(id);
    retainedFiles.delete(id);
    captureIds.delete(id);
}

function evictResults(incoming, keep = [], flush = false) {
    for (const id of retained.keys()) {
        if (!flush && retainedBytes + incoming <= Math.max(maxRetainedBytes, incoming)) break;
        if (!keep.includes(id) && resultBackings.has(id)) forgetResident(id);
    }
}

async function resultFile(key, create) {
    if (!/^[A-Za-z0-9_-]{1,120}$/.test(key)) throw new Error("Invalid result backing.");
    const root = await navigator.storage.getDirectory();
    const directory = await root.getDirectoryHandle("pancake-stack-results", { create });
    return directory.getFileHandle(key, { create });
}

async function writeResult(image) {
    const key = crypto.randomUUID();
    let handle;
    try {
        const file = await resultFile(key, true);
        handle = await file.createSyncAccessHandle();
        let offset = 0;
        image.write_cache(bytes => {
            const count = handle.write(bytes, { at: offset });
            if (count !== bytes.length) throw new Error("Browser storage could not write the entire result.");
            offset += count;
        });
        handle.truncate(offset);
        handle.flush();
        return key;
    } catch {
        return null;
    } finally {
        handle?.close();
    }
}

async function cachedResult(id, keep = []) {
    await wasm;
    const entry = retained.get(id);
    if (entry) {
        retained.delete(id);
        retained.set(id, entry);
        return entry.image;
    }
    const backing = resultBackings.get(id);
    if (!backing) return null;
    evictResults(backing.size, keep);
    let file;
    try {
        file = await resultFile(backing.key, false);
    } catch {
        throw new Error("This result is missing from local storage. Open the project and choose Rebuild result.");
    }
    const image = await readResultCache(file, backing.names);
    retained.set(id, { image, size: backing.size });
    retainedBytes += backing.size;
    return image;
}

async function readResultCache(file, names) {
    const handle = await file.createSyncAccessHandle();
    let offset = 0;
    try {
        return BrowserImage.read_cache(limit => {
            const bytes = new Uint8Array(limit);
            const read = handle.read(bytes, { at: offset });
            offset += read;
            return bytes.subarray(0, read);
        }, names);
    } finally {
        handle.close();
    }
}

function releaseEffect() {
    if (wiggle) {
        wiggle.worker.terminate();
        wiggle = null;
    }
}

function wiggleWorker() {
    if (wiggle) return wiggle;
    const worker = new Worker(new URL("./wiggle-worker.js", self.location.href), { type: "module" });
    const renderer = { worker, result: null, pending: null };
    wiggle = renderer;
    worker.addEventListener("message", ({ data }) => {
        if (wiggle !== renderer || renderer.pending !== data.id) return;
        renderer.pending = null;
        if (data.type === "result-effect") postMessage(data, [data.bytes.buffer]);
        else {
            renderer.result = null;
            postMessage(data);
        }
    });
    worker.addEventListener("error", (event) => {
        if (wiggle !== renderer) return;
        worker.terminate();
        wiggle = null;
        if (renderer.pending !== null) {
            postMessage({ type: "result-effect-error", id: renderer.pending, message: event.message || "The Wiggle worker is unavailable." });
        }
    });
    return renderer;
}

function requestWiggle(image, request) {
    const renderer = wiggleWorker();
    if (renderer.pending !== null) throw new Error("A Wiggle frame is still being rendered.");
    const next = { ...request, type: "render" };
    const transfer = [];
    if (renderer.result !== request.result) {
        const source = image.wiggle_source();
        try {
            next.geometry = source.geometry();
            next.colors = source.take_colors();
            next.samples = source.take_samples();
            transfer.push(next.colors.buffer, next.samples.buffer);
        } finally {
            source.free();
        }
    }
    renderer.worker.postMessage(next, transfer);
    renderer.pending = request.id;
    renderer.result = request.result;
}

async function renderEffect(request) {
    const { id, result, mode, viewport: size = viewport } = request;
    try {
        const image = await cachedResult(result);
        if (!image) throw new Error("Select a retained result first.");
        if (mode === "depth") {
            const preview = image.depth_preview(...size);
            try {
                const [width, height] = preview.dimensions();
                sendBytes({ type: "result-effect", id, width, height }, preview.take_bytes());
            } finally {
                preview.free();
            }
            return;
        }
        requestWiggle(image, request);
    } catch (error) {
        postMessage({ type: "result-effect-error", id, message: diagnostic(error) });
    }
}

async function deliver({ type, id, result, artifact, name, viewport: size = viewport }) {
    try {
        const image = await cachedResult(result);
        if (!image) throw new Error("Select a retained result first.");
        if (type === "result-preview") {
            sendRaster({ type, id, result, viewport: size, geometry: JSON.parse(image.geometry()) }, image.preview_raster(...size));
        } else if (type === "retouch-result-thumbnail") {
            sendRaster({ type, result }, image.preview_raster(176, 128));
        } else if (type === "export-preview") {
            const preview = image.export_preview(JSON.stringify(artifact));
            const [width, height] = preview.raster_dimensions();
            sendRaster({ type, id, width, height }, preview);
        } else {
            let lastPercent = -1;
            const progress = (completed, total) => {
                if (artifact.kind === "source-attribution") {
                    const percent = Math.floor(100 * completed / total);
                    if (percent === lastPercent) return;
                    lastPercent = percent;
                }
                postMessage({ type: "export-progress", id, completed, total });
            };
            sendBytes({ type: "export", id }, image.export(JSON.stringify(artifact), name, progress));
        }
    } catch (error) {
        postMessage({
            type: type === "export" ? "operation-error" : `${type}-error`,
            id, message: diagnostic(error),
        });
    }
}


async function edit(command) {
    await wasm;
    const { type, document, file, result, viewport: size = viewport } = command;
    let editor = retouch.get(document);
    if (type === "retouch-start" && !editor) {
        const stack = await cachedResult(result);
        if (!stack) throw new Error("Select a completed stack.");
        editor = stack.retouch();
        if (command.project) editor.set_stack_project(JSON.stringify(command.project));
        editor.set_capture_labels(JSON.stringify(retainedFiles.get(result).map(file => file.name)));
        retouch.set(document, editor);
    }
    if (type === "retouch-project" && command.operation === "open") {
        if (editor?.dirty()) throw new Error("Save the open Retouch project before opening another workspace.");
        const opened = await openRetouchFile(file, command.originals || []);
        releaseCheckpoint(document);
        editor?.free();
        retouch.set(document, opened);
        projectNames.set(document, file.name);
        editor = opened;
    }
    if (type === "retouch-recover") {
        if (editor?.dirty()) throw new Error("Save the open project before recovering another workspace.");
        const recovered = await recoverEdits(command.local?.lastModified);
        const opened = recovered ?? (command.local
            ? await openRetouchFile(command.local, []) : null);
        if (!opened) throw new Error("No retouch recovery is available.");
        releaseCheckpoint(document);
        editor?.free();
        retouch.set(document, opened);
        if (!recovered && command.local) projectNames.set(document, command.local.name);
        else projectNames.delete(document);
        editor = opened;
    }
    if (!editor) throw new Error("Finish a stack or open a Retouch project.");
    if (type === "retouch-start" && command.area) {
        editor.select_quality_region(Uint32Array.from(command.area));
    }
    const before = editor.save_point();
    const previousComparison = editor.comparison_state();
    let image = true;
    switch (type) {
        case "retouch-input": {
            if (command.input.action === "capture") {
                const frame = command.input.numbers[0];
                const source = await cachedResult(result);
                const original = retainedFiles.get(result)?.[frame];
                if (source && original) {
                    editor.pin_original(await editor.admit_frame(source, await engine, frame, original, scratchBacking), frame);
                    break;
                }
            }
            if (command.input.action === "suggest") {
                const [x, y] = command.input.numbers;
                const source = await cachedResult(result);
                const files = retainedFiles.get(result);
                const candidates = [];
                if (source && files) {
                    for (const frame of source.brush_frames(x, y, files.length)) {
                        try {
                            await editor.admit_frame(source, await engine, frame, files[frame], scratchBacking);
                            candidates.push(frame);
                        } catch {
                            // Another registered capture can still cover this point.
                        }
                    }
                }
                image = editor.auto_source(x, y, Uint32Array.from(candidates));
                break;
            }
            image = editor.input(JSON.stringify(command.input));
            if (!image && ["down", "move"].includes(command.input.action)) return;
            break;
        }
        case "retouch-alternate": {
            if (result === command.alternate) throw new Error("Choose a different stack result.");
            const current = await cachedResult(result);
            const alternate = await cachedResult(command.alternate, [result]);
            if (!alternate) throw new Error("The alternate render is unavailable.");
            if (current) editor.pin_alternate(current, alternate);
            else editor.pin_workfile_alternate(alternate);
            break;
        }
        case "retouch-samples":
            image = false;
            for (const input of command.samples) {
                image = editor.input(JSON.stringify(input)) || image;
            }
            break;
        case "retouch-project":
            if (command.operation === "import-mask") await editor.import_mask(file);
            if (command.operation === "relink") {
                await editor.relink(await engine, command.frame, file, scratchBacking);
            }
            if (command.operation === "relink-all") {
                const stack = await cachedResult(result);
                const originals = retainedFiles.get(result);
                if (stack && originals) await linkCaptures(editor, stack, originals);
                let linked = 0;
                for (const candidate of command.files) {
                    try {
                        if (await editor.relink_matching(await engine, candidate, scratchBacking)) linked++;
                    } catch {
                        // Each matching original is independent. Report any links still missing.
                    }
                }
                editor.report_relinked(linked);
            }
            break;
        case "retouch-export": {
            const { id, artifact, name, savePoint, localProject } = command;
            const actual = Array.from(editor.save_point());
            if (!Array.isArray(savePoint) || actual.length !== savePoint.length ||
                actual.some((point, index) => point !== savePoint[index])) {
                throw new Error("This Retouch revision changed. Reopen Export and try again.");
            }
            let prepared = actual;
            if (artifact.kind === "project") {
                try {
                    const stack = await cachedResult(result);
                    const files = retainedFiles.get(result);
                    if (stack && files) await linkCaptures(editor, stack, files, command);
                } finally {
                    prepared = Array.from(editor.save_point());
                    if (prepared.some((point, index) => point !== actual[index])) {
                        postMessage({ type: "retouch-prepared", id, document, before: actual, after: prepared });
                        postMessage(retouchState(editor, command));
                    }
                }
            }
            if (command.cancelled) return;
            const bytes = localProject
                ? editor.local_copy()
                : await editor.export(JSON.stringify(artifact), name, async (completed, total) => {
                    postMessage({ type: "export-progress", id, completed, total });
                    await yieldToInput();
                    return !command.cancelled;
                });
            if (command.cancelled) return;
            sendBytes({ type: "retouch-file", document, id, revision: editor.revision(), savePoint: prepared }, bytes);
            return;
        }
        case "retouch-export-preview": {
            const { id, revision, artifact } = command;
            const preview = editor.delivery_preview(JSON.stringify(artifact), revision);
            const [width, height] = preview.raster_dimensions();
            sendRaster({ type: "export-preview", id, width, height }, preview);
            return;
        }
        case "retouch-saved":
            editor.saved(command.savePoint);
            return;
    }
    const event = retouchState(editor, command);
    event.previewId = command.previewId;
    if (image) {
        const detail = Uint32Array.from(command.detail || []);
        const selecting = ["capture", "suggest"].includes(command.input?.action);
        if (selecting) postMessage(event);
        else sendRaster(event, editor.preview(...size, detail, "after"));
        const sourceChanged = selecting || event.opening || type === "retouch-start" ||
            previousComparison !== editor.comparison_state();
        if (event.opening || type === "retouch-start" || type === "retouch-view") {
            sendRaster({ type: "retouch-comparison", document, previewId: command.previewId, bounds: event.bounds, detailed: event.detailed, original: true },
                editor.preview(...size, detail, "before"));
        }
        const sourceVisible = Boolean(event.state.pinned_donor) || previousComparison !== editor.comparison_state();
        if (event.detailed && sourceChanged && sourceVisible) {
            sendRaster({ type: "retouch-comparison", document, previewId: command.previewId, bounds: event.outputBounds, detailed: false },
                editor.preview(...size, new Uint32Array(), "source"));
        }
        if (sourceVisible && (sourceChanged || type === "retouch-view")) {
            sendRaster({ type: "retouch-comparison", document, previewId: command.previewId, bounds: event.bounds, detailed: event.detailed },
                editor.preview(...size, detail, "source"));
        }
    } else {
        postMessage(event);
    }
    if (editor.dirty() && editor.save_point().some((value, index) => before[index] !== value)) {
        queueCheckpoint(document, editor.checkpoint());
    }
}

function retouchState(editor, { type, document, operation, detail }) {
    const opening = type === "retouch-recover" || (type === "retouch-project" && operation === "open");
    const state = JSON.parse(editor.state());
    return {
        type: "retouch-state", document, state, dirty: editor.dirty(),
        opening,
        bounds: detail || [...editor.bounds()], detailed: Boolean(detail), revision: editor.revision(),
        savePoint: Array.from(editor.save_point()), hasSelection: state.selection,
        outputBounds: Array.from(editor.bounds()),
        projectName: projectNames.get(document),
        stackProject: opening ? editor.stack_project() : undefined,
    };
}

async function linkCaptures(editor, stack, files, command) {
    const links = [];
    for (const [index, file] of files.entries()) {
        if (command?.cancelled) throw new Error("Export cancelled.");
        let digest = editor.known_fingerprint(index);
        if (!digest.length) {
            try {
                digest = new Uint8Array(await crypto.subtle.digest("SHA-256", await file.arrayBuffer()));
            } catch {
                // Already admitted repairs remain saveable when an untouched source is unavailable.
            }
        }
        links.push([file.name, digest.length ? [...digest] : null]);
    }
    editor.catalog(stack, JSON.stringify(links));
}

// Amortize synchronous FileReader overhead during sequential validation and paging.
// A single read-ahead window per file also bounds retained memory for large projects.
function fileRanges(file) {
    const reader = new FileReaderSync();
    let start = 0, bytes = new Uint8Array();
    return (at, count) => {
        if (at < start || at + count > start + bytes.length) {
            start = at;
            bytes = new Uint8Array(reader.readAsArrayBuffer(file.slice(at, at + Math.max(count, 512 * 1024))));
        }
        return bytes.subarray(at - start, at - start + count);
    };
}

async function openRetouchFile(file, originals) {
    if (file.size > 1024 * 1024 * 1024) throw new Error("The workfile exceeds this browser's supported size.");
    const range = fileRanges(file);
    let offset = 0;
    const read = limit => {
        const bytes = range(offset, limit);
        offset += bytes.length;
        return bytes;
    };
    const header = range(0, 8);
    if ([3, 5].includes(header[6])) {
        const hint = BrowserRetouch.linked_cache_hint(read);
        offset = 0;
        let cached;
        if (hint) {
            const [key, names] = JSON.parse(hint);
            try { cached = await readResultCache(await resultFile(key, false), names); }
            catch { /* A missing or stale cache is rebuilt from the linked originals. */ }
        }
        return BrowserRetouch.open_linked(await engine, read, originals, cached);
    }
    return BrowserRetouch.open_backed(read, (start, size) => ({
        read(at, count) {
            if (at < 0 || at + count > size) throw new Error("Retouch storage page is outside the original donor.");
            return range(start + at, count);
        },
        dispose() {},
    }));
}


async function scratchBacking() {
    if (!navigator.storage?.getDirectory) return null;
    const root = await navigator.storage.getDirectory();
    const directory = await root.getDirectoryHandle("pancake-retouch-scratch", { create: true });
    const name = crypto.randomUUID();
    const file = await directory.getFileHandle(name, { create: true });
    if (!file.createSyncAccessHandle) {
        await directory.removeEntry(name);
        return null;
    }
    const handle = await file.createSyncAccessHandle();
    let end = 0;
    return {
        append(bytes) {
            if (handle.write(bytes, { at: end }) !== bytes.length) throw new Error("Donor scratch storage is full.");
            end += bytes.length;
        },
        read(offset, count) {
            const bytes = new Uint8Array(count);
            if (handle.read(bytes, { at: offset }) !== count) throw new Error("Donor scratch storage is incomplete.");
            return bytes;
        },
        dispose() {
            handle.close();
            void directory.removeEntry(name).catch(() => {});
        },
    };
}


let recoveryDatabase;
function recoveryDb() {
    recoveryDatabase ??= new Promise((resolve, reject) => {
        const request = indexedDB.open("pancake-retouch-recovery", 1);
        request.onupgradeneeded = () => request.result.createObjectStore("checkpoints");
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
    });
    return recoveryDatabase;
}

function releaseCheckpoint(document) {
    pendingCheckpoints.get(document)?.snapshot.free();
    pendingCheckpoints.delete(document);
    journals.delete(document);
}

function queueCheckpoint(document, snapshot) {
    pendingCheckpoints.get(document)?.snapshot.free();
    pendingCheckpoints.set(document, { snapshot, updated: Date.now() });
    if (!writingCheckpoint) void writeCheckpoints();
}

async function writeCheckpoints() {
    writingCheckpoint = true;
    while (pendingCheckpoints.size) {
        const [document, { snapshot, updated }] = pendingCheckpoints.entries().next().value;
        pendingCheckpoints.delete(document);
        try {
            if (!navigator.storage?.getDirectory) throw new Error("Local recovery storage is unavailable.");
            postMessage({ type: "retouch-recovery-status", document, message: "Saving recovery copy…" });
            await writeCheckpoint(document, snapshot, updated);
            if (!pendingCheckpoints.has(document)) postMessage({ type: "retouch-recovery-status", document, message: "" });
        } catch (error) {
            postMessage({ type: "retouch-recovery-status", document, message: "Recovery could not be saved. " + diagnostic(error) });
        } finally {
            snapshot.free();
        }
    }
    writingCheckpoint = false;
}

function yieldToInput() {
    if (globalThis.scheduler?.yield) return scheduler.yield();
    return new Promise(resolve => {
        const { port1, port2 } = new MessageChannel();
        port1.onmessage = () => { port1.close(); port2.close(); resolve(); };
        port2.postMessage(null);
    });
}

// A recovered editor can still be reading pages long after a newer journal was
// published, including in a different tab. Hold shared leases for the worker's
// lifetime. Only journals created with this protocol are eligible for cleanup.
const journalLeases = new Map();
function retainJournal(name) {
    if (!navigator.locks || !name.startsWith("leased-")) return;
    if (!journalLeases.has(name)) {
        const ready = new Promise((resolve, reject) => {
            navigator.locks.request("pancake-recovery-" + name, { mode: "shared" }, () => {
                resolve();
                return new Promise(() => {});
            }).catch(reject);
        });
        journalLeases.set(name, ready);
    }
    return journalLeases.get(name);
}

async function pruneJournals(parent, current) {
    if (!navigator.locks) return;
    for await (const [name, directory] of parent.entries()) {
        if (directory.kind !== "directory" || name === current || !/^leased-[0-9a-f-]{36}$/.test(name)) continue;
        await navigator.locks.request("pancake-recovery-" + name, { ifAvailable: true }, async lock => {
            // A different worker may have published and closed since our transaction.
            if (lock && (await latestCheckpoint())?.name !== name) {
                await parent.removeEntry(name, { recursive: true });
            }
        });
    }
}

async function writeCheckpoint(document, snapshot, updated) {
    let journal = journals.get(document);
    if (!journal) {
        journal = { name: (navigator.locks ? "leased-" : "") + crypto.randomUUID(), assets: 0 };
        journals.set(document, journal);
    }
    const root = await navigator.storage.getDirectory();
    const parent = await root.getDirectoryHandle("pancake-retouch-recovery", { create: true });
    await retainJournal(journal.name);
    const directory = await parent.getDirectoryHandle(journal.name, { create: true });
    for (let index = journal.assets; index < snapshot.asset_count(); index++) {
        const file = await directory.getFileHandle("asset-" + index, { create: true });
        const handle = await file.createSyncAccessHandle();
        try {
            let offset = 0;
            handle.truncate(0);
            const stream = snapshot.stream(index);
            try {
                let start = performance.now();
                for (;;) {
                    const bytes = stream.next_chunk();
                    if (!bytes.length) break;
                    if (handle.write(bytes, { at: offset }) !== bytes.length) throw new Error("Recovery storage is full.");
                    offset += bytes.length;
                    if (performance.now() - start >= 8) {
                        await yieldToInput();
                        if (journals.get(document) !== journal) return;
                        start = performance.now();
                    }
                }
            } finally {
                stream.free();
            }
            handle.flush();
        } finally {
            handle.close();
        }
        journal.assets = index + 1;
    }
    const store = await recoveryDb();
    if (journals.get(document) !== journal) return;
    await new Promise((resolve, reject) => {
        const transaction = store.transaction("checkpoints", "readwrite");
        transaction.oncomplete = resolve;
        transaction.onabort = () => reject(transaction.error);
        transaction.objectStore("checkpoints").put({
            name: journal.name, count: snapshot.asset_count(), header: snapshot.header(), updated,
        }, "latest");
    });
    if (!journal.published) {
        journal.published = true;
        void pruneJournals(parent, journal.name).catch(() => {});
    }
}

async function latestCheckpoint() {
    const store = await recoveryDb();
    return new Promise((resolve, reject) => {
        const request = store.transaction("checkpoints").objectStore("checkpoints").get("latest");
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
    });
}

async function recoverEdits(after = 0) {
    const entry = await latestCheckpoint();
    if (!entry || (after && (entry.updated || 0) <= after)) return null;
    await retainJournal(entry.name);
    const root = await navigator.storage.getDirectory();
    const parent = await root.getDirectoryHandle("pancake-retouch-recovery");
    const directory = await parent.getDirectoryHandle(entry.name);
    // Immutable File snapshots outlive this call and allow random reads after restoration.
    const readers = [];
    for (let index = 0; index < entry.count; index++) {
        const file = await (await directory.getFileHandle("asset-" + index)).getFile();
        readers.push(fileRanges(file));
    }
    return BrowserRetouch.recover(entry.header, readers);
}
