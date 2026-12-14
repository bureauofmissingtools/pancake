// Stackroom has one static, untransformed RAD mesh. Project its existing
// centers off the render thread instead of reading depth pixels back from
// WebGL. Spark still handles the radix sort and ordering upload.
export function depthWorker(scope) {
  const pages = [];
  let indices;
  scope.onmessage = ({ data }) => {
    if (data.page !== undefined) {
      // Spark 2.4 extended splats store XYZ as floats and alpha as a half
      // in the low word. Replace the slot on eviction, just like the GPU.
      const words = data.words;
      const centers = new Float32Array(words.buffer);
      for (let i = 0; i < words.length; i += 4) {
        if (!(words[i + 3] & 0x7fff)) centers[i] = NaN;
      }
      pages[data.page] = centers;
      return;
    }
    if (data.indices) indices = data.indices;
    const [ox, oy, oz] = data.origin;
    const [dx, dy, dz] = data.direction;
    const depths = new Float32Array(indices.length);
    for (let i = 0; i < indices.length; ++i) {
      const index = indices[i];
      const centers = pages[index >>> 16];
      const j = (index & 65535) * 4;
      // Match OutputSplatDepth with sortRadial=false, including its bias.
      const depth = (centers[j] - ox) * dx + (centers[j + 1] - oy) * dy + (centers[j + 2] - oz) * dz + 100;
      depths[i] = Number.isFinite(depth) ? depth : Infinity;
    }
    scope.postMessage(depths, [depths.buffer]);
  };
}

// Keep the adapter to Spark 2.4's internal readbackDepth isolated here.
// Install before the first page arrives. Only mirror the layers actually
// written, since the pager can reuse a slot while a new chunk is in flight.
export function installDepthWorker(spark, paged, signal) {
  const pager = paged.pager;
  if (signal.aborted || !pager.extSplats || pager.pageSplats !== 65536 || spark.sortRadial || !spark.readbackDepth) return;
  const texture = pager.packedTexture.value;
  const source = new Blob([`(${depthWorker})(self)`], { type: "text/javascript" });
  const url = URL.createObjectURL(source);
  let worker;
  try {
    worker = new Worker(url);
  } catch {
    // A browser may limit the number of workers. Keep Spark's GPU path.
    return;
  } finally {
    URL.revokeObjectURL(url);
  }
  const addLayer = texture.addLayerUpdate;
  const readback = spark.readbackDepth;
  // Spark normally yields before reading the GPU. Capture the CPU mapping
  // synchronously instead, before the next traversal can change the indices.
  const pause = spark.readPause;
  spark.readPause = 0;
  let mapping, pending;
  texture.addLayerUpdate = function(page) {
    addLayer.call(this, page);
    const offset = page * 65536 * 4;
    const words = this.image.data.slice(offset, offset + 65536 * 4);
    worker.postMessage({ page, words }, [words.buffer]);
  };
  // Spark serializes sorts. Snapshot the LoD indices for this accumulator
  // before another traversal can overwrite them. Camera motion alone only
  // sends six numbers.
  spark.readbackDepth = function(args) {
    const { current, numSplats } = args;
    if (!numSplats) return;
    if (current.mapping.length !== 1 || current.mapping[0].node.paged !== paged ||
        numSplats !== paged.numSplats || this.sortRadial) return readback.call(this, args);
    const indices = mapping === current.mappingVersion ? undefined :
      paged.dynoIndices.value.image.data.slice(0, numSplats);
    mapping = current.mappingVersion;
    return new Promise((resolve) => {
      pending = { args, resolve };
      worker.postMessage({
        indices, origin: current.viewOrigin.toArray(), direction: current.viewDirection.toArray(),
      }, indices ? [indices.buffer] : []);
    });
  };
  worker.onmessage = ({ data }) => {
    const { args, resolve } = pending;
    pending = undefined;
    new Float32Array(args.readback.buffer, args.readback.byteOffset, args.numSplats).set(data);
    resolve();
  };
  function stop() {
    worker.terminate();
    texture.addLayerUpdate = addLayer;
    spark.readbackDepth = readback;
    spark.readPause = pause;
    if (pending) {
      pending.resolve(signal.aborted ? undefined : readback.call(spark, pending.args));
      pending = undefined;
    }
  }
  worker.onerror = worker.onmessageerror = stop;
  signal.addEventListener("abort", stop, { once: true });
}
