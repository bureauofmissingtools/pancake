import pytest
from score import summarize


def test_score():
    assert summarize([100] * 10)["score"] == 100
    assert summarize([0, 10, 20, 30, 40, 50, 60, 70, 80, 90]) == {
        "score": 31.5,
        "weakest": [1],
        "minimum": 0,
        "mean": 45.0,
    }
    assert summarize([1, 1] + [100] * 8)["weakest"] == [1, 2]
    for missing in ([-1] + [60] * 9, [99] * 9, [101] * 10):
        with pytest.raises(ValueError):
            summarize(missing)


def test_scoring_checks_method_count_and_generated_views(tmp_path, monkeypatch):
    import hashlib
    import json

    import score

    prompts = [{"seed": i, "prompt": f"Specimen {i}"} for i in range(10)]
    grades = [10] * 10
    with pytest.raises(ValueError, match="standalone"):
        score.score_batch(tmp_path, prompts, grades)
    data = b"synthetic reference"
    digest = hashlib.sha256(data).hexdigest()
    for i in range(10):
        folder = tmp_path / f"{i + 1:02}"
        folder.mkdir()
        (folder / "source.ply").touch()
        (folder / "studio.png").write_bytes(data)
        (folder / "edit-0.png").write_bytes(data)
        receipt = {
            "method": "test" if i else "different",
            "source_photo_sha256": digest,
            "settings": {"edit_digests": [digest]},
        }
        (folder / "generation.json").write_text(json.dumps(receipt))
    monkeypatch.setattr(
        score, "audit_asset", lambda path, case: {"sha256": path.parent.name}
    )
    with pytest.raises(ValueError, match="one method"):
        score.score_batch(tmp_path, prompts, grades)
    (tmp_path / "01" / "generation.json").write_text(json.dumps(receipt))
    assert score.score_batch(tmp_path, prompts, grades)["score"] == 10
    (tmp_path / "04" / "edit-0.png").write_bytes(b"changed")
    with pytest.raises(ValueError, match="differs"):
        score.score_batch(tmp_path, prompts, grades)
