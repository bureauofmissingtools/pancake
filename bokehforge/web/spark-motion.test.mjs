import assert from "node:assert/strict";
import test from "node:test";
import { depthWorker, installDepthWorker } from "./spark-depth.js";
import { MotionQuality } from "./spark-motion.js";
import { SplatViewer } from "./splat-viewer.js";

test("project paged centers in LoD order and replace evicted slots", () => {
  let result;
  const scope = { postMessage: data => { result = [...data]; } };
  depthWorker(scope);
  const send = data => scope.onmessage({ data });
  const page = (page, x) => {
    const centers = new Float32Array([x, 2, 3, 0, 9, 2, 1, 0]);
    const words = new Uint32Array(centers.buffer);
    words[3] = 0x3c00;
    send({ page, words });
  };
  page(0, 1);
  page(2, 6);
  const camera = { origin: [3, 0, 0], direction: [1, 0, 0] };
  send({ ...camera, indices: new Uint32Array([2 << 16, 0, 1]) });
  assert.deepEqual(result, [103, 98, Infinity]);
  send({ ...camera, direction: [0, 0, -1] });
  assert.deepEqual(result, [97, 97, Infinity]);
  page(2, 8);
  send({ ...camera, indices: new Uint32Array([0, 2 << 16]) });
  assert.deepEqual(result, [98, 105]);
});

test("worker failure completes the pending sort through Spark and restores its hooks", async t => {
  let worker;
  const Worker = globalThis.Worker;
  globalThis.Worker = class {
    constructor() { worker = this; }
    postMessage(data) { this.last = data; }
    terminate() { this.stopped = true; }
  };
  t.after(() => { globalThis.Worker = Worker; });
  const controller = new AbortController();
  const texture = { image: { data: new Uint32Array(65536 * 4) }, addLayerUpdate() {} };
  const paged = {
    pager: { extSplats: true, pageSplats: 65536, packedTexture: { value: texture } },
    dynoIndices: { value: { image: { data: new Uint32Array([42]) } } }, numSplats: 1,
  };
  const current = {
    mapping: [{ node: { paged } }], mappingVersion: 1,
    viewOrigin: { toArray: () => [0, 0, 0] }, viewDirection: { toArray: () => [0, 0, -1] },
  };
  const fallback = ({ readback }) => readback.fill(123);
  const spark = { readPause: 1, readbackDepth: fallback };
  const addLayer = texture.addLayerUpdate;
  installDepthWorker(spark, paged, controller.signal);
  assert.equal(spark.readPause, 0);
  texture.addLayerUpdate(0);
  assert.equal(worker.last.page, 0);
  const readback = new Uint32Array(1);
  const pending = spark.readbackDepth({ current, numSplats: 1, readback });
  paged.dynoIndices.value.image.data[0] = 99;
  assert.equal(worker.last.indices[0], 42);
  worker.onerror();
  await pending;
  assert.equal(readback[0], 123);
  assert.equal(worker.stopped, true);
  assert.equal(spark.readbackDepth, fallback);
  assert.equal(spark.readPause, 1);
  assert.equal(texture.addLayerUpdate, addLayer);
});

const view = {
  size: [2400, 1600], position: [1, 2, 3], quaternion: [0, 0, 0, 1], fov: 50,
};

test("only camera motion defers the full resolution and default splat budget", t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let draws = 0;
  const quality = new MotionQuality(() => draws++);
  const full = { size: view.size, budget: undefined };
  assert.deepEqual(quality.update(view, 0), full);
  const next = { ...view, quaternion: [0, 1, 0, 0] };
  const moving = quality.update(next, 10);
  assert.ok(moving.size[0] < view.size[0] && moving.budget <= 300000);
  t.mock.timers.tick(100);
  const final = { ...next, position: [3, 2, 1] };
  quality.update(final, 110);
  t.mock.timers.tick(100);
  assert.equal(draws, 0);
  assert.deepEqual(quality.update(structuredClone(final), 210), moving);
  t.mock.timers.tick(60);
  assert.equal(draws, 1);
  assert.deepEqual(quality.update(final, 270), full);
  quality.update(view, 300);
  quality.reset();
  t.mock.timers.tick(200);
  assert.equal(draws, 1);
});

test("sustained slow motion reduces both budgets without upscaling small views", t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const quality = new MotionQuality(assert.fail);
  quality.update(view, 0);
  const start = quality.update({ ...view, fov: 51 }, 30);
  let slow;
  for (let i = 2; i < 20; ++i) slow = quality.update({ ...view, fov: 50 + i }, i * 30);
  assert.ok(slow.size[0] < start.size[0] && slow.budget < start.budget);
  assert.deepEqual(quality.update({ ...view, size: [320, 240] }, 600).size, [320, 240]);
  quality.reset();
});

test("keyboard travel is independent of refresh rate and never runs backwards", () => {
  for (const rate of [60, 120, 144]) {
    let travel = 0;
    const viewer = Object.assign(Object.create(SplatViewer.prototype), {
      asset: {}, keys: new Set(["KeyW"]), lastTime: 20, navigate: dt => { travel += dt; },
    });
    viewer.advanceKeys(15);
    for (let i = 1; i <= rate; i++) viewer.advanceKeys(20 + i * 1000 / rate);
    assert.ok(Math.abs(travel - 1) < 1e-6);
    viewer.advanceKeys(5000);
    assert.ok(Math.abs(travel - 1.065) < 1e-6);
  }
});
