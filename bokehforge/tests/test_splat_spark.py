"""Spark's on-demand cache, request boundaries and browser integration."""

from http.client import HTTPConnection
import json
import os
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace

import numpy as np
from playwright.sync_api import expect, sync_playwright
import pytest

from bokehforge.review.events import Events
from bokehforge.review.server import ReviewServer
from bokehforge.review.splat_library import file_revision
from bokehforge.review.splat_spark import SparkCache
from bokehforge.review.splats import Splats


def sample(path):
    fields = "x y z f_dc_0 f_dc_1 f_dc_2 opacity scale_0 scale_1 scale_2 rot_0 rot_1 rot_2 rot_3"
    header = "ply\nformat ascii 1.0\ncomment SplatRenderMode: Mip\nelement vertex 1\n"
    header += "".join(f"property float {field}\n" for field in fields.split())
    path.write_text(header + "end_header\n0 0 0 -1 1 -1 5 -1 -2 -3 1 0 0 0\n")
    return file_revision(path.stat())


def result(events):
    with events.subscribe() as (reader, writer):
        reader.settimeout(5)
        while True:
            for name, data in events.take(reader, writer):
                if name != "progress":
                    return name, json.loads(data)


def fake_rad():
    # Only the index and content length are needed for the cache and HTTP tests.
    index = json.dumps({"count": 1, "lodTree": True, "allChunkBytes": 8,
                        "chunks": [{"offset": 0, "bytes": 8}]}).encode()
    return b"RAD0" + len(index).to_bytes(4, "little") + index + bytes(-len(index) % 8) + b"RADCtest"


def test_spark_first_open_shares_work_and_replays_progress(tmp_path, monkeypatch):
    source = tmp_path / "a.ply"
    version = sample(source)
    started, finish = Event(), Event()
    builds = []

    def convert(self, command, cwd, status):
        builds.append(command)
        assert (cwd / "scene.ply").read_bytes().startswith(b"ply\nformat binary_little_endian")
        status("Level: -1, step: 0.5, frontier: 1 / 2")
        started.set()
        assert finish.wait(5)
        (cwd / "scene-lod.rad").write_bytes(fake_rad())

    monkeypatch.setenv("STACKROOM_SPARK_BUILD_LOD", "mock-build-lod")
    monkeypatch.setattr(SparkCache, "_run", convert)
    cache = SparkCache(tmp_path)
    try:
        first = cache.prepare(source, version)
        assert started.wait(5)
        second = cache.prepare(source, version)
        assert second is first
        with second.subscribe() as pair:
            [(name, data)] = second.take(*pair)
            assert name == "progress" and 22 < json.loads(data)["percent"] < 57
        assert not (cache.root / version).exists()
        finish.set()
        event, ready = result(first)
        assert event == "ready"
        assert ready["antialias"] and ready["count"] == 1
        np.testing.assert_allclose(ready["bounds"], np.array([[-1] * 3, [1] * 3]) * 2 / np.e)
    finally:
        finish.set()
        cache.close()
    other = SparkCache(tmp_path)
    try:
        assert result(other.prepare(source, version)) == ("ready", ready)
        assert len(builds) == 1
        assert source.read_text().startswith("ply\nformat ascii")
        source.write_text(source.read_text() + "\n")
        with pytest.raises(KeyError):
            other.prepare(source, version)
        assert result(other.prepare(source, file_revision(source.stat())))[0] == "ready"
        assert len(builds) == 2
    finally:
        other.close()


@pytest.mark.parametrize("problem", ["truncated", "changed", "missing"])
def test_spark_does_not_publish_failed_conversion(tmp_path, monkeypatch, problem):
    source = tmp_path / "a.ply"
    version = sample(source)
    cache = SparkCache(tmp_path)

    def convert(command, cwd, status):
        if problem == "changed":
            source.write_text(source.read_text() + "\n")
            (cwd / "scene-lod.rad").write_bytes(fake_rad())
        elif problem == "truncated":
            (cwd / "scene-lod.rad").write_bytes(fake_rad()[:-1])

    monkeypatch.setenv("STACKROOM_SPARK_BUILD_LOD", "mock-build-lod")
    monkeypatch.setattr(cache, "_run", convert)
    try:
        assert result(cache.prepare(source, version))[0] == "error"
        assert not (cache.root / version).exists()
    finally:
        cache.close()


