import { MotionQuality } from "./spark-motion.js";
import { installDepthWorker } from "./spark-depth.js";
import { cachedKeys, read, readMany, save, savePage, unpack } from "./spark-cache.js";
import {
  AmbientLight, DirectionalLight, MathUtils, Scene, WebGLRenderer,
} from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { isMobile, PagedSplats, SparkRenderer, SplatFileType, SplatMesh } from "@sparkjsdev/spark";

// Spark treats any non-Windows touch screen as mobile, including Linux
// desktops with a mouse. Bound speculative reads more tightly on phones.
const compact = isMobile() && !matchMedia("(any-pointer: fine)").matches;

// Match splat-full.js: preserve the integrated opacity of classic PLYs at
// 640 px. Spark already has the projected 2D covariance in pixel units.
// Increase opacity first, widening the footprint only when alpha would clip.
function matchCoverage(material, antialias) {
  // PlayCanvas normalizes the Gaussian falloff to zero at sqrt(8) sigma.
  const falloff = "rgba.a * exp(-0.5 * z2)";
  if (!material.fragmentShader.includes(falloff)) throw new Error("Unsupported Spark falloff shader.");
  material.fragmentShader = material.fragmentShader.replace(falloff,
    "rgba.a * (exp(-0.5 * z2) - exp(-4.0)) / (1.0 - exp(-4.0))");
  if (antialias) return;
  const anchor = "float detOrig = a * d - b * b;";
  if (!material.vertexShader.includes(anchor)) throw new Error("Unsupported Spark coverage shader.");
  material.vertexShader = material.vertexShader.replace(anchor, `
    float ratio = max(renderSize.x, renderSize.y) / 640.0;
    if (ratio > 1.0 && rgba.a <= 1.0) {
        float area = max(a * d - b * b, 1e-12);
        float extra = 0.3 * (ratio * ratio - 1.0);
        float target = area + extra * (a + d + extra);
        float missing = rgba.a * rgba.a * target - area;
        if (missing > 0.0) {
            float halfTrace = 0.5 * (a + d);
            float variance = missing / (sqrt(halfTrace * halfTrace + missing) + halfTrace);
            a += variance;
            d += variance;
        }
        rgba.a = min(1.0, rgba.a * sqrt(target / area));
    }
    ${anchor}`);
}

async function readBytes(url, signal, progress, headers) {
  const response = await fetch(url, { signal, headers });
  if (!response.ok || (headers && response.status !== 206)) throw new Error("Could not load the Spark asset.");
  const length = Number(response.headers.get("Content-Length"));
  const buffer = new Uint8Array(length);
  let offset = 0;
  const reader = response.body.getReader();
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer.set(value, offset);
    offset += value.length;
    progress(offset / length);
  }
  if (offset !== length) throw new Error("Incomplete Spark download.");
  return buffer;
}

function releaseMesh(mesh) {
  mesh?.traverse((node) => {
    node.geometry?.dispose();
    for (const material of [node.material].flat()) {
      if (!material) continue;
      for (const map of Object.values(material)) {
        if (map?.isTexture) {
          map.source.data?.close?.();
          map.dispose();
        }
      }
      material.dispose();
    }
  });
}

// Spark retries failed pages internally. Surface errors and stop the pager
// so a failed download or decoder cannot leave a frozen viewport.
class ViewPages extends PagedSplats {
  constructor(url, fetchRange, onFailure, onStart) {
    super({ fileType: SplatFileType.RAD, fetchSource: { fetchRange } });
    this.url = url;
    this.onFailure = onFailure;
    this.onStart = onStart;
    this.hits = new Map();
  }

  async restore(plan, progress) {
    // Bound transient RAM. Never speculate over the network, even if the
    // camera moves or the browser has evicted part of a previous view.
    this.keys = await cachedKeys(this.url + "#");
    const chunks = (plan ?? [0]).slice(0, compact ? 8 : 32).filter(id => this.keys.has(this.url + "#" + id));
    const records = await readMany(chunks.map(id => this.url + "#" + id));
    let done = 0;
    const pages = await Promise.all(records.map(async record => {
      const page = await unpack(record);
      if (!this.abortController.signal.aborted) progress(++done / records.length);
      return page;
    }));
    if (this.abortController.signal.aborted) return;
    chunks.forEach((id, i) => {
      if (pages[i]) this.hits.set(id, pages[i]);
    });
  }

