"""Sampling protocol tests. Use disposable histories only."""

import json

import pytest

import draw


def test_stratified_draws_cycle_only_after_exhaustion(tmp_path):
    pool, digest = draw.load_pool()
    used = set()
    for i in range(1, 32):
        revision = f"frozen-{i}"
        folder = draw.draw(tmp_path, i, revision)
        receipt = (folder / "draw.json").read_text()
        data = json.loads(receipt)
        assert data["pool_sha256"] == digest
        assert {c["archetype"] for c in data["cases"]} == pool.keys()
        assert len(data["cases"]) == 10
        for case in data["cases"]:
            assert case["prompt"] in pool[case["archetype"]]
            assert case["prompt"] not in used
            used.add(case["prompt"])
        if i % 10 == 0:
            assert len(used) == 100
            used.clear()
        assert draw.draw(tmp_path, i, revision) == folder
        assert receipt == (folder / "draw.json").read_text()
        with pytest.raises(ValueError):
            draw.draw(tmp_path, i, "changed")
    assert len(used) == 10


def test_history_must_be_contiguous_and_replayable(tmp_path):
    with pytest.raises(FileNotFoundError):
        draw.draw(tmp_path, 2, "skip")
    receipt = draw.draw(tmp_path, 1, "first") / "draw.json"
    data = json.loads(receipt.read_text())
    data["cases"][0]["prompt"] = "replacement"
    receipt.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        draw.draw(tmp_path, 2, "second")