def review_server(tmp_path, *, multipage=False):
    source = tmp_path / "green.ply"
    sample(source)
    if multipage:
        # Force a second page. Keep the center green at both detail levels.
        grid = np.arange(257 ** 2)
        vertices = np.zeros((len(grid), 14), dtype="<f4")
        vertices[:, 0] = grid % 257 - 128
        vertices[:, 1] = grid // 257 - 128
        vertices[:, 3:] = [-1, 1, -1, 5, -.5, -.5, -.5, 1, 0, 0, 0]
        header = source.read_text().split("end_header")[0].replace("ascii", "binary_little_endian")
        header = header.replace("vertex 1", f"vertex {len(grid)}")
        source.write_bytes((header + "end_header\n").encode() + vertices.tobytes())
    events = Events()
    app = Splats(SimpleNamespace(root=tmp_path, splat_root=[source]), events)
    server = ReviewServer(("127.0.0.1", 0))
    server.app = SimpleNamespace(splats=app, events=events, socket_rate=None, scores=SimpleNamespace(close=lambda: None))
    return server, next(iter(app.library.assets.values()))


def test_spark_ranges_require_current_asset_and_cache_revisions(tmp_path):
    server, asset = review_server(tmp_path)
    with server:
        version = asset.data["ply_version"]
        folder = server.app.splats.spark.root / version
        assert not folder.exists()
        folder.mkdir(parents=True)
        rad = folder / "scene-lod.rad"
        rad.write_bytes(fake_rad())
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .02})
        worker.start()

        def get(url):
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            try:
                connection.request("GET", url, headers={"Range": "bytes=0-3"})
                response = connection.getresponse()
                return response.status, response.read()
            finally:
                connection.close()

        try:
            assert get(f"/api/splats/spark?id={asset.id}&v={version}")[0] == 403
            path = f"/api/splats/file?id={asset.id}&part=spark&source={version}&v="
            assert get(path + "old")[0] == 404
            url = path + file_revision(rad.stat())
            assert get(url) == (206, b"RAD0")
            asset.path.write_text("replaced")
            assert get(url)[0] == 404
        finally:
            server.shutdown()
            worker.join()


