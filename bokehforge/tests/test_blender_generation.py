"""Text-to-Blender geometry, material and queue contracts."""

import json
from threading import Event
from types import SimpleNamespace

import numpy as np
import pytest

from bokehforge.review.events import Events
from bokehforge.review.splat_models import blend
from bokehforge.review.splat_models.runtime import sha256
from bokehforge.review.splats import Splats, resumable


def test_surface_nets_make_outward_quads_and_preserve_a_bore():
    x, y, z = np.mgrid[-20:21, -20:21, -20:21]
    field = 5.3**2 - ((np.hypot(x, y) - 11.5)**2 + z**2)
    vertices, faces = blend.surface_nets(field)
    vertices -= 20
    assert len(faces) > 0 and np.hypot(*vertices[:, :2].T).min() > 5
    a, b, c, d = vertices[faces].transpose(1, 0, 2)
    normal = np.cross(b - a, d - a)
    center = (a + b + c + d) / 4
    radial = center.copy()
    radial[:, 2] = 0
    radial *= 11.5 / np.linalg.norm(radial, axis=1)[:, None]
    assert np.all(np.sum(normal * (center - radial), axis=1) > 0)
    edges = np.stack([faces, np.roll(faces, 1, axis=1)], axis=-1).reshape(-1, 2)
    _, counts = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    assert np.all(counts == 2)


def test_mesh_uses_metric_extent_and_object_space_pigment():
    points = np.random.default_rng(8).normal(size=(5000, 3))
    points /= np.linalg.norm(points, axis=1)[:, None]
    data = dict(xyz=points, alpha=np.full(len(points), .8), logs=np.full(points.shape, -3.5),
                dc=np.column_stack([points[:, 0], points[:, 1], points[:, 2]]))
    result = blend.reconstruct(data, .037, blend.material("polished brass"), resolution=48)
    xyz = result["vertices"]
    assert np.ptp(xyz, axis=0).max() == pytest.approx(.037)
    assert xyz[:, 2].min() == 0
    assert np.all(np.isfinite(result["rgb"]))
    assert np.corrcoef(xyz[:, 0], result["rgb"][:, 0])[0, 1] > .9
    assert np.all((result["roughness"] > 0) & (result["roughness"] < 1))
    data["alpha"].fill(0)
    with pytest.raises(ValueError, match="Too few"):
        blend.reconstruct(data, .037, blend.material("glass"))


def test_material_families():
    assert blend.material("polished brass")["metallic"] == 1
    assert blend.material("clear glass")["transmission"] > .9
    assert blend.material("iridescent cuticle")["film_nm"] > 0
    assert blend.material("rough clay")["roughness"] > blend.material("glossy ceramic")["roughness"]


@pytest.mark.parametrize("kind", ["mesh", "blend", [], None])
def test_unknown_generation_types_are_rejected(tmp_path, kind):
    app = Splats(SimpleNamespace(root=tmp_path), Events())
    try:
        with pytest.raises(ValueError, match="Blender object"):
            app.start({"asset_type": kind, "prompt": "test"})
    finally:
        app.close()


def test_blender_selection_survives_publication_and_rescan(tmp_path, monkeypatch):
    complete = Event()
    prompt = "A 24 mm glass bead"

    class Subscriber:
        def publish(self, name, snapshot):
            if any(job["status"] == "completed" for job in snapshot()["jobs"]):
                complete.set()

    def run(self, job, command, output, log, stage):
        payload = json.loads((output / "request.json").read_text())
        assert payload["job"] == dict(seed=23, extent_m=.024, prompt=prompt, asset_type="blender")
        assert payload["openai_base_url"] == "http://localhost:8317/v1"
        assert resumable(job) and not resumable(dict(job, asset_type="splat"))
        with pytest.raises(ValueError, match="checkpoint"):
            self._prepare_request(dict(job, asset_type="splat"), output)
        (output / "scaffold.npz").touch()
        target = output / "source.blend"
        target.write_bytes(b"test")
        receipt = dict(payload["job"], model=job["method"], label=prompt, blend_sha256=sha256(target))
        (output / "generation.json").write_text(json.dumps(receipt))
        return True

    monkeypatch.setattr(Splats, "_run_process", run)
    app = Splats(SimpleNamespace(root=tmp_path), Subscriber())
    try:
        entry = app.start(dict(prompt=prompt, seed=23, asset_type="blender"))
        assert entry["method"] == "Text-to-Blender"
        assert complete.wait(5)
        asset, = app.assets()["assets"]
        assert asset["format"] == "blend" and asset["method"] == "Text-to-Blender"
        assert asset["label"] == prompt
        path = app.file(asset["id"], "blend")
        assert path.name == "source.blend" and path.is_file()
        assert {file.name for file in path.parent.iterdir()} == {"generation.json", "source.blend"}
        assert app.refresh()["assets"] == [asset]
    finally:
        app.close()