  async fetchDecodeChunk(chunk) {
    try {
      this.onStart?.(this);
      this.onStart = null;
      if (chunk === 0) {
        await this.restoring;
        this.abortController.signal.throwIfAborted();
        // Spark 2.4 starts with only the root. Give its pager the cached
        // children now, before the first worker traversal discovers them.
        for (const id of this.hits.keys()) {
          if (id !== 0) this.pager.fetchPriority.push({ splats: this, chunk: id });
        }
        // Only the cached batch bypasses the normal network concurrency limit.
        const limit = this.pager.numFetchers;
        try {
          this.pager.numFetchers = Math.max(limit, this.pager.fetchPriority.length);
          this.pager.driveFetchers();
        } finally {
          this.pager.numFetchers = limit;
        }
      }
      const key = this.url + "#" + chunk;
      const hit = this.hits.get(chunk) ?? (chunk !== 0 && this.keys.has(key) && await unpack(await read(key)));
      if (hit) {
        this.hits.delete(chunk);
        this.splatEncoding = hit.encoding;
        this.numSh = hit.numSh;
        return hit.data;
      }
      const data = await super.fetchDecodeChunk(chunk);
      this.keys.add(key);
      savePage(key, data, this.splatEncoding, this.numSh);
      return data;
    } catch (error) {
      if (!this.abortController.signal.aborted) this.onFailure(error.message);
      throw error;
    }
  }
}

export class ClientSplat {
  constructor(camera, invalidate, revision, home) {
    this.camera = camera;
    this.invalidate = invalidate;
    this.quality = new MotionQuality(invalidate);
    this.revision = revision;
    this.home = home;
    this.controller = new AbortController();
    this.scene = new Scene();
    this.canvas = document.createElement("canvas");
    this.canvas.setAttribute("aria-hidden", "true");
  }

  matches(revision) {
    return revision === this.revision && !this.controller.signal.aborted;
  }

  suspend() {
    if (this.lastFraction !== 1 || this.controller.signal.aborted ||
        compact || this.spark.pager.maxPages > 32) return false;
    this.quality.reset();
    this.canvas.remove();
    this.presented = false;
    this.first = null;
    this.lastFraction = null;
    return true;
  }

