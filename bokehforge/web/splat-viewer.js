import { Box3, MathUtils, Matrix4, PerspectiveCamera, Quaternion, Vector3 } from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RemoteSplat } from "./splat-remote.js";

const MOVEMENT = new Set(["KeyW", "KeyS", "KeyA", "KeyD", "KeyR", "KeyF", "KeyQ", "KeyE",
  "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Equal", "Minus"]);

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

export class SplatViewer {
  constructor(viewport, video, still, controls, onError) {
    this.viewport = viewport;
    this.still = still;
    this.video = video;
    this.controls = controls;
    this.onError = onError;
    this.camera = new PerspectiveCamera(50, 1, .001, 1000);
    this.target = new Vector3();
    this.radius = 1;
    this.distance = 1;
    this.keys = new Set();
    this.parked = [];
    this.lastTime = 0;
    this.mode = "orbit";
    this.frame = 0;
    this.resize = new ResizeObserver(() => this.resizeCanvas());
    this.resize.observe(viewport);
    this.setOrbit();
    this.bindCameraControls();
    window.addEventListener("resize", () => this.resizeCanvas());
  }

  resizeCanvas() {
    const width = this.viewport.clientWidth;
    const height = this.viewport.clientHeight;
    if (!width || !height) return;
    const ratio = Math.min(devicePixelRatio || 1, 4096 / Math.max(width, height), Math.sqrt(3840 * 2160 / (width * height)));
    this.size = [Math.max(1, Math.floor(width * ratio)), Math.max(1, Math.floor(height * ratio))];
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.invalidate();
  }

  setOrbit() {
    this.orbit?.dispose();
    this.orbit = new OrbitControls(this.camera, this.viewport);
    this.orbit.enableDamping = false;
    this.orbit.screenSpacePanning = true;
    this.orbit.enabled = this.mode === "orbit";
    this.orbit.target.copy(this.target);
    this.orbit.addEventListener("change", () => this.invalidate());
  }

  clear(keepCamera = false) {
    if (!keepCamera) this.cameraAssetId = null;
    this.loadToken?.abort();
    this.loadToken = null;
    if (this.renderer?.suspend?.()) {
      this.parked.push(this.renderer);
    } else {
      this.renderer?.close();
    }
    this.renderer = null;
    this.asset = null;
    this.keys.clear();
  }

  prepareView(asset, bounds, keepCamera) {
    const size = bounds.getSize(new Vector3());
    if (!Number.isFinite(size.length()) || bounds.isEmpty()) throw new Error("This asset has no finite bounds.");
    this.asset = asset;
    this.cameraAssetId = asset.id;
    bounds.getCenter(this.target);
    this.radius = Math.max(this.renderer?.subjectRadius ?? size.length() / 2, 1e-5);
    if (asset.orbit_center) {
      const pivot = new Vector3().fromArray(asset.orbit_center);
      this.radius += this.target.distanceTo(pivot);
      this.target.copy(pivot);
    }
    this.camera.near = this.radius / 100000;
    this.camera.far = this.radius * 1000;
    this.camera.up.set(0, asset.up === "z" ? 0 : 1, asset.up === "z" ? 1 : 0);
    this.resizeCanvas();
    if (!keepCamera) {
      this.distance = this.radius;
      this.setOrbit();
      this.reset();
    }
    this.setMeshVisible(this.meshVisible);
  }

  pose() {
    return {
      size: this.size, position: this.camera.position.toArray(), quaternion: this.camera.quaternion.toArray(),
      clip: [this.camera.near, this.camera.far], fov: this.camera.fov, mesh: this.meshVisible,
    };
  }

  restoreCamera(revision) {
    const saved = history.state?.spark;
    if (saved?.revision !== revision) return;
    this.distance = saved.distance;
    this.orbit.target.fromArray(saved.target);
    this.camera.position.fromArray(saved.position);
    this.camera.quaternion.fromArray(saved.quaternion);
    this.setFov(saved.fov);
    this.setMeshVisible(saved.mesh);
    this.controls.views.value = saved.view;
    this.controls.mode.value = saved.mode;
    this.controls.mode.dispatchEvent(new Event("change"));
  }

  rememberCamera(revision) {
    const spark = {
      asset: this.asset.id, revision, ...this.pose(), distance: this.distance, target: this.orbit.target.toArray(),
      mode: this.mode, view: this.controls.views.value,
    };
    try {
      history.replaceState({ spark }, "");
    } catch { /* Browsers can throttle history writes. */ }
  }