def test_blender_queue_limits_parallel_jobs_cancels_only_target_and_drains(tmp_path, monkeypatch):
    from threading import Lock
    from bokehforge.review.splat_models.pipeline import BlenderPipeline

    started = [Event() for _ in range(4)]
    release, finished = Event(), Event()
    guard = Lock()
    active = set()
    high_water = []

    def run(self, command, request, control, emit):
        job = json.loads(request.read_text())["job"]
        seed = job["seed"]
        with guard:
            active.add(seed)
            high_water.append(len(active))
        try:
            emit(f"STACKROOM_STAGE Testing {seed}\n")
            started[seed].set()
            if seed == 1:
                assert control.stop.wait(5)
                control.check()
            assert release.wait(5)
            control.check()
            path = request.parent / "source.blend"
            path.write_bytes(bytes([seed]))
            receipt = dict(job, model="Text-to-Blender", label=job["prompt"], blend_sha256=sha256(path))
            (request.parent / "generation.json").write_text(json.dumps(receipt))
        finally:
            with guard:
                active.remove(seed)

    class Subscriber:
        def publish(self, name, snapshot):
            if sum(j["status"] == "completed" for j in snapshot()["jobs"]) == 3:
                finished.set()

    monkeypatch.setattr(BlenderPipeline, "generate", run)
    app = Splats(SimpleNamespace(root=tmp_path), Subscriber())
    try:
        jobs = [app.start(dict(prompt=f"A bead {i}", seed=i, asset_type="blender")) for i in range(4)]
        assert all(e.wait(5) for e in started[:3])
        assert not started[3].is_set()
        app.cancel(jobs[1]["id"])
        assert started[3].wait(5)
        release.set()
        assert finished.wait(5)
        assert max(high_water) == BlenderPipeline.capacity
        assert sorted(x["label"] for x in app.assets()["assets"]) == ["A bead 0", "A bead 2", "A bead 3"]
        assert app.jobs[jobs[1]["id"]]["status"] == "cancelled"
    finally:
        release.set()
        app.close()
    assert app.pipeline is None and not app.active


def test_blender_stages_overlap_and_resume_without_sharing_job_data(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from bokehforge.review.splat_models import pipeline

    photo2, gpu1, export1, gpu2 = (Event() for _ in range(4))
    calls = []
    scheduler = pipeline.BlenderPipeline(None)

    def child(command, folder, env, control, emit):
        request = folder / "request.json"
        data = json.loads(request.read_text())
        n = data["job"]["seed"]
        if "--studio-only" in command:
            if n == 2:
                photo2.set()
                assert gpu1.wait(5)
            data.setdefault("completed_steps", 1)
            request.write_text(json.dumps(data))
        else:
            assert data["completed_steps"] == 2
            if n == 1:
                export1.set()
                assert gpu2.wait(5)
            calls.append(("packed", n))

    def shape(path, control, emit):
        n = json.loads(path.read_text())["job"]["seed"]
        calls.append(("shape", n))
        if n == 1:
            gpu1.set()
            assert photo2.wait(5)
        else:
            gpu2.set()
            assert export1.wait(5)

    monkeypatch.setattr(pipeline, "run_child", child)
    monkeypatch.setattr(scheduler, "_shape", shape)
    for i in (1, 2):
        folder = tmp_path / str(i)
        folder.mkdir()
        (folder / "request.json").write_text(json.dumps({"job": {"seed": i}}))

    def run(i):
        scheduler.generate([], tmp_path / str(i) / "request.json", pipeline.Control(), lambda x: None)

    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(run, 1)
        assert gpu1.wait(5)
        second = pool.submit(run, 2)
        first.result()
        second.result()
    run(2)
    assert calls == [("shape", 1), ("shape", 2), ("packed", 1), ("packed", 2), ("packed", 2)]


def test_queued_stage_can_be_cancelled_before_active_stage_finishes(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from bokehforge.review.splat_models.pipeline import Control, Slot

    slot, first, queued, waiting = Slot(), Control(), Control(), Event()
    wait = slot.changed.wait

    def block(*args):
        waiting.set()
        return wait(*args)

    def competing_job():
        with slot.acquire(queued):
            pytest.fail("Cancelled job obtained the resource")

    monkeypatch.setattr(slot.changed, "wait", block)
    with ThreadPoolExecutor(1) as pool, slot.acquire(first):
        other = pool.submit(competing_job)
        assert waiting.wait(5)
        queued.cancel()
        with pytest.raises(RuntimeError, match="stopped"):
            other.result(timeout=5)
    assert not slot.queue
