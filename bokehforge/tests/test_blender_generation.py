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
