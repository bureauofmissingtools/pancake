"""Offline evidence, escalation, blind bounds and ordered batch regressions."""

from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
import pytest

import inspection
import review
import review_batch as batch


def points(**changes):
    return {**dict.fromkeys(batch.CRITERIA, 100), **changes}


def test_surface_crops_keep_native_pixels_and_avoid_empty_background():
    rgb = np.full((1024, 1280, 3), 25, dtype=np.uint8)
    # Narrow, separated fibers along an off-center boundary.
    rgb[100:900, 140:560:3] = [222, 35, 160]
    crop, box = inspection.detail(Image.fromarray(rgb))
    assert crop.size == (512, 448)
    x, y, right, bottom = box
    assert x < 384
    assert np.array_equal(np.asarray(crop), rgb[y:bottom, x:right])


def test_motion_finds_single_frame_pop_between_regular_angles(tmp_path):
    frames = np.full((49, 160, 200, 3), 95, dtype=np.uint8)
    frames[13, 50:90, 70:100] = [25, 25, 25]
    result = inspection.motion_sheet(tmp_path, "B", frames)
    assert result["transitions"] == [12, 13]
    assert 13 in result["diagnostic_frames"] and 13 not in inspection.SAMPLES
    assert "occlusion change" in result["flags"]
    with Image.open(tmp_path / "motion.png") as sheet:
        assert sheet.size == (600, 728)
        assert sheet.getpixel((result["diagnostic_frames"].index(13) * 200 + 80, 3 * 182 + 70)) == (25, 25, 25)
    with pytest.raises(ValueError):
        inspection.motion_sheet(tmp_path, "A", frames[:-1])


def test_motion_pigment_glints_and_internal_color_changes_are_only_cues():
    frames = np.full((49, 160, 200, 3), 65, dtype=np.uint8)
    assert inspection.transitions(frames)["flags"] == ["nearly invariant"]
    frames[:, 40:44, 50:65] = 245
    assert "surface-aligned bright marks" in inspection.transitions(frames)["flags"]
    # An internal colored patch jumps while its outer silhouette stays fixed.
    frames[23:, 80:104, 85:107] = [10, 65, 255]
    diag = inspection.transitions(frames)
    assert diag["transitions"] == [22]
    assert "appearance jump" in diag["flags"] and "occlusion change" not in diag["flags"]


def test_extrema_apply_deduction_then_ceiling_then_half_up():
    assert review.grade_bounds(points(), full_inspection=True) == (80, 100)
    assert review.grade_bounds(points()) == (80, 94)
    assert review.rounded_grade(Fraction(97, 2), 0, 100) == 49
    # All possible rankings are bounded by p=100 at rank 1 and p<=10.
    for anchor in review.ANCHORS:
        for faithfulness in review.ANCHORS:
            scores = points(macro_detail=anchor, faithfulness=faithfulness)
            tech = review.technical_score(scores)
            ceiling = review.grade_ceiling(scores, False)
            low, high = review.grade_bounds(scores)
            for p, rank in [(0, 10), (10, Fraction(11, 2)), (25, 3), (50, Fraction(3, 2)), (100, 1)]:
                deduction = review.blind_deduction(tech, p, rank)
                assert low <= int(min(ceiling, tech - deduction) + Fraction(1, 2)) <= high


def test_invariant_can_be_above_50_and_never_reads_key(monkeypatch):
    scores = points(faithfulness=90, geometry=50, macro_detail=35, optical_behavior=50)
    assert review.technical_score(scores) > 50
    monkeypatch.setattr(review, "trial_for_packet", lambda _: pytest.fail("accessed blind store"))
    result = review.final_grade(None, scores)
    assert result["bounds"] == [50, 50] and result["final"] == 50
    assert result["blind"] == "invariant"
    assert result["deduction"] is result["ranking"] is None


@pytest.fixture
def packet(tmp_path, monkeypatch):
    monkeypatch.setattr(review, "blind_root", lambda: tmp_path / "private")
    directory = tmp_path / "001"
    directory.mkdir()
    for f in ["packet.png", "overview.mp4", *inspection.standard_files(),
              *batch.EVIDENCE.values(), *(f"macro/{key}/strip.png" for key in "ABCD")]:
        path = directory / f
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"evidence")
    record = dict(code="001", candidate="a" * 64, prompt="A leaf", lineup=None, status="rendered",
                  frames=batch.VIEWS, native_views=review.NATIVE_VIEWS,
                  macros={k: {"diagnostics": {"transitions": []}} for k in "ABCD"})
    batch.publish(tmp_path / "manifest.json", [record])
    return review.packet_index(tmp_path, record)["packets"][0]


def config(*packets, exhaustive=False, reuse_only=False):
    return dict(packets=packets, exhaustive=exhaustive, reuse_only=reuse_only)


