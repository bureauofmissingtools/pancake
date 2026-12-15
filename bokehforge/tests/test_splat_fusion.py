"""Regression checks for the production multiview finish and job handoff."""

import json
from pathlib import Path

import numpy as np
import pytest
import torch
from bokehforge.review.splat_library import load_asset
from bokehforge.review.splat_models.calibration import fields, raw_rows
from bokehforge.review.splat_models.prompt import export_asset, prompt_request
from bokehforge.review.splat_models.runtime import sha256


@pytest.fixture(autouse=True)
def model_path(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).parents[1] / "src/bokehforge/review/splat_models")
    )


def test_camera_preference_and_unseen_regions():
    from surface_fusion import combine, visible

    weak = torch.tensor([[0.0, 1.0, 0.0, 1.0], [0.0, 0.0, 0.0, 0.0]])
    strong = torch.tensor([[4.0, 0.0, 0.0, 4.0], [0.0, 0.0, 0.0, 0.0]])
    detail, trust = combine([weak, strong])
    assert detail[0, 0] > 0.98 and 0.8 < trust[0] < 1.0
    np.testing.assert_array_equal(detail[1], 0)
    assert trust[1] == 0
    assert visible(np.array([1.0, 0.0001, 0.0, 2.0])).tolist() == [0, 3]


def scene(terms):
    points = np.random.default_rng(0).uniform(-0.5, 0.5, (800, 3)).astype("f")
    sh = np.zeros((len(points), terms, 3), "f")
    sh[:, 4] = 0.08
    sh[:, -1, 2] = 0.27
    # Faint samples must survive export without a second foreground filter.
    alpha = np.linspace(0.0001, 0.8, len(points), dtype="f")
    logs = np.full_like(points, -5.0)
    quat = np.tile(np.array([1.0, 0.0, 0.0, 0.0], "f"), (len(points), 1))
    return points, sh, alpha, logs, quat


@pytest.mark.parametrize("degree", [3, 4])
def test_metric_master_survives_queue_handoff(tmp_path, degree):
    from publication import publish
    from worker import write_metric

    job = prompt_request({"prompt": "A 31 mm stone", "seed": 42})
    master = tmp_path / "source.ply"
    data = scene((degree + 1) ** 2)
    span, stats = write_metric(master, data, job["extent_m"])
    digest = sha256(master)
    publish(tmp_path, job, job, span, stats, {})
    export_asset(tmp_path, job)
    assert sha256(master) == digest
    assert not (tmp_path / "native.ply").exists()
    asset = load_asset(master, {})
    assert len(asset.data["views"]) == 8
    assert asset.data["sh_degree"] == degree
    assert asset.data["gaussians"] == 800
    rows, order = raw_rows(master)
    assert order == degree
    assert np.ptp(fields(rows, "xyz"), axis=0).max() == pytest.approx(0.031)
    assert rows["z"].min() == pytest.approx(0.0)
    np.testing.assert_allclose(rows[f"f_rest_{3 * ((degree + 1) ** 2 - 1) - 1}"], 0.27)
    assert json.loads((tmp_path / "generation.json").read_text())["sh_degree"] == degree


def test_clear_material_and_invalid_export(tmp_path):
    from surface_fusion import fuse
    from worker import write_metric

    data = scene(25)
    normals = np.tile([0.0, 0.0, 1.0], (800, 1)).astype("f")
    out = fuse(tmp_path, data, np.ones(800), normals, "A glass bead", 1, 100)
    assert np.all(out[2] < data[2])
    assert np.any(out[1][:, 1:4])
    out[1][0, 0, 0] = np.nan
    with pytest.raises(ValueError, match="nonfinite"):
        write_metric(tmp_path / "invalid.ply", out, 0.025)
