import json
import sys
from http.client import HTTPConnection
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace

import numpy as np
import pytest
from bokehforge.review.events import Events
from bokehforge.review.server import ReviewServer
from bokehforge.review.splat_library import GAUSSIAN_PROPERTIES, load_asset, ply_count
from bokehforge.review.splat_models.calibration import fields, raw_rows
from bokehforge.review.splat_models.harmonics import (
    DC,
    basis,
    directional_rotation,
    estimate_radiance,
    fourth_order_basis,
    sampling_directions,
)
from bokehforge.review.splat_models.prompt import prompt_request
from bokehforge.review.splats import GENERATOR, Splats


@pytest.mark.parametrize("form", [
    {}, {"prompt": ""}, {"prompt": 1}, {"prompt": "leaf", "method": "flashworld"},
    {"prompt": "leaf", "count": 2},
])
def test_splat_requests_accept_only_a_nonempty_prompt(form):
    with pytest.raises(ValueError, match="prompt"):
        prompt_request(form)


@pytest.mark.parametrize("seed", [-1, 2**32, True, 0.5, "42", None])
def test_splat_seed_must_be_an_unsigned_32_bit_integer(seed):
    with pytest.raises(ValueError, match="seed"):
        prompt_request({"prompt": "leaf", "seed": seed})


def test_splat_prompt_declares_extent_or_uses_macro_default():
    assert prompt_request({"prompt": "A leaf"})["extent_m"] == .025
    subject = prompt_request({"prompt": "  A 3.2 cm    jewel beetle  "})
    assert subject == {"prompt": "A 3.2 cm    jewel beetle", "label": "A 3.2 cm jewel beetle", "extent_m": .032}


@pytest.mark.parametrize(("rest", "degree"), [(0, 0), (9, 1), (24, 2), (45, 3), (72, 4)])
def test_library_preserves_directional_color_degree(tmp_path, rest, degree):
    fields = sorted(GAUSSIAN_PROPERTIES) + [f"f_rest_{i}" for i in range(rest)]
    header = "ply\nformat binary_little_endian 1.0\nelement vertex 1\n"
    properties = "".join(f"property float {field}\n" for field in fields)
    path = tmp_path / "source.ply"
    path.write_bytes((header + properties + "end_header\n").encode() + bytes(4 * len(fields)))
    assert load_asset(path, {}).data["sh_degree"] == degree


@pytest.mark.parametrize(("degree", "evaluate"), [(2, basis), (4, fourth_order_basis)])
def test_radiance_rotates_with_the_object(degree, evaluate):
    from scipy.spatial.transform import Rotation

    rotation = Rotation.from_euler("xyz", [22, 73, -41], degrees=True).as_matrix()
    count = (degree + 1)**2
    coefficients = np.random.default_rng(91).normal(size=(count - 1, 3))
    directions = sampling_directions(37)
    transformed = directional_rotation(rotation, degree) @ coefficients
    np.testing.assert_allclose(evaluate(directions)[:, 1:count] @ transformed,
                               evaluate(directions @ rotation)[:, 1:count] @ coefficients, atol=1e-12)


def test_surface_lobe_preserves_source_view_with_uniform_opacity():
    points = np.random.default_rng(82).uniform(-.25, .25, (80, 3))
    points[:, 2] *= .02
    dc = np.full_like(points, .3)
    camera = np.array([.1, -.2, 2.])
    coefficients = estimate_radiance(points, dc, np.ones(len(points)), camera)
    directions = points - camera
    directions /= np.linalg.norm(directions, axis=1, keepdims=True)
    reconstructed = (basis(directions)[:, :9, None] * coefficients).sum(axis=1)
    np.testing.assert_allclose(reconstructed, DC * dc, atol=1e-7)
    assert np.all(np.linalg.norm(coefficients[:, 4:], axis=(1, 2)) > 0)


def test_library_excludes_mesh_plys(tmp_path):
    file = tmp_path / "mesh.ply"
    file.write_text("ply\nformat ascii 1.0\nelement vertex 1\nproperty float x\nend_header\n0\n")
    with pytest.raises(ValueError, match="3D Gaussian PLY"):
        ply_count(file)