def test_inspection_sticky_escalation_and_lock(tmp_path, packet):
    packet["diagnostics"]["B"]["transitions"] = [7]
    assert batch.inspect(packet, False)["required"] == ["motion:B"]
    draft = {"points": [75, 50, 50, 85, 50, 75], "escalate": ["033"]}
    result = batch.submit(tmp_path, 1, packet, draft, False)
    assert result["required"] == ["033", *batch.DETAIL, "motion:B"]
    assert not (tmp_path / "locked-1.json").exists()
    draft = {"points": [75, 50, 50, 50, 50, 75]}
    assert batch.submit(tmp_path, 1, packet, draft, False) == result
    draft["checked"] = result["required"]
    assert batch.submit(tmp_path, 1, packet, draft, False) == {"locked": 1}
    with pytest.raises(ValueError, match="locked"):
        batch.submit(tmp_path, 1, packet, draft, False)


def test_ambitious_anchors_and_missing_evidence(tmp_path, packet):
    for scores, needs in [(points(geometry=10), sorted([*batch.DETAIL, *batch.MOTION])),
                          (points(), ["full"])]:
        assert batch.required(packet, scores, False) == set(needs)
    assert batch.submit(tmp_path, 1, packet, {"points": points()}, False)["required"] == ["full"]
    (tmp_path / "001/overview.mp4").unlink()
    with pytest.raises(ValueError, match="Missing evidence"):
        batch.submit(tmp_path, 1, packet, {"points": points(), "checked": ["full"]}, False)
    batch.submit(tmp_path, 1, packet, {"error": "Missing video"}, False)
    assert batch.advance(tmp_path, config(packet))["grades"] == [-1]


def test_no_trial_before_locks_or_for_invariant(tmp_path, packet, monkeypatch):
    monkeypatch.setattr(review, "prepare_lineup", lambda *_: pytest.fail("opened pool"))
    batch.submit(tmp_path, 1, packet, {"points": [50] * 6}, False)
    with pytest.raises(ValueError, match="Awaiting"):
        batch.advance(tmp_path, config(packet, packet))
    batch.submit(tmp_path, 2, packet, {"points": [75] * 6}, False)
    assert batch.advance(tmp_path, config(packet, packet, reuse_only=True))["grades"] == [50, -1]
    assert not (review.trial_dir("a" * 64) / "attempt.json").exists()


@pytest.mark.parametrize("reply, expected", [("invalid", -1), ("", -1), ("valid", 75)])
def test_ordered_batch_single_dispatch_resume_and_failure(tmp_path, packet, monkeypatch, reply, expected):
    with TemporaryDirectory(dir="/tmp", prefix="images-") as dirname:
        lineup = Path(dirname)
        for k in review.LINEUP_IDS:
            (lineup / f"{k}.png").touch()

        def setup(candidate, folder, cache):
            private = review.trial_dir(candidate)
            private.mkdir(parents=True)
            batch.publish(private / "key.json", dict(zip(review.LINEUP_IDS, [None, *range(9)], strict=True)))
            return lineup

        monkeypatch.setattr(review, "prepare_lineup", setup)
        monkeypatch.setattr(review, "packet_cache", lambda: tmp_path)
        run = config(packet, packet, packet)
        for i in (1, 3):
            batch.submit(tmp_path, i, packet, {"points": [75] * 6}, False)
        batch.submit(tmp_path, 2, packet, {"error": "no prompt"}, False)
        assert batch.advance(tmp_path, run) == {"dispatch": dirname, "position": 1}
        with pytest.raises(ValueError, match="already dispatched"):
            batch.advance(tmp_path, run)
        with pytest.raises(ValueError, match="original selector"):
            batch.advance(tmp_path, run, reply, 3)
        if reply == "valid":
            reply = json.dumps([[k, 10] for k in review.LINEUP_IDS])
        result = batch.advance(tmp_path, run, reply, 1)
        assert result["grades"] == [expected, -1, expected]
        assert result == batch.advance(tmp_path, run)
        assert not (tmp_path / "pending.json").exists()


def test_exhaustive_mode_requires_full_and_saved_trial(tmp_path, packet):
    draft = {"points": [50] * 6}
    assert batch.submit(tmp_path, 1, packet, draft, True)["required"] == ["full"]
    batch.submit(tmp_path, 1, packet, dict(draft, checked=["full"]), True)
    assert batch.advance(tmp_path, config(packet, exhaustive=True, reuse_only=True))["grades"] == [-1]


def test_preparation_preserves_missing_and_duplicate_inputs(tmp_path, packet, monkeypatch):
    monkeypatch.setattr(batch, "mkdtemp", lambda **kwargs: str(tmp_path))

    def render(path, prompt):
        if not prompt:
            raise ValueError("Missing original prompt")
        return {"packets": [packet]}

    monkeypatch.setattr(review, "prepare_packet", render)
    item = {"path": "sample.ply", "prompt": "A leaf"}
    summary = batch.prepare([item, {"path": "sample.ply"}, item], reuse_only=True)
    assert summary["inspect"] == [1, 3]
    assert len(batch.inspect(packet, False)["standard"]) == 12
    for i in summary["inspect"]:
        batch.submit(tmp_path, i, packet, {"points": [50] * 6}, False)
    report = batch.advance(tmp_path, batch.read(tmp_path / "batch.json"))
    assert report["grades"] == [50, -1, 50]