  async open(viewport, asset, info, view, progress, mode, error) {
    this.progress = progress;
    this.mode = mode;
    this.error = error;
    viewport.prepend(this.canvas);
    if (this.spark) return;
    const { signal } = this.controller;
    this.url = "/api/splats/file?" + new URLSearchParams({
      id: asset.id, part: "spark", source: asset.ply_version, v: info.version,
    });
    this.startView = JSON.stringify(view);
    const plan = this.restoreView(this.startView);
    this.progress(70, "Setting up Spark…");
    const context = this.canvas.getContext("webgl2", { alpha: false, powerPreference: "high-performance" });
    if (!context) throw new Error("Spark needs WebGL 2. Choose Server to render on the host.");
    this.canvas.addEventListener("webglcontextlost", () => this.fail("Spark lost its graphics context."), { signal });
    this.renderer = new WebGLRenderer({ canvas: this.canvas, context });
    this.renderer.setClearColor(0x191919);
    this.spark = new SparkRenderer({
      renderer: this.renderer, onDirty: this.invalidate,
      sortRadial: false, pagedExtSplats: true, accumExtSplats: true,
      preBlurAmount: info.antialias ? 0 : .3, blurAmount: info.antialias ? .3 : 0,
      coneFov0: 60, coneFov: 110, coneFoveate: .25, behindFoveate: .05,
      lodRenderScale: .25, lodRaycast: 0, numLodFetchers: compact ? 3 : 6,
      maxPagedSplats: Math.min(isMobile() ? 64 : 128, Math.ceil(info.count / 65536)) * 65536,
    });
    matchCoverage(this.spark.material, info.antialias);
    this.scene.add(this.spark);
    // Spark schedules page reads in view priority order. Report transfer
    // progress for the first picture, then keep refining without blocking input.
    this.progress(80, "Opening Spark index…");
    let rootOffset, firstRange;
    const fetchRange = async (abort, offset, size) => {
      if (offset === rootOffset && firstRange) {
        const pending = firstRange;
        firstRange = null;
        return pending;
      }
      const key = this.url + "/header/" + size;
      if (!offset) {
        const header = await read(key);
        if (header) return header;
      }
      const range = { Range: `bytes=${offset}-${offset + size - 1}` };
      const root = offset === rootOffset;
      // Give each range its own cache key. Chromium can serialize or
      // revalidate overlapping 206 responses for a single URL.
      const result = await readBytes(this.url + "&offset=" + offset, abort, (fraction) => {
        if (root) this.progress(80 + Math.round(17 * fraction), "Streaming the first view…");
      }, range);
      if (!offset) save(key, result);
      if (root) this.progress(98, "Drawing the first view…");
      return result;
    };
    const paged = new ViewPages(this.url, fetchRange, message => this.fail(message),
      pages => installDepthWorker(this.spark, pages, signal));
    const restoring = plan.then(chunks => paged.restore(chunks, fraction => {
      this.restored = fraction * .95;
      this.progress(80 + Math.round(17 * fraction), "Restoring cached detail…");
      if (this.preview?.isConnected) this.mode("restore", this.restored);
    }));
    this.splats = new SplatMesh({ paged, raycastable: false });
    const [{ meta, chunksStart }] = await Promise.all([
      paged.getRadMeta(), this.splats.initialized, asset.mesh && this.loadMesh(asset, signal),
    ]);
    signal.throwIfAborted();
    // Overlap the one mandatory cold range with worker and pager setup.
    // Spark consumes the same promise on its first decode, including errors.
    const root = meta.chunks[0];
    rootOffset = chunksStart + root.offset;
    paged.restoring = restoring.then(() => {
      if (!paged.hits.has(0) && !signal.aborted) {
        firstRange = fetchRange(signal, rootOffset, root.bytes);
        firstRange.catch(() => {});
      }
    });
    this.scene.add(this.splats);
  }

  async loadMesh(asset, signal) {
    const url = "/api/splats/file?" + new URLSearchParams({ id: asset.id, part: "mesh", v: asset.mesh_version });
    const bytes = await readBytes(url, signal, (fraction) =>
      this.progress(70 + Math.round(10 * fraction), "Loading the backing mesh…"));
    const { scene } = await new GLTFLoader().parseAsync(bytes.buffer, "");
    if (signal.aborted) {
      releaseMesh(scene);
      signal.throwIfAborted();
    }
    this.mesh = scene;
    const { translation = [0, 0, 0], rotation = [0, 0, 0], scale = 1 } = asset.mesh_transform ?? {};
    scene.position.fromArray(translation);
    scene.rotation.set(...rotation.map(MathUtils.degToRad), "XYZ");
    scene.scale.setScalar(scale);
    const key = new DirectionalLight(0xffffff, 2);
    key.color.setRGB(1, .96, .92);
    key.position.set(0, 1, 0).applyEuler(key.rotation.set(MathUtils.degToRad(42), 0, MathUtils.degToRad(-38), "ZYX"));
    this.scene.add(scene, key, new AmbientLight(0xffffff, .55));
  }

  viewKey(view) {
    // Two slots per revision keep repeated camera changes from filling
    // storage with pictures and pushing out the actual Gaussian pages.
    return this.revision + (view === this.home ? "/home" : "/last");
  }

  async restoreView(view) {
    const record = await read(this.viewKey(view));
    if (record?.view !== view) return;
    if (record.image && !this.controller.signal.aborted) this.showSnapshot(record.image, view);
    return record.chunks;
  }

