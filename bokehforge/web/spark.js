import {
  AmbientLight, DirectionalLight, MathUtils, Scene, WebGLRenderer,
} from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { isMobile, PagedSplats, SparkRenderer, SplatFileType, SplatMesh } from "@sparkjsdev/spark";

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

function prepare(asset, signal, progress) {
  return new Promise((resolve, reject) => {
    const address = new URL("/api/splats/spark", location.href);
    address.protocol = location.protocol === "https:" ? "wss:" : "ws:";
    address.search = new URLSearchParams({ id: asset.id, v: asset.ply_version });
    const socket = new WebSocket(address);
    signal.addEventListener("abort", () => socket.close(), { once: true });
    socket.onmessage = (message) => {
      const { event, data } = JSON.parse(message.data);
      if (event === "progress") return progress(data.percent, data.message);
      if (event === "ready") resolve(data);
      else reject(new Error(data.message));
      socket.close();
    };
    socket.onclose = () => reject(new Error("Spark preparation disconnected. Reopen the splat to resume."));
  });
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
  constructor(fetchRange, onFailure) {
    super({ fileType: SplatFileType.RAD, fetchSource: { fetchRange } });
    this.onFailure = onFailure;
  }

  async fetchDecodeChunk(chunk) {
    try {
      return await super.fetchDecodeChunk(chunk);
    } catch (error) {
      if (!this.abortController.signal.aborted) this.onFailure(error.message);
      throw error;
    }
  }
}

export class ClientSplat {
  constructor(viewport, camera, invalidate, progress, mode, error) {
    this.camera = camera;
    this.progress = progress;
    this.mode = mode;
    this.invalidate = invalidate;
    this.error = error;
    this.controller = new AbortController();
    this.scene = new Scene();
    this.canvas = document.createElement("canvas");
    this.canvas.setAttribute("aria-hidden", "true");
    viewport.prepend(this.canvas);
  }

  async open(asset) {
    const { signal } = this.controller;
    const context = this.canvas.getContext("webgl2", { alpha: false, powerPreference: "high-performance" });
    if (!context) throw new Error("Spark needs WebGL 2. Choose Server to render on the host.");
    this.canvas.addEventListener("webglcontextlost", () => this.fail("Spark lost its graphics context."), { signal });
    this.renderer = new WebGLRenderer({ canvas: this.canvas, context });
    this.renderer.setClearColor(0x191919);
    const info = await prepare(asset, signal, this.progress);
    signal.throwIfAborted();
    this.progress(70, "Setting up Spark…");
    const mobile = isMobile();
    this.spark = new SparkRenderer({
      renderer: this.renderer, onDirty: this.invalidate,
      sortRadial: false, pagedExtSplats: true, accumExtSplats: true,
      preBlurAmount: info.antialias ? 0 : .3, blurAmount: info.antialias ? .3 : 0,
      coneFov0: 60, coneFov: 110, coneFoveate: .25, behindFoveate: .05,
      lodRenderScale: .25,
      maxPagedSplats: Math.min(mobile ? 64 : 128, Math.ceil(info.count / 65536)) * 65536,
    });
    matchCoverage(this.spark.material, info.antialias);
    this.scene.add(this.spark);
    if (asset.mesh) await this.loadMesh(asset, signal);
    signal.throwIfAborted();
    const url = "/api/splats/file?" + new URLSearchParams({
      id: asset.id, part: "spark", source: asset.ply_version, v: info.version,
    });
    // Spark schedules page reads in view priority order. Report transfer
    // progress for the first picture, then keep refining without blocking input.
    this.progress(80, "Opening Spark index…");
    const paged = new ViewPages(async (abort, offset, size) => {
      const range = { Range: `bytes=${offset}-${offset + size - 1}` };
      const root = offset > 0 && !this.rootReceived;
      if (this.presented) this.refinement();
      const result = await readBytes(url, abort, (fraction) => {
        if (root) this.progress(80 + Math.round(17 * fraction), "Streaming the first view…");
      }, range);
      if (root) {
        this.rootReceived = true;
        this.progress(98, "Drawing the first view…");
      }
      return result;
    }, (message) => this.fail(message));
    this.splats = new SplatMesh({ paged, raycastable: false });
    await Promise.all([paged.getRadMeta(), this.splats.initialized]);
    signal.throwIfAborted();
    this.scene.add(this.splats);
    return info.bounds;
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

  firstPicture() {
    return new Promise((resolve) => { this.first = resolve; });
  }

  move({ size: [width, height], mesh }) {
    if (this.controller.signal.aborted) return;
    try {
      if (this.canvas.width !== width || this.canvas.height !== height) this.renderer.setSize(width, height, false);
      if (this.mesh) this.mesh.visible = mesh;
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
    const fraction = ready === total ? 1 : ready / total;
    if (fraction !== this.lastFraction) {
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
    this.controller.abort();
    this.first?.(false);
    this.splats?.dispose();
    this.spark?.dispose();
    releaseMesh(this.mesh);
    this.renderer?.dispose();
    this.renderer?.forceContextLoss();
    this.canvas.remove();
  }
}