def test_splat_source_download_and_renderer_bind_to_asset_revision(tmp_path, monkeypatch):
    source = tmp_path / "sample.ply"
    fields = sorted(GAUSSIAN_PROPERTIES)
    properties = "".join(f"property float {field}\n" for field in fields)
    original = f"ply\nformat binary_little_endian 1.0\nelement vertex 1\n{properties}end_header\n".encode()
    original += bytes(len(fields) * 4)
    source.write_bytes(original)
    asset = load_asset(source, {})
    events = Events()
    app = Splats(SimpleNamespace(root=tmp_path, splat_root=[source]), events)
    monkeypatch.setattr(app.views, "serve", lambda handler, _asset: handler.json(200, {"ok": True}))
    with ReviewServer(("127.0.0.1", 0)) as server:
        server.app = SimpleNamespace(splats=app, events=events, scores=SimpleNamespace(close=lambda: None))
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .02})
        worker.start()

        def request(path, **headers):
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            try:
                connection.request("GET", path, headers=headers)
                response = connection.getresponse()
                return response.status, response.read()
            finally:
                connection.close()

        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            view = f"/api/splats/render?id={asset.id}&v={asset.data['ply_version']}"
            assert request(view)[0] == 403
            assert request(view, Origin="http://elsewhere.test")[0] == 403
            assert request(view, Origin=origin)[0] == 200
            assert request(f"/api/splats/file?id={asset.id}&download=1") == (200, original)
            assert request(f"/api/splats/file?id={asset.id}&part=stream")[0] == 404
            source.write_bytes(original + b"updated")
            assert request(view, Origin=origin)[0] == 404
        finally:
            server.shutdown()
            worker.join()


def test_splat_status_does_not_resize_the_camera():
    from playwright.sync_api import sync_playwright

    # Exercise the real heading and mode callback without a GPU or media server.
    asset = {"id": "sample", "label": "A little garden gnome with a green hat and purple shirt",
             "method": "Text-to-splat", "seed": 2972522427, "gaussians": 1029999, "views": []}
    modes = {"video": "Live video", "motion": "Camera preview", "preview": "Settling to full resolution",
             "full": "Full-resolution still", "restore": "Restoring", "refine": "Refining", "spark": "Local rendering"}
    with sync_playwright() as playwright, ReviewServer(("127.0.0.1", 0)) as server:
        if not Path(playwright.chromium.executable_path).is_file():
            pytest.skip("Install Playwright Chromium to exercise the splat viewport layout")
        browser = playwright.chromium.launch(executable_path=playwright.chromium.executable_path)
        page = browser.new_page()
        page.route("**/splat-viewer.js", lambda route: route.fulfill(content_type="text/javascript", body="""
            export class SplatViewer {
              load(asset, progress, mode) { window.setMode = mode; return true; }
            }
        """))
        page.route_web_socket("**/api/events", lambda socket: socket.send(json.dumps({
            "event": "splats", "data": {"revision": "test", "serial": 0, "jobs": []}
        })))
        page.route("**/api/splats", lambda route: route.fulfill(json={
            "revision": "test", "serial": 0, "assets": [asset], "unavailable": []
        }))
        page.route("**/api/splats/asset?*", lambda route: route.fulfill(json=asset))
        page.route("**/api/splats/generation", lambda route: route.fulfill(json={"examples": {}}))
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            page.goto(f"http://127.0.0.1:{server.server_port}/splats?asset=sample")
            page.locator("#splat-camera:enabled").wait_for(timeout=5000)
            page.evaluate("document.fonts.ready")
            for width in (375, 1024, 1120, 1280, 1520):
                page.set_viewport_size({"width": width, "height": 900})
                viewport = page.locator("#splat-viewport")
                initial = viewport.bounding_box()
                for mode, label in modes.items():
                    page.evaluate("mode => window.setMode(mode, .5)", mode)
                    assert label in page.locator(".splat-title").inner_text()
                    assert viewport.bounding_box() == initial
        finally:
            browser.close()
            server.shutdown()
            worker.join()


