import {
  AppBase, AppOptions, ASPECT_MANUAL, Asset, BlendState, CameraComponentSystem, Color, ContainerHandler, Entity,
  FILLMODE_NONE, GSplatComponentSystem, GSplatHandler, GSPLATDATA_LARGE, GSPLAT_RENDERER_RASTER_GPU_SORT,
  LightComponentSystem, PIXELFORMAT_RGBA8, RenderComponentSystem, RenderTarget, RESOLUTION_FIXED,
  SEMANTIC_POSITION, ShaderUtils, Texture, TextureHandler, WebgpuGraphicsDevice, drawQuadWithShader,
} from "playcanvas";

// Classic PLYs use an uncompensated variance of 0.3 pixels squared.
// Preserve integrated opacity (alpha * sqrt(det(covariance))) at the
// 640px preview scale, independent of display density and network bitrate.
// Assets trained with antialiasing already get PlayCanvas's compensation.
const coverageModifier = `
var<private> opacityScale: f32 = 1.0;
fn modifySplatCenter(center: ptr<function, vec3f>) {}
fn modifySplatColor(center: vec3f, color: ptr<function, vec4f>) {
    if (opacityScale > 1.0) { (*color).a = min(1.0, (*color).a * opacityScale); }
}
fn modifySplatRotationScale(original: vec3f, center: vec3f, rotation: ptr<function, vec4f>, scale: ptr<function, vec3f>) {
    #ifndef GSPLAT_AA
        let ratio = max(uniforms.viewportWidth, uniforms.viewportHeight) / 640.0;
        if (ratio <= 1.0) { return; }
        let view = uniforms.viewMatrix;
        let pos = (view * vec4f(center, 1.0)).xyz;
        if (pos.z >= 0.0) { return; }

        // Project the Gaussian axes as in PlayCanvas computeSplatCov.
        // Its focal length is in twice-pixel units. Work in actual pixels.
        let depth = max(-pos.z, 0.001);
        let pixel = 2.0 * depth / uniforms.focalY;
        let basis = mat3x3f(view[0].xyz, view[1].xyz, view[2].xyz);
        let axes = transpose(basis * mat3x3f(quatToMat3(half4((*rotation).wxyz))));
        let u = *scale * (axes[0] + axes[2] * pos.x / depth) / pixel;
        let v = *scale * (axes[1] + axes[2] * pos.y / depth) / pixel;
        let area = cross(u, v);
        let trace = dot(u, u) + dot(v, v);
        // det(C + kI) = det(C) + k * (trace(C) + k).
        let nativeVariance = GSPLAT_LOWPASS * 0.25;
        let det = dot(area, area) + nativeVariance * (trace + nativeVariance);
        let previewVariance = nativeVariance * ratio * ratio;
        let targetDet = dot(area, area) + previewVariance * (trace + previewVariance);
        opacityScale = sqrt(targetDet / det);

        // Keep the native detail where possible. Only widen a splat if
        // matching preview coverage would otherwise require alpha > 1.
        let alpha = min(getOpacity(), 1.0);
        let missing = alpha * alpha * targetDet - det;
        if (missing > 0.0) {
            let halfTrace = 0.5 * trace + nativeVariance;
            let variance = missing / (sqrt(halfTrace * halfTrace + missing) + halfTrace);
            *scale = sqrt(*scale * *scale + vec3f(variance * pixel * pixel));
        }
    #endif
}`;

// Average the exact source area covered by each outgoing pixel. The ratio
// can be fractional and varies independently on each axis for even NV12 sizes.
const resizeFragment = `
varying vUv0: vec2f;
var viewportImage: texture_2d<f32>;
uniform outputSize: vec2f;

@fragment fn fragmentMain(input: FragmentInput) -> FragmentOutput {
    let size = vec2f(textureDimensions(viewportImage));
    let pixel = floor(input.position.xy);
    let lo = pixel * size / uniform.outputSize;
    let hi = (pixel + 1.0) * size / uniform.outputSize;
    var rgb = vec3f(0.0);
    for (var y = floor(lo.y); y < hi.y; y += 1.0) {
        let dy = min(y + 1.0, hi.y) - max(y, lo.y);
        for (var x = floor(lo.x); x < hi.x; x += 1.0) {
            let dx = min(x + 1.0, hi.x) - max(x, lo.x);
            rgb += textureLoad(viewportImage, vec2i(i32(x), i32(y)), 0).rgb * (dx * dy);
        }
    }
    var output: FragmentOutput;
    output.color = vec4f(rgb / ((hi.x - lo.x) * (hi.y - lo.y)), 1.0);
    return output;
}`;

