"""Blender grading contracts. These tests do not launch Blender or a selector."""

from fractions import Fraction
from functools import partial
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
submit = partial(batch.submit, scoring=review.SCORING)
advance = partial(batch.advance, scoring=review.SCORING)
NOTES = ["035 shows a continuous contour.", "A has a clear rim under both lights.",
         "B 0° retains fine grain.", "D +20° reflects the strip."]


def assessment(points, **kwargs):
    return dict(points=points, defects=NOTES, **kwargs)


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
                    macros={k: {"diagnostics": {"transitions": []}, "pairs": []} for k in "ABCD"},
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
    assert [Path(f).name for f in initial["standard"]] == [
        "sphere.png", "packet.png", "details.png", "sweeps.png", "optics.png"]
    draft = assessment([50, 35, 50, 85, 85, 50, 20, 75])
    reply = submit(tmp_path, 1, packet, draft, False)
    assert set(reply["required"]) == {*batch.DETAIL, *batch.MOTION, "probe:035",
                                       *(f"probe:{k}" for k in "ABCD")}
    assert len(reply["additional"]) == 4*2 + 4*2 + 5*4
    assert str(tmp_path / "001/macro/C/raw.png") in reply["additional"]
    assert str(tmp_path / "001/relit.png") in reply["additional"]
    draft["checked"] = reply["required"]
    assert submit(tmp_path, 1, packet, draft, False) == {"locked": 1}
    settings = dict(rubric=review.RUBRIC, packets=[packet], reuse_only=True, exhaustive=False)
    report = advance(tmp_path, settings)
    assert report["grades"] == [20]  # The whole-object ceiling binds even at maximum deduction.
    assert json.loads(Path(report["report"]).read_text())[0]["rubric"] == review.RUBRIC


def test_full_checks_actual_files(tmp_path, packet):
    (tmp_path / "001/macro/B/chart2.png").unlink()
    with pytest.raises(ValueError, match="Missing evidence"):
        submit(tmp_path, 1, packet, assessment([100]*8, checked=["full"]), False)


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
        Image.new("RGBA", job["frame"]["size"], "red").save(tmp_path / "image.png")
        if job["mode"] == "scout":
            np.save(tmp_path / "depth.npy", np.array([[len(messages)]]))
        return {"done": True}

    def select(folder, frames, points, radius):
        for name, frame in frames.items():
            delta = points(name, frame)[0] - frame["position"]
            z = Rotation.from_quat(frame["quaternion"]).inv().apply(delta)[2]
            assert -z == pytest.approx(int(name))
        return {"A": {"view": "005", "pixel": [1, 2], "magnification": 5}}

    monkeypatch.setattr(review, "receive", receive)
    monkeypatch.setattr(shared.macro_views, "select_regions", select)
    monkeypatch.setattr(shared.macro_views, "arc_frames", lambda frame, region: [frame]*49)
    record = review.capture(process, tmp_path, tmp_path)
    assert record["source_extent_m"] == .003
    assert sum(job["mode"] == "scout" for job in messages) == 64
    assert len(messages) == 64 + 3 + 49 + 1 + 8
    assert messages[-9]["samples"] == review.SAMPLES["motion"]
    assert [job["mode"] for job in messages[-8:]] == [*review.PROBES, *review.PROBES]
    assert all(job["frame"]["position"] == record["frames"]["035"]["position"] for job in messages[-8:-4])
    assert not (tmp_path / "macro/A/raw.png").exists()
    assert sorted(p.stem for p in (tmp_path / "views").glob("*.png")) == ["005", "035", "055"]