def test_prompt_job_provisions_once_then_publishes_calibrated_directional_assets(tmp_path, monkeypatch):
    store = tmp_path / "splats"
    store.mkdir()
    archive = tmp_path / "configured archive"
    (store / "runtime.json").write_text(json.dumps({"archive": str(archive), "python": sys.executable}))
    jobs = store / "jobs"
    jobs.mkdir()
    (jobs / "historical.json").write_text(json.dumps({
        "id": "historical", "method": "flashworld", "status": "completed", "count": 2, "completed": 2,
        "created": "2020-01-01T00:00:00+00:00", "label": "Past batch",
    }))

    names = sorted(GAUSSIAN_PROPERTIES) + [f"f_rest_{i}" for i in range(72)]
    points = np.stack(np.meshgrid(*[np.linspace(-.5, .5, 10)] * 3), axis=-1).reshape(-1, 3)
    indices = {name: i for i, name in enumerate(names)}
    data = np.zeros((len(points), len(names)), dtype="<f4")
    data[:, [indices[axis] for axis in "xyz"]] = points
    data[:, indices["rot_0"]] = 1
    data[:, [indices[f"scale_{i}"] for i in range(3)]] = -4
    data[:, indices["f_rest_3"]] = .1
    data[:, indices["f_rest_71"]] = .23
    properties = "".join(f"property float {key}\n" for key in names)
    raw = tmp_path / "input.ply"
    raw.write_bytes(
        f"ply\nformat binary_little_endian 1.0\nelement vertex {len(points)}\n{properties}end_header\n".encode()
        + data.tobytes(),
    )

    monkeypatch.setenv("OPENAI_API_KEY", "test-only-secret")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://trusted.example/v1")
    (tmp_path / "photography.py").write_text("""import os, sys
from pathlib import Path

request = Path(sys.argv[1])
expected = "https://custom.example/api" if Path(__file__).with_name("second").exists() else "http://localhost:8317/v1"
assert os.environ["OPENAI_BASE_URL"] == expected
assert os.environ["OPENAI_API_KEY"] == "local"
if sys.argv[2] == "views":
    assert request.with_name("shape").exists()
    Path(__file__).with_name("second").touch()
request.with_name(sys.argv[2]).touch()
""")
    worker = tmp_path / "worker.py"
    worker.write_text(f"""import hashlib
import json
from pathlib import Path
from shutil import copyfile
import sys

request = Path(sys.argv[1])
job = json.loads(request.read_text())["job"]
import os
assert "OPENAI_API_KEY" not in os.environ and "OPENAI_BASE_URL" not in os.environ
assert set(job) == {{"model_paths", "prompt", "seed", "extent_m"}}
assert job["extent_m"] == .032
assert job["model_paths"] == {{
    "normals": {str(tmp_path / "hub/normals")!r},
    "weights": {str(tmp_path / "hub/weights")!r},
    "code": {str(archive / "macro-splat-followup/dependencies/TripoSplat/code")!r},
}}
assert job["prompt"] == "A 32 mm jewel beetle" and 0 <= job["seed"] < 2**32
print("STACKROOM_STAGE Inferring octree geometry and Gaussian appearance", flush=True)
assert request.with_name("studio").exists()
if sys.argv[2] == "shape":
    request.with_name("shape").touch()
    sys.exit(0)
assert sys.argv[2] == "fit" and request.with_name("views").exists()
output = request.parent / "native.ply"
copyfile({str(raw)!r}, output)
request.with_name("generation.json").write_text(json.dumps({{
    "up": "z", "source_ply_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
    "prompt": job["prompt"], "seed": job["seed"],
}}))
""")

    installed = tmp_path / "installed"
    generator = tmp_path / "generate.py"
    generator.write_text(f"""from pathlib import Path
import sys

sys.path.insert(0, {str(GENERATOR.parent)!r})
import setup

path = Path({str(installed)!r})
def install(runtime):
    assert not path.exists()
    assert runtime.archive == Path({str(archive)!r})
    assert runtime.python == Path(sys.executable)
    setup.stage("Downloading the pinned models")
    path.touch()

setup.__file__ = __file__
class TestRuntime(setup.ModelRuntime):
    def snapshots(self):
        return {{"normals": path.parent / "hub/normals", "weights": path.parent / "hub/weights"}}

    def needs_setup(self):
        self.client_python = Path(sys.executable)
        return not path.exists()
setup.ModelRuntime = TestRuntime
setup.bootstrap = install
raise SystemExit(setup.main())
""")
    monkeypatch.setattr("bokehforge.review.splats.GENERATOR", generator)
    complete = Event()
    snapshots = []

    class Subscriber:
        def publish(self, name, snapshot):
            assert name == "splats"
            value = snapshot()
            snapshots.append(value)
            if value["jobs"][0]["status"] in {"failed", "completed"} and value["jobs"][0]["id"] != "historical":
                complete.set()

    app = Splats(SimpleNamespace(root=tmp_path, splat_store=store), Subscriber())
    try:
        assert app.jobs["historical"]["status"] == "completed"
        assert set(app.generation()) == {"examples"}
        assert len(app.generation()["examples"]) > 1
        assert not installed.exists()
        job = app.start({"prompt": "A 32 mm jewel beetle"})
        assert complete.wait(timeout=20)
        final = next(item for item in snapshots[-1]["jobs"] if item["id"] == job["id"])
        assert (final["status"], final["completed"], final["error"]) == ("completed", 1, None)
        assert {snapshot["serial"] for snapshot in snapshots} == {0, 1}
        assert not list((store / "generated" / job["id"]).glob(".building-*"))
        asset, = app.assets()["assets"]
        assert asset["method"] == "Text-to-splat"
        assert asset["sh_degree"] == 4
        cloud = app.file(asset["id"], "ply")
        assert cloud.name == "source.ply"
        np.testing.assert_allclose(raw_rows(cloud)[0]["f_rest_71"], .23)
        assert ply_count(cloud) == asset["gaussians"]
        assert np.ptp(fields(raw_rows(cloud)[0], "xyz"), axis=0).max() == pytest.approx(.032)
        with pytest.raises(KeyError):
            app.file(asset["id"], "mesh")
        assert len(app.detail(asset["id"])["views"]) == 8
        receipt = json.loads(cloud.with_name("generation.json").read_text())
        assert receipt["seed"] == asset["seed"]
        assert receipt["gaussians"] == asset["gaussians"]
        assert receipt["extent_m"] == .032 and receipt["ply_sha256"]
        assert not cloud.with_name("native.ply").exists()
        app.refresh()
        assert app.assets()["assets"] == [asset]
        stages = [item["stage"] for snapshot in snapshots for item in snapshot["jobs"] if item["id"] == job["id"]]
        assert stages.index("Downloading the pinned models") < stages.index("Inferring octree geometry and Gaussian appearance")
        complete.clear()
        again = app.start({"prompt": "A 32 mm jewel beetle", "seed": 0,
                           "openai_base_url": "https://custom.example/api/"})
        assert complete.wait(timeout=20)
        assert app.jobs[again["id"]]["status"] == "completed"
        assert app.jobs[again["id"]]["seed"] == 0
        assert any(item["seed"] == 0 for item in app.assets()["assets"])
        assert len(app.assets()["assets"]) == 2
        assert all(item["stage"] != "Downloading the pinned models"
                   for snapshot in snapshots for item in snapshot["jobs"] if item["id"] == again["id"])
    finally:
        app.close()