  async load(asset, onProgress, onMode, backend = "spark") {
    const keepCamera = this.cameraAssetId === asset.id;
    if (!keepCamera) this.meshVisible = true;
    this.clear(keepCamera);
    const token = this.loadToken = new AbortController();
    const fail = (message) => {
      if (token === this.loadToken) this.onError(message);
    };
    const configure = bounds => this.prepareView(asset,
      new Box3(new Vector3().fromArray(bounds[0]), new Vector3().fromArray(bounds[1])), keepCamera);
    try {
      if (asset.format !== "blend" && backend === "spark") {
        const [{ ClientSplat }, info] = await Promise.all([
          import("./spark.js"), prepare(asset, token.signal, onProgress),
        ]);
        token.signal.throwIfAborted();
        const revision = JSON.stringify([asset.id, asset.ply_version, info.version,
          asset.mesh_version, asset.mesh_transform, info.antialias]);
        configure(info.bounds);
        const home = keepCamera ? null : JSON.stringify(this.pose());
        if (!keepCamera) this.restoreCamera(revision);
        // Keep at most one previous desktop scene after the swap. Discard
        // it too when opening a large scene that needs more GPU memory.
        const index = this.parked.findIndex(scene => scene.matches(revision));
        if (index >= 0) this.renderer = this.parked.splice(index, 1)[0];
        const limit = info.count > 32 * 65536 ? 0 : 1;
        while (this.parked.length > limit) this.parked.shift().close();
        this.renderer ??= new ClientSplat(this.camera, () => this.invalidate(), revision, home);
        await this.renderer.open(this.viewport, asset, info, this.pose(), onProgress, (mode, fraction) => {
          if (token !== this.loadToken) return;
          if (mode === "spark") this.rememberCamera(revision);
          onMode(mode, fraction);
        }, fail);
      } else {
        this.renderer = new RemoteSplat(this.video, this.still, onProgress, onMode, fail);
        const bounds = await this.renderer.open(asset);
        if (!bounds || token !== this.loadToken) return false;
        configure(bounds);
      }
      if (token !== this.loadToken) return false;
      this.invalidate();
      return await this.renderer.firstPicture();
    } catch (error) {
      if (token !== this.loadToken) return false;
      this.renderer?.close();
      throw error;
    }
  }

  setMeshVisible(visible) {
    this.meshVisible = visible;
    this.invalidate();
  }

  setFov(fov) {
    this.camera.fov = fov;
    this.camera.updateProjectionMatrix();
    this.controls.fov.value = String(Math.round(fov));
    this.invalidate();
  }

  fit(direction, viewUp) {
    if (!this.asset) return;
    const zUp = this.asset.up === "z";
    const back = new Vector3().fromArray(direction ?? this.asset.direction ?? (zUp ? [1.3, -3.7, 2.4] : [0, 0, 1]));
    if (back.lengthSq() === 0) back.set(0, zUp ? -1 : 0, zUp ? 0 : 1);
    const halfFov = MathUtils.degToRad(this.camera.fov / 2);
    const limitingFov = Math.min(halfFov, Math.atan(Math.tan(halfFov) * this.camera.aspect));
    this.distance = 1.1 * this.radius / Math.sin(limitingFov);
    const position = this.target.clone().addScaledVector(back.normalize(), this.distance);
    const orientation = viewUp && new Quaternion().setFromRotationMatrix(new Matrix4().lookAt(position, this.target, viewUp));
    this.orbit.target.copy(this.target);
    this.placeCamera(position, orientation);
  }

  showPole(sign) {
    const back = this.camera.up.clone().multiplyScalar(sign);
    const viewUp = back.clone().cross(new Vector3(1, 0, 0));
    this.fit(back.toArray(), viewUp);
  }

  reset() {
    this.applyView(0);
  }

  applyView(index) {
    if (!this.asset) return;
    const view = this.asset.views[index];
    if (!view) {
      this.setFov(50);
      this.fit();
      return;
    }
    const halfFov = MathUtils.degToRad(view.fov / 2);
    const fitAspect = Math.max(1, view.aspect / this.camera.aspect);
    this.setFov(Math.min(150, MathUtils.radToDeg(2 * Math.atan(Math.tan(halfFov) * fitAspect))));
    const position = new Vector3().fromArray(view.position);
    const [w, x, y, z] = view.quaternion;
    const orientation = new Quaternion(x, y, z, w).normalize();
    const forward = new Vector3(0, 0, -1).applyQuaternion(orientation);
    const towardSubject = new Vector3().subVectors(this.target, position).dot(forward);
    this.distance = Math.max(towardSubject, this.radius * .08);
    this.orbit.target.copy(position).addScaledVector(forward, this.distance);
    this.placeCamera(position, orientation);
  }

  placeCamera(position, orientation) {
    this.camera.position.copy(position);
    this.orbit.update();
    if (orientation) {
      // OrbitControls nudges exact poles to avoid a singularity when dragging.
      this.camera.position.copy(position);
      this.camera.quaternion.copy(orientation);
    }
    this.invalidate();
  }

