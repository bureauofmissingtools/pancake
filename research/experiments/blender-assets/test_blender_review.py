"""Blender grading contracts. These tests do not launch Blender or a selector."""

from hashlib import sha256
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation


spec = importlib.util.spec_from_file_location("blender_review", Path(__file__).with_name("review.py"))
review = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review)
batch = review.batch


def test_depth_unprojects_axial_z_and_ignores_misses():
    rotation = Rotation.from_euler("xyz", [13, 27, 71], degrees=True)
    frame = dict(quaternion=rotation.as_quat(), position=[1, 2, 3], size=[12, 8], fov=90)
    depth = np.array([[np.inf, 4, 0], [np.nan, -1, 8]])
    points = review.surface_points(frame, depth)
    local = rotation.inv().apply(points - frame["position"])
    np.testing.assert_allclose(local, [[.5, 1.5, -4], [9, -5, -8]])
    assert review.surface_points(frame, np.zeros_like(depth)).shape == (0, 3)


def test_candidate_identity_ignores_name(tmp_path):
    source = tmp_path / "a.blend"
    source.write_bytes(b"packed asset")
    candidate = review.digest(source)
    assert candidate == sha256(b"packed asset").hexdigest()
    assert candidate == review.digest(source.rename(tmp_path / "b.blend"))


@pytest.fixture
def packet(tmp_path, monkeypatch):
    def capture(path, output):
        assert path.name == "a.blend"
        return dict(status="rendered", frames=batch.VIEWS, native_views=review.shared.NATIVE_VIEWS,
                    macros={k: {"diagnostics": {"transitions": []}} for k in "ABCD"},
                    source_extent_m=.022, candidate="a"*64)

    monkeypatch.setattr(review, "render", capture)
    monkeypatch.setattr(review, "mkdtemp", lambda **kwargs: str(tmp_path))
    index = review.prepare_packet(Path("a.blend"), "A 22 mm glass bead")
    assert index["rubric"] == review.RUBRIC != review.shared.RUBRIC
    packet, = index["packets"]
    assert packet["lineup"] is None
    assert batch.read(tmp_path / "manifest.json")[0]["rubric"] == review.RUBRIC
    for name in [*packet["standard"], *batch.evidence(packet, {"full"})]:
        path = Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"pixels")
    return packet


def test_review_escalates_both_raw_detail_and_optical_evidence(tmp_path, packet):
    initial = batch.inspect(packet, False)
    assert initial["scale_m"] == .022
    assert initial["prompt"] == "A 22 mm glass bead"
    assert len([f for f in initial["standard"] if f.endswith("probes.png")]) == 5
    draft = dict(points=[50, 35, 50, 85, 85, 50])
    reply = batch.submit(tmp_path, 1, packet, draft, False)
    assert set(reply["required"]) == {*batch.DETAIL, *batch.MOTION, "probe:035",
                                       *(f"probe:{k}" for k in "ABCD")}
    assert len(reply["additional"]) == 4*2 + 4 + 5*4
    assert str(tmp_path / "001/macro/C/raw.png") in reply["additional"]
    assert str(tmp_path / "001/relit.png") in reply["additional"]
    draft["checked"] = reply["required"]
    assert batch.submit(tmp_path, 1, packet, draft, False) == {"locked": 1}
    settings = dict(rubric=review.RUBRIC, packets=[packet], reuse_only=True, exhaustive=False)
    report = batch.advance(tmp_path, settings)
    assert report["grades"] == [49]  # Technical 49.25, blind-invariant.
    assert json.loads(Path(report["report"]).read_text())[0]["rubric"] == review.RUBRIC


def test_full_checks_actual_files(tmp_path, packet):
    (tmp_path / "001/macro/B/chart2.png").unlink()
    with pytest.raises(ValueError, match="Missing evidence"):
        batch.submit(tmp_path, 1, packet, dict(points=[100]*6, checked=["full"]), False)


def test_failures_are_incomplete_without_partial_packets(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="prompt"):
        review.prepare_packet(tmp_path / "missing.blend", "  ")
    monkeypatch.setattr(review, "mkdtemp", lambda **kwargs: str(tmp_path))
    packet, = review.prepare_packet(tmp_path / "missing.blend", "A bead")["packets"]
    assert "error" in packet and not (tmp_path / "001").exists()
    assert batch.read(tmp_path / "manifest.json")[0]["status"] == "unrendered"


def test_capture_keeps_numbered_depth_and_probes_aligned(tmp_path, monkeypatch):
    """Exercise the parent-side worker protocol without launching a renderer."""
    from io import StringIO
    from types import SimpleNamespace
    from PIL import Image

    setup = {"radius": 1, "center": [0, 0, 0], "unit_m": .001, "bounds": [1, 2, 3]}
    shared = review.shared
    monkeypatch.setattr(shared, "RENDER_SIZE", (40, 32))
    messages = []
    process = SimpleNamespace(stdin=StringIO())

    def receive(worker):
        if not worker.stdin.tell():
            return setup
        job = json.loads(worker.stdin.getvalue())
        messages.append(job)
        worker.stdin.seek(0)
        worker.stdin.truncate()
        Image.new("RGBA", (40, 32), "red").save(tmp_path / "image.png")
        if job["mode"] == "depth":
            np.save(tmp_path / "depth.npy", np.array([[len(messages)]]))
        return {"done": True}

    def write_packet(folder, orbit, draw, points, radius):
        for pose in orbit:
            draw(pose)
        for name, frame in shared.numbered_views(orbit).items():
            delta = points(name, frame)[0] - frame["position"]
            z = Rotation.from_quat(frame["quaternion"]).inv().apply(delta)[2]
            assert -z == pytest.approx(1 + (int(name) - 1) * shared.FRAMES_PER_VIEW)
        draw(orbit[0])
        (folder / "macro/A").mkdir(parents=True)
        return {"A": {"frames": [orbit[0]]}}

    monkeypatch.setattr(review, "receive", receive)
    monkeypatch.setattr(shared, "write_packet", write_packet)
    record = review.capture(process, tmp_path, tmp_path)
    assert record["source_extent_m"] == .003
    assert sum(job["mode"] == "depth" for job in messages) == 64
    assert messages[379]["samples"] == review.SAMPLES["motion"]
    assert [job["mode"] for job in messages[380:]] == [*review.PROBES, "raw", *review.PROBES]
    assert all(job["frame"] == record["frames"]["035"] for job in messages[380:384])
    assert (tmp_path / "macro/A/raw.png").exists()