@pytest.fixture
def splat_setup(monkeypatch):
    import importlib.util

    module_dir = Path(__file__).parents[1] / "src/bokehforge/review/splat_models"
    monkeypatch.syspath_prepend(str(module_dir))
    spec = importlib.util.spec_from_file_location("splat_setup", module_dir / "setup.py")
    setup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(setup)
    return setup


def test_setup_recovers_missing_package_installer(tmp_path, monkeypatch, splat_setup):
    from zipfile import ZipFile

    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    wheel = tmp_path / "uv.whl"
    with ZipFile(wheel, "w") as archive:
        archive.writestr("uv-0.6.4.data/scripts/uv", b"test installer")
        for name in ("LICENSE-MIT", "LICENSE-APACHE"):
            archive.writestr(f"uv-0.6.4.dist-info/licenses/{name}", name)
    monkeypatch.setattr(splat_setup, "UV_WHEEL", wheel.as_uri())
    directory = tmp_path / "managed"
    with pytest.raises(ValueError, match="Digest mismatch"):
        splat_setup.package_installer(directory)
    assert not list(directory.iterdir())
    monkeypatch.setattr(splat_setup, "UV_DIGEST", splat_setup.sha256(wheel))
    installer = Path(splat_setup.package_installer(directory))
    assert installer.read_bytes() == b"test installer"
    assert (installer.parent / "LICENSE-MIT").is_file()
    wheel.unlink()
    assert splat_setup.package_installer(directory) == str(installer)


