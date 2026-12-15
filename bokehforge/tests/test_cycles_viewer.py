"""Stackroom's Blender library, worker and browser path."""

import json
import os
from pathlib import Path
import subprocess
from threading import Thread
from types import SimpleNamespace
from unittest.mock import Mock

from playwright.sync_api import expect, sync_playwright
import pytest

from bokehforge.review.events import Events
from bokehforge.review.server import ReviewServer
from bokehforge.review.splat_library import SplatLibrary
from bokehforge.review.splats import Splats


def test_blend_library_and_revisions(tmp_path, monkeypatch):
    source = tmp_path / "example.BLEND"
    source.write_bytes(b"example")
    source.with_suffix(".blend1").touch()
    (tmp_path / "backing.glb").touch()
    (tmp_path / "library.json").write_text(json.dumps({
        "assets": [{"blend": source.name, "label": "Test subject", "id": "stable"}]
    }))
    app = Splats(SimpleNamespace(root=tmp_path, splat_store=tmp_path, splat_root=[tmp_path, source]), Events())
    try:
        item, = app.assets()["assets"]
        assert item["format"] == "blend" and item["label"] == "Test subject"
        assert not item["mesh"] and "gaussians" not in item
        assert app.file(item["id"], "blend") == source
        for part in ("ply", "mesh", "spark"):
            with pytest.raises(KeyError):
                app.file(item["id"], part)
        serve = Mock()
        monkeypatch.setattr(app.views, "serve", serve)
        app.render(None, item["id"], item["blend_version"], None)
        serve.assert_called_once_with(None, app.detail(item["id"]), blend_path=source)
        source.write_bytes(b"changed asset")
        with pytest.raises(KeyError, match="changed"):
            app.render(None, item["id"], item["blend_version"], None)
        assert app.refresh()["assets"][0]["blend_version"] != item["blend_version"]
    finally:
        app.close()


def test_generated_blend_index_skips_staging(tmp_path):
    for name in ("001", ".staging"):
        folder = tmp_path / "generated/batch" / name
        folder.mkdir(parents=True)
        (folder / "source.blend").touch()
    library = SplatLibrary(tmp_path, [])
    library.scan()
    item, = library.list()
    assert library.get(item["id"]).path.parent.name == "001"


@pytest.mark.skipif(not os.environ.get("STACKROOM_TEST_BLENDER"), reason="Set STACKROOM_TEST_BLENDER to run Cycles")
def test_live_cycles_viewer(tmp_path, monkeypatch):
    executable = os.environ["STACKROOM_TEST_BLENDER"]
    monkeypatch.setenv("BLENDER", executable)
    source = tmp_path / "cube.blend"
    subprocess.run([executable, "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
                    "--python-expr", f"import bpy; bpy.ops.wm.save_as_mainfile(filepath={str(source)!r})"],
                   check=True, timeout=60)
    events = Events()
    app = Splats(SimpleNamespace(root=tmp_path, splat_root=[source]), events)
    item, = app.assets()["assets"]
    with sync_playwright() as playwright, ReviewServer(("127.0.0.1", 0)) as server:
        server.app = SimpleNamespace(splats=app, events=events, socket_rate=None, scores=SimpleNamespace(close=lambda: None))
        browser = playwright.chromium.launch(executable_path=playwright.chromium.executable_path)
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{server.server_port}/splats?asset={item['id']}")
            expect(page.locator("#splat-renderer")).to_have_value("cycles")
            expect(page.locator("#camera-mesh-control")).to_be_hidden()
            save = page.get_by_role("link", name="Save .blend")
            assert page.request.get(save.evaluate("a => a.href")).body() == source.read_bytes()
            full = page.locator('#splat-still[data-quality="full"] img')
            expect(full).to_be_visible(timeout=60000)
            first = full.get_attribute("src")
            assert full.evaluate("image => image.naturalWidth") == page.locator("#splat-viewport").evaluate(
                "view => view.clientWidth")
            original = full.screenshot()
            session, = app.views.sessions.values()
            process = session.renderer_process
            page.locator("#camera-views").select_option("overhead")
            expect(full).not_to_have_attribute("src", first, timeout=30000)
            expect(full).to_be_visible(timeout=30000)
            assert full.screenshot() != original
            assert session.renderer_process is process
            page.close()
            process.wait(timeout=10)
        finally:
            browser.close()
            server.shutdown()
            thread.join()


def test_renderer_choice_tracks_format_and_preserves_ply_preference(tmp_path):
    from bokehforge.review.splat_library import GAUSSIAN_PROPERTIES

    (tmp_path / "glass.blend").touch()
    header = "ply\nformat binary_little_endian 1.0\nelement vertex 1\n"
    fields = "".join(f"property float {name}\n" for name in sorted(GAUSSIAN_PROPERTIES))
    (tmp_path / "leaf.ply").write_bytes((header + fields + "end_header\n").encode() + bytes(4 * len(GAUSSIAN_PROPERTIES)))
    events = Events()
    app = Splats(SimpleNamespace(root=tmp_path, splat_root=[tmp_path]), events)
    with sync_playwright() as playwright, ReviewServer(("127.0.0.1", 0)) as server:
        server.app = SimpleNamespace(splats=app, events=events, socket_rate=None, scores=SimpleNamespace(close=lambda: None))
        if not Path(playwright.chromium.executable_path).is_file():
            pytest.skip("Install Playwright Chromium to check switching renderers")
        browser = playwright.chromium.launch(executable_path=playwright.chromium.executable_path)
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            page = browser.new_page()
            page.route("**/splat-viewer.js", lambda route: route.fulfill(content_type="text/javascript", body="""
                export class SplatViewer {
                  clear() {}
                  load(asset, progress, mode, backend) {
                    document.body.dataset.backend = backend;
                    return true;
                  }
                }
            """))
            page.goto(f"http://127.0.0.1:{server.server_port}/splats")
            # The output choice is independent of the current viewing format.
            page.route("**/api/splats/batches", lambda route: route.fulfill(json={}, status=202))
            choice = page.get_by_label("Asset type")
            expect(choice).to_have_value("splat")
            choice.select_option("blender")
            page.locator("#splat-prompt").fill("A glass sphere")
            with page.expect_request("**/api/splats/batches") as generation:
                page.locator("#splat-start").click()
            assert generation.value.post_data_json == {
                "asset_type": "blender", "prompt": "A glass sphere", "openai_base_url": "http://localhost:8317",
            }
            renderer = page.locator("#splat-renderer")
            leaf = page.get_by_role("button", name="leaf", exact=False)
            leaf.click()
            expect(page.locator("body")).to_have_attribute("data-backend", "spark")
            renderer.select_option("server")
            expect(page.locator("body")).to_have_attribute("data-backend", "server")
            page.get_by_role("button", name="glass", exact=False).click()
            expect(page.locator("body")).to_have_attribute("data-backend", "cycles")
            expect(renderer).to_be_disabled()
            expect(page.locator("#splat-active-meta")).not_to_contain_text("Gaussians")
            expect(page.locator("#download-splat")).to_have_text("Save .blend")
            leaf.click()
            expect(page.locator("body")).to_have_attribute("data-backend", "server")
            expect(renderer).to_be_enabled()
            expect(page.locator("#download-splat")).to_have_text("Save PLY")
        finally:
            browser.close()
            server.shutdown()
            thread.join()