  async showSnapshot(image, view) {
    const preview = new Image();
    preview.className = "splat-snapshot";
    preview.alt = "";
    preview.src = URL.createObjectURL(image);
    try {
      await preview.decode();
      if (this.controller.signal.aborted || this.presented || this.view && this.view !== view) return;
      this.preview = preview;
      this.saved = view;
      this.canvas.parentElement.append(preview);
      this.mode("restore", this.restored ?? 0);
    } catch {
      // An unreadable preview should never prevent a live render.
    } finally {
      URL.revokeObjectURL(preview.src);
    }
  }

  remember(view, pages) {
    if (this.saved === view || this.encoding) return;
    this.saved = view;
    const key = this.viewKey(view);
    const chunks = pages.map(page => page.chunk);
    save(key, { view, chunks });
    // WebGL's drawing buffer is valid only during this frame. Limit to
    // one encoder and request a fresh draw if the camera settled again.
    this.encoding = true;
    this.canvas.toBlob(image => {
      this.encoding = false;
      if (image) save(key, { view, chunks, image });
      if (this.presented && this.view !== view && !this.controller.signal.aborted) this.invalidate();
    }, "image/png");
  }

  firstPicture() {
    return new Promise((resolve) => { this.first = resolve; });
  }

  move(view) {
    if (!this.first) return;
    this.view = JSON.stringify(view);
    if (this.view !== this.startView && this.preview?.isConnected) {
      this.preview.remove();
      this.lastFraction = null;
      this.mode(null);
    }
    if (this.controller.signal.aborted) return;
    try {
      const { size: [width, height], budget } = this.quality.update(view, performance.now());
      this.spark.lodSplatCount = budget;
      // Leave time between ordering texture uploads. The live camera
      // still draws on every input frame while the next sort is pending.
      this.spark.minSortIntervalMs = budget ? 24 : 0;
      if (this.canvas.width !== width || this.canvas.height !== height) this.renderer.setSize(width, height, false);
      if (this.mesh) this.mesh.visible = view.mesh;
      this.renderer.render(this.scene, this.camera);
      if (!this.presented && this.spark.activeSplats > 0) {
        this.presented = true;
        this.first(true);
      }
      if (this.presented) this.refinement();
    } catch (error) {
      this.fail(error.message);
    }
  }

  refinement() {
    // The requested set changes with the camera. Count only pages selected
    // for this view that fit in the GPU cache.
    const pager = this.spark.pager;
    const total = Math.min(pager.fetchPriority.length, pager.maxPages);
    let ready = 0;
    for (let i = 0; i < total; ++i) {
      const { splats, chunk } = pager.fetchPriority[i];
      if (pager.getSplatsChunk(splats, chunk)) ready++;
    }
    const spark = this.spark;
    // Resident pages still have to go through traversal, GPU upload,
    // accumulation and sorting before the new mapping is on screen.
    const settled = spark.lodSplatCount === undefined && ready === total &&
      !pager.isPending() && !pager.readyUploads.length &&
      !spark.lodDirty && spark.lastLod === spark.currentLod &&
      !spark.sorting && !spark.sortDirty && spark.display === spark.current;
    const fraction = settled ? 1 : Math.min(.99, ready / Math.max(1, total));
    if (settled) {
      this.preview?.remove();
      this.preview = null;
      this.remember(this.view, pager.fetchPriority.slice(0, total));
    }
    if (fraction !== this.lastFraction || (settled && this.settledView !== this.view)) {
      if (settled) this.settledView = this.view;
      this.lastFraction = fraction;
      this.mode(fraction < 1 ? "refine" : "spark", fraction);
    }
  }

  fail(message) {
    if (this.controller.signal.aborted) return;
    this.close();
    this.error(message + " Reopen the splat or choose Server.");
  }

  close() {
    if (this.controller.signal.aborted) return;
    this.quality.reset();
    this.controller.abort();
    this.preview?.remove();
    this.first?.(false);
    this.splats?.dispose();
    this.spark?.dispose();
    releaseMesh(this.mesh);
    this.renderer?.dispose();
    this.renderer?.forceContextLoss();
    this.canvas.remove();
  }
}