function renderTarget(device, name, depth) {
  const colorBuffer = new Texture(device, {
    name, width: 1, height: 1, format: PIXELFORMAT_RGBA8, mipmaps: false,
  });
  return new RenderTarget({ name, colorBuffer, depth });
}

export class FullSplatRenderer {
  static async create(canvas, onError) {
    const adapter = await navigator.gpu?.requestAdapter({ powerPreference: "high-performance" });
    if (!adapter || adapter.info.isFallbackAdapter) throw new Error("Stackroom needs hardware WebGPU on the renderer host.");
    const device = new WebgpuGraphicsDevice(canvas, { alpha: false, antialias: false, powerPreference: "high-performance" });
    try {
      await device.initWebGpu();
    } catch (error) {
      device.destroy();
      throw error;
    }
    const app = new AppBase(canvas);
    const options = new AppOptions();
    options.graphicsDevice = device;
    options.componentSystems = [CameraComponentSystem, LightComponentSystem, RenderComponentSystem, GSplatComponentSystem];
    options.resourceHandlers = [ContainerHandler, GSplatHandler, TextureHandler];
    app.init(options);
    device.on("devicelost", onError);
    const renderer = new FullSplatRenderer(app);
    renderer.adapter = {
      vendor: adapter.info.vendor, description: adapter.info.description,
      backend: adapter.info.backend ?? "WebGPU",
    };
    return renderer;
  }

  constructor(app) {
    this.app = app;
    this.fileNumber = 0;
    app.setCanvasFillMode(FILLMODE_NONE);
    app.setCanvasResolution(RESOLUTION_FIXED, 1, 1);
    const params = app.scene.gsplat;
    params.renderer = GSPLAT_RENDERER_RASTER_GPU_SORT;
    params.dataFormat = GSPLATDATA_LARGE;
    params.splatBudget = 0;
    params.minPixelSize = 0;
    params.minContribution = 0;
    params.foveationStrength = 0;
    // PlayCanvas floors the color update distance at a one-unit scene scale.
    // For small assets, refresh view-dependent colors on every camera move.
    params.colorUpdateAngle = 0;
    params.material.getShaderChunks("wgsl").set("gsplatModifyVS", coverageModifier);
    params.material.update();
    this.camera = new Entity("View");
    this.camera.addComponent("camera", { clearColor: new Color(25 / 255, 25 / 255, 25 / 255) });
    this.camera.camera.aspectRatioMode = ASPECT_MANUAL;
    this.target = renderTarget(app.graphicsDevice, "Stackroom viewport", true);
    this.camera.camera.renderTarget = this.target;
    this.motion = renderTarget(app.graphicsDevice, "Stackroom motion", false);
    this.resizeShader = ShaderUtils.createShader(app.graphicsDevice, {
      uniqueName: "StackroomResize", attributes: { vertex_position: SEMANTIC_POSITION },
      vertexChunk: "fullscreenQuadVS", fragmentWGSL: resizeFragment,
    });
    app.root.addChild(this.camera);
    app.scene.ambientLight.set(.55, .55, .55);
    const key = new Entity("Key light");
    key.addComponent("light", { type: "directional", color: new Color(1, .96, .92), intensity: 2 });
    key.setEulerAngles(42, 0, -38);
    app.root.addChild(key);
  }

  fitsProjectionBuffer(count) {
    // PlayCanvas 2.24.4 uses 32 bytes of projection storage per Gaussian.
    return count * 32 <= this.app.graphicsDevice.wgpu.limits.maxStorageBufferBindingSize;
  }

