"""Contracts for Stackroom's native geometry compiler. No network or subject references."""

import json
import os
from pathlib import Path

import pytest

from bokehforge.review.splat_models import assembly
from bokehforge.review.splat_models.runtime import atomic_json, sha256


def geometry():
    return dict(materials=[dict(name="A", color="#aaccee", roughness=.1)],
                parts=[[0, [[0, 0, 0], [1, 1, 0], [0, 1, 0]], [[0, 1, 2]], True]],
                hairs=[[0, [[0, 0, 0], [1, 1, 1]], [.02, .01]]])


@pytest.mark.parametrize("corrupt", [
    lambda g: g["parts"][0][1][0].__setitem__(2, None),
    lambda g: g["parts"][0][2][0].__setitem__(2, 3),
    lambda g: g["parts"][0].__setitem__(0, -1),
    lambda g: g["hairs"][0][2].pop(),
    lambda g: g["materials"][0].update(roughness=float("nan")),
    lambda g: g["materials"][0].update(grain=[1, 2]),
    lambda g: g["materials"][0].update(color="#gg0000"),
])
def test_unsafe_geometry_never_reaches_blender(corrupt):
    g = geometry()
    assembly.validate(g)
    corrupt(g)
    with pytest.raises(ValueError):
        assembly.validate(g)


def test_pack_recovery_does_not_need_temporary_arrays(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Rebuilt an already delivered file")

    monkeypatch.setattr(assembly.subprocess, "run", unexpected)
    source = tmp_path / "source.blend"
    source.write_bytes(b"successful export")
    atomic_json(tmp_path / "generation.json", dict(blend_sha256=sha256(source), plan_sha256="plan"))
    assembly.pack(tmp_path, {"construction": "plan"}, "unexpected")


def test_publication_checks_hash_before_releasing_asset(tmp_path):
    from bokehforge.review.splat_models import native_job

    (tmp_path / "polished.blend").write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        native_job.publish(tmp_path, {"studio_digest": "expected"})
    assert not (tmp_path / "source.blend").exists()


def test_reject_unbundled_runtime_and_cross_job_input(tmp_path):
    from bokehforge.review.splat_models import native_job, isolation

    binary = tmp_path / "blender"
    binary.touch()
    with pytest.raises(RuntimeError, match="standalone"):
        isolation.runtime_files(binary)
    atomic_json(tmp_path / "studio-job.json", dict(prompt="different"))
    with pytest.raises(ValueError, match="mismatch"):
        native_job.generate(None, tmp_path / "request.json", {"job": {}}, binary, {})


def test_flat_registration_neutral():
    from bokehforge.review.splat_models.registration import align
    import numpy as np

    a = np.full((128,128,3), 150, np.uint8)
    fields, confidence = align(a,a)
    assert np.max(abs(fields.astype(float) - 128)) <= 1
    assert confidence > .99


@pytest.mark.skipif(not os.environ.get("STACKROOM_TEST_BLENDER"), reason="Requires live Blender")
def test_isolated_blender_job(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from PIL import Image
    from bokehforge.review.splat_models import native_job, isolation
    from bokehforge.review.cycles import CyclesWorker, file_revision

    executable = os.environ["STACKROOM_TEST_BLENDER"]
    job = dict(seed=73, prompt="Test geometry", extent_m=.02)
    payload = dict(job=job)
    request = tmp_path / "request.json"
    atomic_json(request, payload)
    atomic_json(tmp_path / "studio-job.json", job)  # Interrupted fixed-pass job.
    (tmp_path / "secret").write_text("private")
    monkeypatch.setenv("OPENAI_API_KEY", "never-in-blender")
    code = f"""
import os, socket, bpy, bmesh, numpy
from pathlib import Path
assert not Path({str(tmp_path / 'secret')!r}).exists()
assert not Path('/home').exists() and not Path('/dev/nvidia0').exists()
assert not any(k.startswith('OPENAI') for k in os.environ)
try:
    socket.socket()
except PermissionError:
    pass
else:
    raise AssertionError('network available')
bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=.01, location=(.08,0,-.2))
m=bpy.data.materials.new("Test finish")
m["relief_mm"]=.005
bpy.context.object.data.materials.append(m)
"""
    for step, body in [("build", code), ("polish", "import bpy; bpy.data.objects[0].name = 'Rechecked'"), ("revise", "import bpy\nnext(iter(bpy.context.scene.objects)).scale.z=.75")]:
        atomic_json(tmp_path / f"{step}.json", dict(**job, code=body))
    Image.new("RGB", (128,128)).save(tmp_path / "studio.png")
    Image.effect_noise((256,256), 15).convert("RGB").save(tmp_path / "paint.png")
    native_job.generate(SimpleNamespace(), request, payload, executable, {})
    native_job.publish(tmp_path, payload)
    native_job.publish(tmp_path, payload)
    source = tmp_path / "source.blend"
    receipt = json.loads((tmp_path / "generation.json").read_text())
    assert receipt["dimensions_m"] == pytest.approx([.02,.02,.015], abs=.0001)
    draft = json.loads((tmp_path / "draft-inventory.json").read_text())
    assert draft["center_m"] == pytest.approx([.08,0,-.2], abs=1e-6)
    assert receipt["center_m"] == pytest.approx([0,0,.0075], abs=.0001)
    assert receipt["names"] == ["Rechecked"]
    assert receipt["mapped_materials"] == 1
    assert receipt["displaced_vertices"] > 0
    assert sha256(source) == receipt["blend_sha256"]
    worker = CyclesWorker(source, file_revision(source.stat()), tmp_path)
    try:
        assert worker.read()["radius"] > .004
        worker.send("render", frame=dict(width=160, height=160, kind="still", fov=40,
                                         quaternion=[0, 0, 0, 1], position=[0, 0, .07], clip=[.0001,.1]))
        assert len(set(worker.read())) > 30
    finally:
        worker.close()
    check = tmp_path / "check.py"
    check.write_text("""
import bpy
with bpy.data.libraries.load('/input/test.blend', link=False) as (src, dest):
    assert len(src.collections) == len(src.scenes) == 1
    assert not src.texts and not src.lights and not src.cameras
    dest.collections = src.collections
collection, = dest.collections
assert all(o.library is None and not o.hide_render for o in collection.objects)
assert any(img.packed_files for img in bpy.data.images)
assert all("StudioDetail"+str(i) in collection.objects[0].data.uv_layers for i in range(4))
""")
    isolation.run(executable, check, {"test.blend": source}, {})
