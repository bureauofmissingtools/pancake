"""Exercise Stackroom's bundled PlayCanvas worker without a server GPU or encoder."""

import asyncio
import json
from pathlib import Path
from struct import pack

import cv2
import numpy as np
from playwright.async_api import async_playwright
import pytest

from bokehforge.review import server


def test_motion_preserves_full_resolution_composite():
    # A grid of translucent green splats, small enough for the pixel filter
    # to materially change their coverage when the resolution doubles.
    fields = "x y z f_dc_0 f_dc_1 f_dc_2 opacity scale_0 scale_1 scale_2 rot_0 rot_1 rot_2 rot_3"
    points = [(x / 512, y / 512) for x in range(-100, 100, 2) for y in range(-40, 40, 2)]
    header = f"ply\nformat binary_little_endian 1.0\nelement vertex {len(points)}\n"
    header += "".join(f"property float {field}\n" for field in fields.split()) + "end_header\n"
    ply = header.encode() + b"".join(
        pack("<14f", x, y, 0, -1, 1, -1, -2, -7, -7, -7, 1, 0, 0, 0) for x, y in points
    )

    async def capture():
        async with async_playwright() as pw:
            if not Path(pw.chromium.executable_path).is_file():
                pytest.skip("Install Playwright Chromium to exercise the splat renderer")
            browser = await pw.chromium.launch(executable_path=pw.chromium.executable_path, args=[
                "--use-vulkan=swiftshader", "--enable-features=Vulkan", "--use-angle=vulkan", "--enable-unsafe-webgpu",
            ])
            page = await browser.new_page()
            # Permit the software adapter only on this isolated test page.
            await page.add_init_script("Object.defineProperty(GPUAdapterInfo.prototype, 'isFallbackAdapter', "
                                       "{get: () => false})")
            await page.route("http://localhost/", lambda route: route.fulfill(content_type="text/html", body="<html/>"))
            await page.route("**/api/splats/file?*", lambda route: route.fulfill(body=ply))
            messages = asyncio.Queue()

            def connected(socket):
                socket.on_message(messages.put_nowait)
                messages.put_nowait(socket)

            await page.route_web_socket("**/api/splats/worker?*", connected)
            await page.goto("http://localhost/")
            if not await page.evaluate("async () => !!(await navigator.gpu?.requestAdapter())"):
                pytest.skip("This Chromium build has no WebGPU adapter")
            script = Path(server.__file__).with_name("static") / "splat-render.js"
            await page.add_script_tag(path=script, type="module")
            socket = await messages.get()
            socket.send(json.dumps({"op": "open", "asset": {"id": "test", "gaussians": len(points)}}))
            while (message := json.loads(await messages.get()))["op"] == "progress":
                continue
            assert message["op"] == "ready", message

            async def draw(revision, size, width):
                frame = {"revision": revision, "size": [size, size // 2], "position": [0, 0, 2],
                         "quaternion": [0, 0, 0, 1], "fov": 40, "clip": [.001, 100], "mesh": False,
                         "width": width, "height": width // 2}
                socket.send(json.dumps({"op": "draw", "frame": frame}))
                data = await messages.get()
                assert isinstance(data, bytes), data
                return np.frombuffer(data, np.uint8).reshape(width // 2, width, 4)[:, :, :3].astype(float)

            motion = await draw(1, 1280, 640)
            reduced = await draw(1, 1280, 480)
            still = await draw(1, 1280, 1280)
            preview = await draw(2, 640, 640)
            await browser.close()
            return motion, reduced, still, preview

    motion, reduced, still, preview = asyncio.run(asyncio.wait_for(capture(), timeout=30))
    expected = still.reshape(320, 2, 640, 2, 3).mean(axis=(1, 3))
    np.testing.assert_allclose(motion, expected, atol=1)
    np.testing.assert_allclose(reduced, cv2.resize(still, (480, 240), interpolation=cv2.INTER_AREA), atol=1)
    # Preserve the original preview's total green coverage at high DPI
    # while allowing sharper highlights than an upscaled preview.
    background = preview[0, 0, 1]
    assert preview[:, :, 1].max() > background + 20
    assert motion[:, :, 1].mean() - background == pytest.approx(preview[:, :, 1].mean() - background, rel=.1)
    assert still[:, :, 1].max() > motion[:, :, 1].max()