@pytest.mark.skipif(sys.platform != "linux", reason="uses a Linux model launcher")
@pytest.mark.parametrize("broken", [True, False])
def test_setup_preserves_configured_python_launcher(tmp_path, monkeypatch, broken, splat_setup):
    from bokehforge.review.splat_models.runtime import ModelRuntime

    setup = splat_setup
    launcher = tmp_path / "model-python"
    runtime = ModelRuntime(tmp_path, archive=tmp_path, python=launcher)
    python = runtime.managed_python
    launcher.write_text(f'#!/bin/sh\nexec "{python if broken else Path("/bin/true")}" "$@"\n')
    launcher.chmod(0o755)
    extension = tmp_path / "gsplat_cuda.so"
    extension.touch()
    monkeypatch.setenv("BOKEHFORGE_GSPLAT_EXTENSION", str(extension))
    monkeypatch.setattr(runtime, "missing", list)
    monkeypatch.setattr(runtime, "client_ready", lambda: True)
    installed = []

    def install(target):
        assert target.python == launcher
        installed.append(target.managed_python)
        python.parent.mkdir(parents=True)
        python.symlink_to("/bin/true")

    monkeypatch.setattr(setup, "install_python", install)
    setup.bootstrap(runtime)
    assert installed == ([python] if broken else [])
    setup.bootstrap(runtime)
    assert installed == ([python] if broken else [])


@pytest.mark.parametrize("url", [
    "", None, [], "file:///tmp/v1", "https://", "http://localhost:99999",
    "http://user:secret@localhost", "https://a.example?key=secret",
    "https://a.example#secret", "http://a.example\n/path",
])
def test_invalid_image_endpoint(url):
    from bokehforge.review.splat_models.endpoint import api_endpoint

    with pytest.raises(ValueError, match="OpenAI base URL"):
        api_endpoint(url)


def test_image_endpoint_credentials_are_scoped_to_the_trusted_api():
    from bokehforge.review.splat_models.endpoint import (
        DEFAULT_BASE_URL,
        client_environment,
    )

    host = {"OPENAI_API_KEY": "only-for-host", "OPENAI_ORG_ID": "private"}
    local = client_environment(host, DEFAULT_BASE_URL)
    assert local["OPENAI_BASE_URL"] == "http://localhost:8317/v1"
    assert local["OPENAI_API_KEY"] == "local" and "OPENAI_ORG_ID" not in local
    assert "localhost" in local["no_proxy"]
    assert client_environment(host, "https://api.openai.com/")["OPENAI_API_KEY"] == "only-for-host"
    host["OPENAI_BASE_URL"] = "https://example.org/proxy/"
    assert client_environment(host, "https://example.org/proxy")["OPENAI_API_KEY"] == "only-for-host"
    assert client_environment(host, "https://example.org/other")["OPENAI_API_KEY"] == "local"
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        client_environment({}, "https://api.openai.com")


def test_setup_repairs_only_corrupt_weights_and_checks_the_replacement(tmp_path, monkeypatch, splat_setup):
    repaired = []
    good = tmp_path / "good"
    bad = tmp_path / "bad"
    good.write_bytes(b"weights")
    bad.write_bytes(b"partial")
    hashes = {name: splat_setup.sha256(good) for name in ("good", "bad")}

    def fetch(repo, filename, *, force_download, revision, token):
        assert repo == "model" and revision == "rev" and force_download and token is False
        repaired.append(filename)
        if len(repaired) == 2:
            (tmp_path / filename).write_bytes(good.read_bytes())
        return str(tmp_path / filename)

    monkeypatch.setattr("huggingface_hub.snapshot_download", lambda *a, **kw: str(tmp_path))
    monkeypatch.setattr("huggingface_hub.hf_hub_download", fetch)
    args = ("Fixture", "model", "rev", hashes.keys(), hashes)
    with pytest.raises(ValueError, match="Digest mismatch"):
        splat_setup.install_weights(*args)
    splat_setup.install_weights(*args)
    splat_setup.install_weights(*args)
    assert repaired == ["bad", "bad"]


def test_setup_uses_default_hub_for_partial_and_missing_snapshots(tmp_path, monkeypatch, splat_setup):
    from huggingface_hub.errors import LocalEntryNotFoundError

    snapshot = tmp_path / "hub" / "pinned revision"
    calls = []

    def download(repo, *, revision, token, local_files_only=False, allow_patterns=None):
        assert (repo, revision, token) == ("fixture/repo", "pinned", False)
        calls.append(local_files_only)
        if local_files_only:
            if not snapshot.exists():
                raise LocalEntryNotFoundError("empty cache")
        else:
            assert "weights" in allow_patterns and "config" in allow_patterns
            snapshot.mkdir(parents=True, exist_ok=True)
            (snapshot / "config").write_bytes(b"config")
            (snapshot / "weights").write_bytes(b"fixture")
        return str(snapshot)

    monkeypatch.setattr("huggingface_hub.snapshot_download", download)
    args = ("Fixture", "fixture/repo", "pinned", ("config", "weights"), {})
    splat_setup.install_weights(*args)
    assert calls == [True, False]
    calls.clear()
    splat_setup.install_weights(*args)
    assert calls == [True]
    calls.clear()
    (snapshot / "config").unlink()
    splat_setup.install_weights(*args)
    assert calls == [True, False]