def test_trial_resumes_same_draw_forwards_only_subject_and_prepares_grading(tmp_path, monkeypatch):
    # Use a real subprocess with Stackroom's input/output contract. No API
    # calls, model downloads or real grading trials in this test.
    fake = tmp_path / "generator/setup.py"
    fake.parent.mkdir()
    fake.write_text("""
import hashlib, json, os, sys
from pathlib import Path
assert sys.argv[1] == '--store' and sys.argv[3] == '--generate'
request = json.loads(Path(sys.argv[4]).read_text())
assert request['openai_base_url'] == os.environ['OPENAI_BASE_URL'] == 'http://localhost:8317/v1'
assert os.environ['OPENAI_API_KEY'] == 'local'
job = request['job']
assert set(job) == {'asset_type', 'prompt', 'seed', 'extent_m'}
assert job['asset_type'] == 'blender'
if '--studio-only' in sys.argv:
    request['completed_steps'] = 2
    Path(sys.argv[4]).write_text(json.dumps(request))
    sys.exit()
assert request['completed_steps'] == 2
with Path('calls').open('a') as f:
    print(job['seed'], file=f)
print('STACKROOM_STAGE Test generation')
content = job['prompt'].encode()
Path('source.blend').write_bytes(content)
job['blend_sha256'] = hashlib.sha256(content).hexdigest()
Path('generation.json').write_text(json.dumps(job))
""")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://example.org/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-forward")
    monkeypatch.setattr(review, "GENERATOR", fake)
    monkeypatch.setattr(review, "data_root", lambda: tmp_path)
    renders = []

    def render(path, output):
        renders.append(path)
        if len(renders) == 4:
            raise KeyboardInterrupt
        record = dict(status="rendered", frames=batch.VIEWS, native_views=review.shared.NATIVE_VIEWS,
                      macros={k: {"diagnostics": {"transitions": []}, "pairs": []} for k in "ABCD"},
                      source_extent_m=.022, candidate=review.digest(path))
        for name in ["packet.png", "sphere.png", "details.png", "sweeps.png", "optics.png"]:
            target = output / "001" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"evidence")
        return record

    monkeypatch.setattr(review, "render", render)
    root = tmp_path / "run"
    with pytest.raises(KeyboardInterrupt):
        review.run_trial(root)
    receipt = batch.read(root / "trial-01/draw.json")
    fake.write_text(fake.read_text() + "\n")
    with pytest.raises(ValueError, match="already frozen"):
        review.run_trial(root)
    fake.write_text(fake.read_text()[:-1])
    result = review.run_trial(root)
    assert not result["incomplete"] and result["count"] == 10
    assert len(renders) == 11 and renders[3] == renders[4]
    handoff = batch.read(Path(result["review"]))
    directory = Path(result["directory"])
    config = batch.read(directory / "batch.json")
    assert len(handoff["packets"]) == 10
    assert all(s not in json.dumps(handoff) for s in ("trial-01", "archetype", '"seed"', "revision"))
    for i, (case, item) in enumerate(zip(receipt["cases"], handoff["packets"], strict=True), 1):
        job = root / "trial-01" / f"{i:03d}"
        assert (job / "calls").read_text().splitlines() == [str(case["seed"])]
        assert (job / "source.blend").read_text() == item["prompt"] == case["prompt"]
        assert item["position"] == i
        assert item["packet"] == result["packets"][i-1]
        assert all(Path(name).exists() for name in item["standard"])
        assert submit(directory, i, config["packets"][i-1], assessment([50]*6 + [10, 50]), False) == {"locked": i}
    assert advance(directory, config)["grades"] == [10]*10


def test_trial_keeps_failures_and_moves_to_next_draw(tmp_path, monkeypatch):
    monkeypatch.setattr(review, "data_root", lambda: tmp_path)
    seen = []

    def failed(folder, prompt, seed, **kwargs):
        seen.append(prompt)
        raise RuntimeError("private failure details")

    monkeypatch.setattr(review, "generate", failed)
    for _ in range(2):
        summary = review.run_trial(tmp_path)
        assert summary["incomplete"] == list(range(1, 11))
        assert summary["packets"] == [None]*10
        root = Path(summary["directory"])
        assert "private failure details" not in Path(summary["review"]).read_text()
        assert advance(root, batch.read(root / "batch.json"))["grades"] == [-1]*10
    assert len(set(seen)) == 20


def test_mismatched_receipt_cannot_be_reviewed(tmp_path):
    (tmp_path / "source.blend").write_bytes(b"changed")
    batch.publish(tmp_path / "generation.json", dict(prompt="A pear", extent_m=.025, seed=42, blend_sha256="0"*64))
    with pytest.raises(ValueError, match="receipt"):
        review.generate(tmp_path, "A pear", 42)