  async read(url, type, filename, signal, progress) {
    const response = await fetch(url, { signal });
    if (!response.ok) throw new Error(`Could not open the ${type === "gsplat" ? "Gaussian PLY" : "backing mesh"}.`);
    const contents = type === "gsplat" ? response : await response.arrayBuffer();
    signal.throwIfAborted();
    // PlayCanvas keys in-flight parses by URL. Give each response its own key so a
    // reselected asset cannot join the aborted parse of an earlier response.
    const file = new Asset(filename, type, { url: `${url}#${++this.fileNumber}`, filename, contents }, { reorder: false });
    this.app.assets.add(file);
    let previous;
    if (progress) {
      file.on("progress", (loaded, total) => {
        const percent = total ? Math.min(100, Math.round(100 * loaded / total)) : null;
        if (!signal.aborted && percent !== previous) {
          previous = percent;
          progress(percent);
        }
      });
    }
    try {
      await new Promise((resolve, reject) => {
        file.once("load", resolve);
        file.once("error", reject);
        this.app.assets.load(file);
      });
      signal.throwIfAborted();
      return file;
    } catch (error) {
      this.release(file);
      throw error;
    }
  }

  async load(asset, { ply, backing }, signal, onProgress) {
    const files = [];
    const group = new Entity("Asset");
    try {
      const file = await this.read(ply, "gsplat", "source.ply", signal, onProgress);
      files.push(file);
      if (file.resource.numSplats !== asset.gaussians) throw new Error("The PLY Gaussian count changed. Refresh the library.");
      const node = new Entity("Gaussians");
      node.addComponent("gsplat", { unified: true, asset: file });
      group.addChild(node);
      let mesh;
      if (backing) {
        onProgress(null, "Loading the backing mesh…");
        const glb = await this.read(backing, "container", "backing.glb", signal);
        files.push(glb);
        mesh = glb.resource.instantiateRenderEntity();
        const { translation = [0, 0, 0], rotation = [0, 0, 0], scale = 1 } = asset.mesh_transform ?? {};
        // Match the XYZ local rotation used by saved mesh transforms.
        const [x, y, z] = rotation;
        mesh.rotateLocal(x, 0, 0);
        mesh.rotateLocal(0, y, 0);
        mesh.rotateLocal(0, 0, z);
        mesh.setLocalPosition(...translation);
        mesh.setLocalScale(scale, scale, scale);
        group.addChild(mesh);
      }
      signal.throwIfAborted();
      this.app.root.addChild(group);
      this.loaded = { group, files, mesh };
      this.renderedRevision = undefined;
      const { aabb } = file.resource;
      return [aabb.getMin().toArray(), aabb.getMax().toArray()];
    } catch (error) {
      group.destroy();
      files.forEach((file) => this.release(file));
      throw error;
    }
  }

  release(file) {
    file.unload();
    this.app.assets.remove(file);
    file.off();
  }

  clear() {
    if (!this.loaded) return;
    const { group, files } = this.loaded;
    this.loaded = null;
    group.destroy();
    // Let PlayCanvas retire the old camera's work buffers before unloading
    // the PLY, including when the next view uses the other canvas.
    if (!this.app.graphicsDevice.contextLost) this.draw();
    files.forEach((file) => this.release(file));
  }

  async capture(view) {
    const { width, height } = view;
    // The splat filter is measured in render pixels. Changing the projection
    // resolution changes coverage and opacity, even for an identical pose.
    // Composite once at device resolution and reuse that image on settle.
    if (this.renderedRevision !== view.revision) {
      this.target.resize(...view.size);
      this.camera.setPosition(...view.position);
      this.camera.setRotation(...view.quaternion);
      this.camera.camera.aspectRatio = view.size[0] / view.size[1];
      this.camera.camera.fov = view.fov;
      [this.camera.camera.nearClip, this.camera.camera.farClip] = view.clip;
      if (this.loaded.mesh) this.loaded.mesh.enabled = view.mesh;
      this.draw();
      this.renderedRevision = view.revision;
    }
    let source = this.target;
    if (width !== source.width || height !== source.height) {
      const device = this.app.graphicsDevice;
      this.motion.resize(width, height);
      device.scope.resolve("viewportImage").setValue(source.colorBuffer);
      device.scope.resolve("outputSize").setValue([width, height]);
      device.setBlendState(BlendState.NOBLEND);
      drawQuadWithShader(device, this.motion, this.resizeShader);
      source = this.motion;
    }
    return source.colorBuffer.read(0, 0, width, height, { immediate: true });
  }

  draw() {
    this.app.update(0);
    this.app.fire("framerender");
    this.app.render();
    this.app.fire("frameend");
  }
}