def test_generator_retries_each_component_and_resumes_at_failed_step(tmp_path, monkeypatch, splat_setup):
    from functools import partial
    from subprocess import CalledProcessError

    setup = splat_setup
    request = tmp_path / "request.json"
    request.write_text(json.dumps({"job": {"prompt": "pinecone"}, "openai_base_url": "http://localhost:8317"}))
    runtime = SimpleNamespace(client_python="client", python="gpu", environment=dict, job_settings=dict)
    calls, delays = [], []

    def prepare(runtime):
        calls.append("setup")
        if calls.count("setup") == 1:
            raise OSError("download interrupted")

    def run(command, *, env, check):
        mode = command[-1]
        calls.append(mode)
        if calls.count(mode) <= (3 if mode == "fit" else 1):
            raise CalledProcessError(1, command)
        payload = json.loads(request.read_text())
        if mode == "studio":
            payload["job"]["image_prompt"] = "studio receipt"
            request.write_text(json.dumps(payload))
        else:
            assert payload["job"]["image_prompt"] == "studio receipt"

    monkeypatch.setattr(setup, "retry", partial(setup.retry, wait=delays.append))
    monkeypatch.setattr(setup, "ensure_setup", prepare)
    monkeypatch.setattr(setup.subprocess, "run", run)
    assert setup.generate(runtime, request) == 1
    assert calls == ["setup", "setup", "studio", "studio", "shape", "shape", "views", "views", "fit", "fit", "fit"]
    assert delays == [1, 1, 1, 1, 1, 2]
    assert setup.generate(runtime, request) == 0
    assert calls[11:] == ["setup", "fit"]


def saved_job(store, job_id, status, **changes):
    jobs = store / "jobs"
    jobs.mkdir(parents=True, exist_ok=True)
    job = {**prompt_request({"prompt": "A 32 mm beetle", "seed": 0}),
           "id": job_id, "created": "2026-01-01", "status": status, "count": 1, "completed": 0,
           "method": "Text-to-splat", "openai_base_url": "https://example.org/api", **changes}
    (jobs / f"{job_id}.json").write_text(json.dumps(job))
    return job


def test_sidebar_retries_saved_request_and_cancel_interrupts_backoff(tmp_path, monkeypatch):
    from playwright.sync_api import expect, sync_playwright

    saved_job(tmp_path, "beetle", "failed", error="temporary failure", stage="Fitting")
    saved_job(tmp_path, "legacy", "failed", method="flashworld", stage="Setup")
    (tmp_path / "jobs/beetle.log").write_text("previous attempt\n")
    events = Events()
    app = Splats(SimpleNamespace(root=tmp_path, splat_store=tmp_path), events)
    attempts = []

    def fail(job):
        attempts.append(job.copy())
        raise RuntimeError("generator offline")

    monkeypatch.setattr(app, "_batch", fail)
    wait = app.stop.wait
    monkeypatch.setattr(app.stop, "wait", lambda delay: wait(10))
    with sync_playwright() as playwright, ReviewServer(("127.0.0.1", 0)) as server:
        server.app = SimpleNamespace(splats=app, events=events, socket_rate=None, scores=SimpleNamespace(close=lambda: None))
        if not Path(playwright.chromium.executable_path).is_file():
            pytest.skip("Install Playwright Chromium to exercise the generation sidebar")
        browser = playwright.chromium.launch(executable_path=playwright.chromium.executable_path)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .02})
        thread.start()
        try:
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{server.server_port}/splats")
            retry = page.get_by_role("button", name="Retry generation for A 32 mm beetle")
            expect(retry).to_have_count(1)
            page.locator("#splat-prompt").fill("A different prompt")
            retry.press("Enter")
            expect(page.get_by_text("Retrying generation", exact=False)).to_be_visible()
            expect(retry).to_be_hidden()
            expect(page.get_by_text("temporary failure")).to_be_hidden()
            with pytest.raises(ValueError):
                app.retry("beetle")
            with pytest.raises(ValueError):
                app.retry("legacy")
            page.get_by_role("button", name="Cancel generation for A 32 mm beetle").click()
            expect(page.get_by_text("Cancelled", exact=False)).to_be_visible()
            expect(page.locator("#splat-prompt")).to_have_value("A different prompt")
            attempt, = attempts
            assert (attempt["id"], attempt["seed"], attempt["prompt"]) == ("beetle", 0, "A 32 mm beetle")
            assert attempt["openai_base_url"] == "https://example.org/api"
            assert app.log("beetle").startswith(b"previous attempt\nRetrying generation")
        finally:
            browser.close()
            server.shutdown()
            thread.join()


