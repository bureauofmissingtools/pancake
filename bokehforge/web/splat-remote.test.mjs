import assert from "node:assert/strict";
import test from "node:test";
import { RemoteSplat } from "./splat-remote.js";

test("a failed video session keeps the viewer open and sends moves over the socket", async () => {
  const sent = [];
  const still = { hidden: false, dataset: { quality: "full" }, replaceChildren() {} };
  const remote = new RemoteSplat({}, still, assert.fail, assert.fail, assert.fail);
  remote.send = (message) => sent.push(message);
  try {
    await remote.receive({ op: "video-disabled" });
    assert.equal(remote.closed, false);
    assert.equal(still.hidden, false);
    remote.move({ size: [800, 400] });
    assert.deepEqual(sent.at(-1), { op: "move", revision: 1, size: [800, 400] });
  } finally {
    remote.close();
  }
});

test("motion previews start the viewport and acknowledge even a superseded frame", async (t) => {
  globalThis.Image = class { async decode() {} };
  t.after(() => { delete globalThis.Image; });
  const still = { hidden: true, dataset: {}, replaceChildren(image) { this.image = image; } };
  const remote = new RemoteSplat({}, still, assert.fail, () => {}, assert.fail);
  const sent = [];
  remote.send = (message) => sent.push(message);
  const first = remote.firstPicture();
  await remote.receive({ op: "preview", revision: 1, url: "first" });
  assert.equal(await first, true);
  assert.equal(still.hidden, false);
  assert.equal(still.image.src, "first");

  const decoding = remote.receive({ op: "preview", revision: 2, url: "late" });
  remote.stillRevision = 2;
  still.dataset.quality = "full";
  still.image = { src: "full" };
  await decoding;
  assert.equal(still.image.src, "full");
  assert.deepEqual(sent, [{ op: "preview-ack", revision: 1 }, { op: "preview-ack", revision: 2 }]);
});