  setMode(mode) {
    if (mode === this.mode) return;
    this.mode = mode;
    this.keys.clear();
    this.orbit.enabled = mode === "orbit";
    if (this.orbit.enabled) {
      const forward = this.camera.getWorldDirection(new Vector3());
      this.orbit.target.copy(this.camera.position).addScaledVector(forward, this.distance);
      this.orbit.update();
    } else {
      this.distance = this.camera.position.distanceTo(this.orbit.target);
    }
    this.invalidate();
  }

  bindCameraControls() {
    const element = this.viewport;
    let pointer = null;
    element.addEventListener("pointerdown", (event) => {
      element.focus({ preventScroll: true });
      if (this.mode !== "fly" || event.button !== 0) return;
      pointer = { id: event.pointerId, x: event.clientX, y: event.clientY };
      element.setPointerCapture(pointer.id);
    });
    element.addEventListener("pointermove", (event) => {
      if (this.mode !== "fly" || event.pointerId !== pointer?.id) return;
      this.camera.rotateY((pointer.x - event.clientX) * .003);
      this.camera.rotateX((pointer.y - event.clientY) * .003);
      pointer.x = event.clientX;
      pointer.y = event.clientY;
      this.invalidate();
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
      element.addEventListener(type, (event) => {
        if (event.pointerId === pointer?.id) pointer = null;
      });
    }
    element.addEventListener("wheel", (event) => {
      if (this.mode !== "fly") return;
      event.preventDefault();
      const pixels = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? element.clientHeight : 1);
      this.camera.translateZ(MathUtils.clamp(pixels / 100, -1, 1) * this.distance * .12);
      this.invalidate();
    }, { passive: false });
    element.addEventListener("keydown", (event) => {
      if (event.ctrlKey || event.metaKey || event.altKey || !MOVEMENT.has(event.code)) return;
      event.preventDefault();
      if (this.keys.has(event.code)) return;
      this.advanceKeys(performance.now());
      this.keys.add(event.code);
      this.invalidate();
    });
    element.addEventListener("keyup", (event) => {
      if (!this.keys.has(event.code)) return;
      this.advanceKeys(performance.now());
      this.keys.delete(event.code);
      this.invalidate();
    });
    element.addEventListener("blur", () => this.keys.clear());
  }

  advanceKeys(time) {
    // Input events can arrive after the timestamp of the next animation
    // frame. Keep time monotonic and preserve sub-10 ms ProMotion frames.
    const dt = Math.min(.065, (time - this.lastTime) / 1000);
    if (dt > 0 && this.keys.size && this.asset) this.navigate(dt);
    this.lastTime = Math.max(this.lastTime, time);
  }

  navigate(dt) {
    const held = (key) => this.keys.has(key) ? 1 : 0;
    const yaw = held("ArrowLeft") - held("ArrowRight");
    const pitch = held("ArrowUp") - held("ArrowDown");
    const side = held("KeyD") - held("KeyA");
    const rise = held("KeyR") - held("KeyF");
    const depth = held("KeyS") + held("Minus") - held("KeyW") - held("Equal");
    if (this.mode === "orbit") {
      const offset = this.camera.position.clone().sub(this.orbit.target);
      const speed = Math.max(this.radius * .02, offset.length()) * dt;
      if (yaw || pitch) {
        offset.applyAxisAngle(this.camera.up, yaw * dt);
        if (pitch) {
          const polar = offset.angleTo(this.camera.up);
          const right = this.camera.up.clone().cross(offset).normalize();
          if (!right.lengthSq()) right.set(1, 0, 0).applyQuaternion(this.camera.quaternion);
          offset.applyAxisAngle(right, MathUtils.clamp(polar + pitch * dt, 0, Math.PI) - polar);
        }
      }
      const pan = new Vector3(side * speed, rise * speed, 0).applyQuaternion(this.camera.quaternion);
      this.orbit.target.add(pan);
      this.camera.position.copy(this.orbit.target).addScaledVector(offset, Math.exp(depth * dt));
      this.orbit.update();
    } else {
      const speed = this.distance * .8 * dt;
      this.camera.translateX(side * speed).translateY(rise * speed).translateZ(depth * speed);
      this.camera.rotateY(yaw * dt).rotateX(pitch * dt).rotateZ((held("KeyQ") - held("KeyE")) * dt);
    }
  }

  invalidate() {
    if (this.frame) return;
    this.frame = requestAnimationFrame((time) => {
      this.frame = 0;
      this.advanceKeys(time);
      if (this.keys.size && this.asset) this.invalidate();
      if (this.asset && this.size) {
        this.renderer?.move(this.pose());
      }
    });
  }
}