def test_shutdown_preserves_checkpoints_and_resumes_running_and_queued_jobs(tmp_path, monkeypatch):
    args = SimpleNamespace(root=tmp_path, splat_store=tmp_path)
    started, complete = Event(), Event()
    processes, exports = [], []

    class Subscriber:
        def publish(self, name, snapshot):
            jobs = snapshot()["jobs"]
            if len(jobs) == 2 and all(job["status"] == "completed" for job in jobs):
                complete.set()

    def generate(self, job, command, output, log, stage):
        processes.append(job["seed"])
        checkpoint = output / "request.json"
        payload = json.loads(checkpoint.read_text())
        if len(processes) == 1:
            payload["completed_steps"] = 2
            checkpoint.write_text(json.dumps(payload))
            started.set()
            assert self.stop.wait(10)
            return False
        if job["seed"] == 1:
            assert payload["completed_steps"] == 2
        return True

    def export(output, job):
        exports.append(job["seed"])
        if len(exports) == 1:
            raise OSError("temporary write failure")
        write_test_splat(output)

    monkeypatch.setattr(Splats, "_run_process", generate)
    monkeypatch.setattr("bokehforge.review.splats.export_asset", export)
    app = Splats(args, Subscriber())
    try:
        app.start({"prompt": "beetle", "seed": 1})
        assert started.wait(5)
        app.start({"prompt": "leaf", "seed": 2})
        other = Splats(args, Subscriber())
        try:
            assert other.worker is None
        finally:
            other.close()
    finally:
        app.close()
    assert all(job["status"] == "interrupted" for job in app.jobs.values())
    resumed = Splats(args, Subscriber())
    try:
        assert complete.wait(8)
        assert processes == [1, 1, 2]
        assert exports == [1, 1, 2]
        assert len(resumed.assets()["assets"]) == 2
        assert not list((tmp_path / "generated").rglob(".building"))
    finally:
        resumed.close()


def write_test_splat(folder):
    properties = "".join(f"property float {name}\n" for name in sorted(GAUSSIAN_PROPERTIES))
    (folder / "source.ply").write_bytes(
        f"ply\nformat binary_little_endian 1.0\nelement vertex 1\n{properties}end_header\n".encode()
        + bytes(4 * len(GAUSSIAN_PROPERTIES))
    )


def test_startup_recovers_in_queue_order_without_replaying_saved_assets(tmp_path, monkeypatch):
    saved_job(tmp_path, "later", "queued", created="2026-01-03")
    saved_job(tmp_path, "earlier", "running", created="2026-01-02")
    saved_job(tmp_path, "manual", "interrupted", queued_at="2026-01-04")
    saved_job(tmp_path, "renamed", "running")
    saved_job(tmp_path, "cancelled", "cancelled")
    saved_job(tmp_path, "stopping", "stopping", stage="Stopping generation")
    saved_job(tmp_path, "bad", "running", seed=-1)
    saved_job(tmp_path, "failed", "failed")
    saved_job(tmp_path, "done", "completed", completed=1)
    finished = tmp_path / "generated/renamed/00000001"
    finished.mkdir(parents=True)
    write_test_splat(finished)
    attempts = []
    done = Event()

    def fail(self, job, *args):
        attempts.append(job["id"])
        raise RuntimeError("offline")

    class Subscriber:
        def publish(self, name, snapshot):
            if any(job["id"] == "manual" and job["status"] == "failed" for job in snapshot()["jobs"]):
                done.set()

    monkeypatch.setattr(Splats, "_run_process", fail)
    app = Splats(SimpleNamespace(root=tmp_path, splat_store=tmp_path), Subscriber())
    try:
        assert done.wait(10)
        assert attempts == ["earlier", "earlier", "later", "later", "manual", "manual"]
        assert app.jobs["renamed"]["status"] == "completed"
        assert app.jobs["renamed"]["last_asset"] == app.assets()["assets"][0]["id"]
        assert app.jobs["stopping"]["status"] == "cancelled"
        assert app.jobs["bad"]["status"] == "interrupted"
        assert app.jobs["manual"]["error"] == "offline"
    finally:
        app.close()