def test_spark_client_draws_from_ranges_and_switches_without_losing_fov(tmp_path):
    if not os.environ.get("STACKROOM_SPARK_BUILD_LOD"):
        pytest.skip("Set STACKROOM_SPARK_BUILD_LOD to run the real Spark conversion and browser test")
    server, asset = review_server(tmp_path, multipage=True)
    with server, sync_playwright() as pw:
        if not Path(pw.chromium.executable_path).is_file():
            pytest.skip("Install Playwright Chromium to exercise the Spark viewport")
        browser = pw.chromium.launch(executable_path=pw.chromium.executable_path, args=["--enable-unsafe-swiftshader"])
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .02})
        worker.start()
        try:
            page = browser.new_page(viewport={"width": 1450, "height": 860}, device_scale_factor=2)
            # Read the first draw directly, independently of headless Chromium's compositor.
            page.add_init_script("""
                window.draws = [];
                const gl = WebGL2RenderingContext.prototype;
                window.depthReads = 0;
                const read = gl.getBufferSubData;
                gl.getBufferSubData = function(...args) {
                    if (args[0] === this.PIXEL_PACK_BUFFER) depthReads++;
                    return read.apply(this, args);
                };
                const draw = gl.drawElementsInstanced;
                gl.drawElementsInstanced = function(...args) {
                    if (this.canvas.parentElement?.id === "splat-viewport" &&
                        !this.getParameter(this.FRAMEBUFFER_BINDING)) draws.push(args.at(-1));
                    return draw.apply(this, args);
                };
                const context = HTMLCanvasElement.prototype.getContext;
                HTMLCanvasElement.prototype.getContext = function(type, options) {
                    if (type === "webgl2") options = { ...options, preserveDrawingBuffer: true };
                    return context.call(this, type, options);
                };
            """)
            # Observe the transaction rather than racing asynchronous canvas encoding.
            page.add_init_script("""
                const put = IDBObjectStore.prototype.put;
                IDBObjectStore.prototype.put = function(value, key) {
                    if (value?.image && JSON.parse(value.view).fov === 51) {
                        this.transaction.addEventListener("complete", () => console.log("camera saved"));
                    }
                    return put.call(this, value, key);
                };
            """)
            responses, sockets, errors = [], [], []
            page.on("response", lambda r: responses.append((r.url, r.status)))
            page.on("websocket", lambda s: sockets.append(s.url))
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.goto(f"http://127.0.0.1:{server.server_port}/splats?asset={asset.id}")
            selector = page.get_by_role("combobox", name="Renderer")
            expect(selector).to_have_value("spark")
            expect(page.locator("#camera-fov")).to_be_enabled(timeout=20000)
            canvas = page.locator("#splat-viewport canvas")
            r, g, b, _ = canvas.evaluate("""canvas => {
                const gl = canvas.getContext("webgl2");
                const pixel = new Uint8Array(4);
                gl.bindFramebuffer(gl.READ_FRAMEBUFFER, null);
                gl.readPixels(canvas.width / 2, canvas.height / 2, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
                return [...pixel];
            }""")
            assert g > 150 and b < 110 and r < 110, (r, g, b)
            assert not errors
            settled = page.locator('[data-mode="spark"][aria-hidden="false"]')
            expect(settled).to_be_visible(timeout=15000)
            first, *_, final = page.evaluate("draws.filter(Boolean)")
            assert first < final
            files = [(url, status) for url, status in responses if "/api/splats/file" in url]
            assert files and all("part=spark" in url and status == 206 for url, status in files)
            assert not any("/api/splats/render" in url for url in sockets)
            # Detect reduced resolution at the actual draw, independent of
            # how quickly a high refresh display returns to the still image.
            canvas.evaluate("""canvas => {
                window.fullWidth = canvas.width;
                window.smallestWidth = fullWidth;
                new MutationObserver(() => {
                    smallestWidth = Math.min(smallestWidth, canvas.width);
                }).observe(canvas, {attributes: true, attributeFilter: ["width"]});
            }""")
            fov = page.locator("#camera-fov")
            with page.expect_console_message(lambda msg: msg.text == "camera saved", timeout=15000):
                fov.press("ArrowRight")
            assert canvas.evaluate("canvas => smallestWidth < fullWidth && canvas.width === fullWidth")
            assert page.evaluate("depthReads") == 0
            expect(fov).to_have_value("51")
            saved = fov.input_value()
            count = page.evaluate("draws.at(-1)")
            responses.clear()
            page.reload()
            expect(settled).to_be_visible(timeout=15000)
            expect(fov).to_have_value(saved)
            assert page.evaluate("draws.find(Boolean)") == count
            assert page.evaluate("depthReads") == 0
            expect(page.locator(".splat-snapshot")).to_have_count(0)
            assert not any("part=spark" in url for url, _ in responses)
            canvas.evaluate("canvas => { window.originalCanvas = canvas; }")
            page.route_web_socket("**/api/splats/render?*", lambda socket: socket.send(json.dumps({
                "op": "error", "message": "No server GPU"
            })))
            selector.select_option("server")
            expect(page.get_by_text("No server GPU")).to_be_visible()
            expect(canvas).to_have_count(0)
            selector.select_option("spark")
            expect(page.locator("#camera-fov")).to_be_enabled(timeout=15000)
            expect(fov).to_have_value(saved)
            expect(canvas).to_have_count(1)
            assert canvas.evaluate("canvas => canvas === window.originalCanvas")

            # With denied storage the regular paged path must still work.
            page.add_init_script("Object.defineProperty(window, 'indexedDB', {get() {throw Error('denied')}})")
            responses.clear()
            page.reload()
            expect(settled).to_be_visible(timeout=15000)
            assert any("part=spark" in url and status == 206 for url, status in responses)
            assert not errors
        finally:
            browser.close()
            server.shutdown()
            worker.join()