def test_no_args_starts_trial_and_prints_handoff(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(review, "DEFAULT_RUN", tmp_path)
    monkeypatch.setattr(review.sys, "argv", ["review.py"])
    monkeypatch.setattr(review, "run_trial", lambda root: dict(review=str(root / "review.json"), incomplete=[]))
    review.main()
    assert json.loads(capsys.readouterr().out)["review"] == str(tmp_path / "review.json")


def test_lazy_bundle_is_sticky_cached_and_private(tmp_path, packet, monkeypatch):
    requested = []

    def render(folder, wanted, destination):
        requested.append(set(wanted))
        for name in wanted:
            path = destination / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(b"native")

    monkeypatch.setattr(review, "materialize", render)
    pending = assessment([50]*8, escalate=["061", "062", "detail:A"])
    result = submit(tmp_path, 1, packet, pending, False, ensure=review.ensure)
    assert requested == [{"views/061.png", "views/062.png"}]
    assert not (tmp_path / "locked-1.json").exists()
    repeated = submit(tmp_path, 1, packet, assessment([35]*8), False, ensure=review.ensure)
    assert result == repeated and len(requested) == 1
    assert submit(tmp_path, 1, packet, assessment([35]*8, checked=result["required"]), False) == {"locked": 1}
    private = tmp_path / "anonymous"
    path = review.render_view(tmp_path / "001", "053", private)
    assert path.is_relative_to(private) and path.read_bytes() == b"native"
    assert not (tmp_path / "001/views/053.png").exists()


def test_transition_pairs_and_high_anchor_motion_are_separate(tmp_path, packet):
    packet["diagnostics"]["B"]["transitions"] = [3, 4]
    assert batch.required(packet, None, False) == {"transition:B"}
    indices = review.motion_indices({"diagnostics": packet["diagnostics"]["B"]})
    assert {0, 3, 4, 5, 48} <= set(indices)
    assert len(set(indices)) == len(indices)
    draft = assessment([50, 50, 50, 50, 85, 50, 65, 65], checked=["transition:B"])
    reply = submit(tmp_path, 1, packet, draft, False)
    assert set(batch.MOTION) <= set(reply["required"])


def test_batch_cannot_advance_while_another_position_is_rendering(tmp_path):
    with pytest.raises(ValueError, match="Wait for all packets"):
        advance(tmp_path, {"packets": [], "preparing": True})


def test_tampered_asset_cannot_supply_lazy_evidence(tmp_path, packet):
    folder = tmp_path / "001"
    asset = tmp_path / "object.blend"
    asset.write_bytes(b"replacement")
    manifest = tmp_path / "manifest.json"
    record, = batch.read(manifest)
    batch.publish(manifest, [dict(record, input=str(asset))])
    with pytest.raises(ValueError, match="source or renderer changed"):
        review.ensure(packet, {"042"})
    assert not (folder / "views/042.png").exists()


def test_submit_next_waits_for_publication_and_skips_failed_positions(tmp_path, packet):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    ready = Event()

    def read_next():
        ready.set()
        return review.next_inspection(tmp_path, 2)

    config = dict(rubric=review.RUBRIC, packets=[packet, {"error": "private failure"}],
                  preparing=True, exhaustive=False)
    batch.publish(tmp_path / "batch.json", config)
    with ThreadPoolExecutor(1) as executor:
        with review.shared.exclusive(tmp_path / "ready-3.lock"):
            response = executor.submit(read_next)
            assert ready.wait(5)
            config["packets"].append(dict(packet, prompt="Third subject"))
            config["preparing"] = False
            batch.publish(tmp_path / "batch.json", config)
        result = response.result(timeout=5)
    assert result["position"] == 3 and result["prompt"] == "Third subject"
    assert "private failure" not in json.dumps(result)
    assert review.next_inspection(tmp_path, 4) is None


def test_submit_cli_returns_only_next_inspection(tmp_path, packet, monkeypatch, capsys):
    from io import StringIO

    config = dict(rubric=review.RUBRIC, packets=[packet, dict(packet, prompt="A sphere")],
                  preparing=False, exhaustive=False)
    batch.publish(tmp_path / "batch.json", config)
    monkeypatch.setattr(review.sys, "argv", ["review.py", "submit", "--next", str(tmp_path), "1"])
    monkeypatch.setattr(review.sys, "stdin", StringIO(json.dumps(assessment([50]*8))))
    batch.main(review)
    result = json.loads(capsys.readouterr().out)
    assert result["locked"] == 1
    assert result["next"]["position"] == 2 and result["next"]["prompt"] == "A sphere"
    assert packet["prompt"] not in json.dumps(result)


@pytest.mark.parametrize("old", ["v2", "v3"])
def test_surface_rubric_matches_instructions_and_rejects_prior_versions(tmp_path, old):
    instructions = Path(__file__).resolve().parents[3] / "bokehforge/docs/research/synth-blender-asset-grading.md"
    assert f"Rubric version `{review.RUBRIC}`" in instructions.read_text()
    batch.publish(tmp_path / "batch.json", dict(rubric=f"synth-blender-asset-realism-{old}", packets=[]))
    with pytest.raises(ValueError, match="Mismatched review protocol"):
        review.next_inspection(tmp_path, 1)


def scores(**changes):
    return {**dict.fromkeys(review.CRITERIA, 100), **changes}


@pytest.mark.parametrize("changes, maximum", [
    (dict(photographic_plausibility=20), 20),  # Lifeless cast of soft fruit
    (dict(material_identity=35), 35),           # Lacquer where fibrous wood is exposed
    (dict(photographic_plausibility=50, material_identity=65), 50),
    (dict(geometry=20), 35),
    (dict(faithfulness=0), 0),
    ({}, 100),  # Pristine machined, polished or molded products remain eligible.
])
def test_high_local_scores_cannot_rescue_a_replica(changes, maximum):
    points = scores(**changes)
    low, high = review.shared.grade_bounds(points, full_inspection=True, scoring=review.SCORING)
    assert 0 <= low <= high == maximum
    assert review.technical_score(points) == review.technical_score({**points, "faithfulness": 10})


def test_exact_bounds_and_monotonic_grades():
    for key in review.CRITERIA:
        previous = (0, 0)
        for anchor in review.shared.ANCHORS:
            points = scores(**{key: anchor})
            bounds = review.shared.grade_bounds(points, full_inspection=True, scoring=review.SCORING)
            assert all(a <= b for a, b in zip(previous, bounds, strict=True))
            previous = bounds
            technical = review.technical_score(points)
            ceiling = review.grade_ceiling(points, True)
            assert review.blind_deduction(technical, 10, 1) == 0
            assert review.blind_deduction(technical, 100, 1) == technical / 2
            for p, rank in [(0, 10), (10, 1), (40, Fraction(3, 2)), (90, 1), (100, 1)]:
                deduction = review.blind_deduction(technical, p, rank)
                assert bounds[0] <= review.shared.rounded_grade(technical, deduction, ceiling) <= bounds[1]


def test_v4_rejects_missing_judgments_and_notes(tmp_path, packet):
    for invalid in ([100]*6, [100]*9, scores(material_identity=True),
                    scores(photographic_plausibility=84), scores(extra=100)):
        with pytest.raises(ValueError):
            submit(tmp_path, 1, packet, assessment(invalid), False)
    with pytest.raises(ValueError, match="observations"):
        submit(tmp_path, 1, packet, dict(points=[100]*8, defects=NOTES[:3]), False)
    with pytest.raises(ValueError, match="Mismatched"):
        batch.submit(tmp_path, 1, packet, {"points": [100]*6}, False)
    assert not (tmp_path / "locked-1.json").exists()


@pytest.mark.parametrize("weights, rank, grade", [
    ([10]*10, 5.5, 100), ([40, 40, 20] + [0]*7, 1.5, 89), ([100] + [0]*9, 1, 50),
])
def test_v4_cli_reuses_single_blind_ranking(tmp_path, packet, monkeypatch, capsys, weights, rank, grade):
    from io import StringIO

    shared = review.shared
    monkeypatch.setattr(shared, "blind_root", lambda: tmp_path / "private")
    private = shared.trial_dir("a"*64)
    private.mkdir(parents=True)
    batch.publish(private / "key.json", dict(zip(shared.LINEUP_IDS, [None, *range(9)], strict=True)))
    batch.publish(private / "ranking.json", list(zip(shared.LINEUP_IDS, weights, strict=True)))
    batch.publish(tmp_path / "batch.json", dict(rubric=review.RUBRIC, packets=[packet],
                                                reuse_only=True, exhaustive=False))
    monkeypatch.setattr(review.sys, "argv", ["review.py", "submit", str(tmp_path), "1"])
    monkeypatch.setattr(review.sys, "stdin", StringIO(json.dumps(assessment([100]*8, checked=["full"]))))
    batch.main(review)
    assert json.loads(capsys.readouterr().out) == {"locked": 1}
    locked = batch.read(tmp_path / "locked-1.json")
    assert locked["bounds"] == [50, 100] and locked["technical_fraction"] == "100"
    monkeypatch.setattr(review.sys, "argv", ["review.py", "advance", str(tmp_path)])
    batch.main(review)
    assert json.loads(capsys.readouterr().out)["grades"] == [grade]
    result, = batch.read(tmp_path / "results.json")
    assert result["rank"] == rank and result["blind"] == "validated"
    assert result["points"] == scores() and result["rubric"] == review.RUBRIC


def test_technical_weights_and_full_inspection_threshold(tmp_path, packet):
    # Use the eight anchors in the submission example from the rubric.
    points = scores(photographic_plausibility=35, material_identity=20, construction=75,
                    geometry=65, macro_detail=50, optical_behavior=50)
    assert review.technical_score(points) == Fraction(149, 4)
    assert review.grade_ceiling(points, True) == 20
    assert review.shared.grade_bounds(points, scoring=review.SCORING) == (19, 20)
    # Fidelity does not suppress full inspection of a highly realistic wrong object.
    realistic = scores(faithfulness=20, material_identity=75)
    assert review.technical_score(realistic) == Fraction(375, 4)
    response = submit(tmp_path, 1, packet, assessment(realistic), False)
    assert response["required"] == ["full"]


def test_reject_unversioned_checkpoint_before_resuming(tmp_path):
    batch.publish(tmp_path / "packet.json", {"packet": "old.png"})
    with pytest.raises(ValueError, match="Mismatched"):
        review.trial_case(tmp_path, tmp_path / "output", {}, None)