def test_spark_preview_keeps_first_fifteen_terms_of_each_channel(tmp_path):
    from bokehforge.review.splat_library import read_ply_header, write_render_ply
    from bokehforge.review.splat_models.ply_writer import write_gaussians

    master = tmp_path / "source.ply"
    preview = tmp_path / "preview.ply"
    xyz = np.zeros((2, 3))
    coeff = np.arange(144).reshape(2, 3, 24)
    write_gaussians(master, xyz, xyz, coeff.transpose(0, 2, 1), [1, 2], xyz,
                    np.tile([1, 0, 0, 0], (2, 1)), comment="test")
    with master.open("rb") as stream, preview.open("wb") as target:
        write_render_ply(stream, target, read_ply_header(stream), spark=True)
    rows, degree = raw_rows(preview)
    assert degree == 3 and raw_rows(master)[1] == 4
    np.testing.assert_array_equal(rows["opacity"], [1, 2])
    np.testing.assert_array_equal(fields(rows, (f"f_rest_{i}" for i in range(45))),
                                  coeff[:, :, :15].reshape(2, 45))


def test_legacy_blender_checkpoint_reuses_studio_and_shape(tmp_path, monkeypatch, splat_setup):
    from bokehforge.review.splat_models import blend

    request = tmp_path / "request.json"
    request.write_text(json.dumps({"completed_steps": 1, "job": {
        "prompt": "An object", "asset_type": "blender", "image_prompt": "Original studio prompt",
    }}))
    runtime = SimpleNamespace(job_settings=lambda: {}, environment=lambda: {}, client_python="client", python="gpu")
    calls = []

    def run(command, *, env, check):
        calls.append(command[-1])

    def export(folder, job, executable):
        assert job["image_prompt"] == "Original studio prompt"
        calls.append("blender")

    monkeypatch.setenv("BLENDER", sys.executable)
    monkeypatch.setattr(splat_setup, "ensure_setup", lambda _: None)
    monkeypatch.setattr(splat_setup.subprocess, "run", run)
    monkeypatch.setattr(blend, "generate", export)
    assert splat_setup.generate(runtime, request) == 0
    assert calls == ["shape", "blender"]
    assert splat_setup.generate(runtime, request) == 0
    assert calls[2:] == ["blender"]


def test_blender_job_installs_once_uses_queued_endpoint_and_reuses_plan(tmp_path, monkeypatch, splat_setup):
    from bokehforge.review.splat_models import assembly

    request = tmp_path / "request.json"
    job = dict(prompt="An object", asset_type="blender", seed=5, extent_m=.025)
    request.write_text(json.dumps(dict(job=job, openai_base_url="http://localhost:8317")))
    runtime = SimpleNamespace(archive=tmp_path / "store")
    calls = []

    def prepare(rt, install, package):
        assert rt.archive.exists()
        calls.append("setup")
        return "geometry"

    def construct(path, payload, rt, python, env):
        assert python == "geometry" and payload["job"] == job
        assert env["OPENAI_BASE_URL"] == "http://localhost:8317/v1"
        assert env["OPENAI_API_KEY"] == "local"
        calls.append("compile")
        payload.update(completed_steps=2, construction="checksum")
        path.write_text(json.dumps(payload))

    def pack(folder, payload, executable):
        assert folder == tmp_path and payload["construction"] == "checksum"
        calls.append("export")

    monkeypatch.setenv("BLENDER", sys.executable)
    monkeypatch.setenv("OPENAI_BASE_URL", "https://example.org")
    monkeypatch.setenv("OPENAI_API_KEY", "unrelated")
    monkeypatch.setattr(assembly, "prepare", prepare)
    monkeypatch.setattr(assembly, "construct", construct)
    monkeypatch.setattr(assembly, "pack", pack)
    monkeypatch.setattr(assembly, "inspect_geometry", lambda *args: calls.append("check"))
    assert splat_setup.generate(runtime, request, studio_only=True) == 0
    assert calls == ["setup", "compile", "check"]
    assert splat_setup.generate(runtime, request) == 0
    assert calls == ["setup", "compile", "check", "export"]
