"""Contracts for Stackroom's native geometry compiler. No network or subject references."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from bokehforge.review.splat_models import assembly
from bokehforge.review.splat_models.runtime import ModelRuntime, atomic_json, sha256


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


def test_compiler_recovers_without_sending_credentials_or_job_paths(tmp_path, monkeypatch):
    request = tmp_path / "request.json"
    job = dict(seed=42, prompt="A geometric surface", extent_m=.025)
    payload = dict(job=job)
    atomic_json(request, payload)
    plan = tmp_path / "plan.json"
    parts = tmp_path / "parts.json"
    api_env = {"OPENAI_API_KEY": "test-only", "OPENAI_BASE_URL": "http://localhost:8317/v1"}
    calls = []

    def run(command, *, env, **kw):
        calls.append(command[0])
        if command[0] == "client":
            assert env == api_env
            atomic_json(plan, dict(**job, model="test", code="draft"))
        else:
            assert command[0] == "isolated" and env == {} and kw["cwd"] == tmp_path
            if not (tmp_path / "correction.txt").exists():
                return SimpleNamespace(returncode=1, stdout="Invalid index")
            atomic_json(parts, geometry())
            return SimpleNamespace(returncode=0)

    monkeypatch.setattr(assembly.subprocess, "run", run)
    runtime = SimpleNamespace(client_python="client")
    assembly.construct(request, payload, runtime, "isolated", api_env)
    assert calls == ["client", "isolated", "client", "isolated"]
    atomic_json(tmp_path / "edits.json", {"response": "[]"})
    assembly.inspect_geometry(request, payload, runtime, "isolated", api_env, "unexpected")
    assert json.loads(request.read_text())["completed_steps"] == 2
    assert "Invalid index" in (tmp_path / "correction.txt").read_text()
    assert payload["construction"] == sha256(plan)
    assert payload["parts_sha256"] == sha256(parts)
    parts.write_text("{}")
    with pytest.raises(ValueError, match="changed"):
        assembly.pack(tmp_path, payload, "unexpected")
    atomic_json(plan, dict(**job, code="wrong job") | {"seed": 41})
    with pytest.raises(ValueError, match="mismatch"):
        assembly.construct(request, payload, runtime, "isolated", api_env)
    assert len(calls) == 4


def test_pack_recovery_does_not_need_temporary_arrays(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Rebuilt an already delivered file")

    monkeypatch.setattr(assembly.subprocess, "run", unexpected)
    source = tmp_path / "source.blend"
    source.write_bytes(b"successful export")
    atomic_json(tmp_path / "generation.json", dict(blend_sha256=sha256(source), plan_sha256="plan"))
    assembly.pack(tmp_path, {"construction": "plan"}, "unexpected")


@pytest.mark.skipif(not os.environ.get("STACKROOM_TEST_BLENDER"), reason="Requires Blender and compiler runtime")
def test_live_parametric_collection(tmp_path):
    import subprocess

    from bokehforge.data._config import data_root
    from bokehforge.review.cycles import CyclesWorker, file_revision

    executable = os.environ["STACKROOM_TEST_BLENDER"]
    runtime = ModelRuntime(data_root() / ".bokehforge/splats")
    python = runtime.client.parent / assembly.PACKAGE.replace("==", "-") / "bin/python"
    if not python.exists():
        pytest.skip("Generate a Blender object first to install QuickJS")
    job = dict(seed=73, prompt="Test primitives", extent_m=.01)
    payload = dict(job=job)
    request = tmp_path / "request.json"
    atomic_json(request, payload)
    code = """
    if (typeof process !== "undefined" || typeof require !== "undefined" ||
        typeof Date !== "undefined" || typeof fetch !== "undefined") throw Error("Host access");
    const m=mat("Optical", "#ddddff",.1,{transmission:1,absorb:"#fefefe",scatter:.01});
    revolve(m,[[4,0],[5,0],[5,2],[4,2]],64,[0,0,0],[0,0,1],true);
    const f=mat("Relief","#bc9060",.4,{film:320,grain:[.01,.03,.1],bump:.002,polish:.1,tint:"#edcbba"});
    strand(f,[[4,0,2],[4,0,3],[4,rand(),4]], [.03,.02,.001]);
    oval(f,[0,0,1],[.6,.6,.6]);
    medium("Field","#555555",[-2,-2,0],[2,2,4],.7,
           (x,y,z)=>Math.exp(-x*x-y*y-(z-2)**2),32);
    oval(mat("Glow","#668877",.3,{emission:"#22aaaa",strength:3}),[2,0,3],[.2,.2,.2]);
    tube(f,[[0,0,1],[4,0,1]],.1);
    """
    atomic_json(tmp_path / "plan.json", dict(**job, code=code, model="test"))
    assembly.construct(request, payload, runtime, python, {})
    subprocess.run([executable, "--background", "--factory-startup", "--disable-autoexec",
                    "--python-exit-code", "1", "--python", str(Path(assembly.__file__).with_name("pack.py")),
                    "--", str(tmp_path), "--proof"], check=True)
    assert all((tmp_path / f"proof-{i}.png").exists() for i in range(4))
    atomic_json(tmp_path / "edits.json", {"response": '[[".4,{film", ".5,{film"]]'})
    assembly.inspect_geometry(request, payload, runtime, python, {}, executable)
    assert payload["checked"] and payload["revised"]
    assembly.pack(tmp_path, payload, executable)
    source = tmp_path / "source.blend"
    receipt = json.loads((tmp_path / "generation.json").read_text())
    assert receipt["strands"] == 1 and receipt["materials"] == 4
    assert receipt["dimensions_m"] == pytest.approx([.01, .01, .004])
    assert sha256(source) == receipt["blend_sha256"]
    worker = CyclesWorker(source, file_revision(source.stat()), tmp_path)
    try:
        assert worker.read()["radius"] > .004
        worker.send("render", frame=dict(width=160, height=160, kind="still", fov=40,
                                         quaternion=[0, 0, 0, 1], position=[0, 0, .022], clip=[.0001, .1]))
        assert len(set(worker.read())) > 30
    finally:
        worker.close()
    subprocess.run([executable, "-b", "--factory-startup", "--disable-autoexec",
                    "--python-exit-code", "1", "--python-expr", """
import bpy
with bpy.data.libraries.load(%r, link=False) as (src, dest):
    assert len(src.collections) == len(src.scenes) == 1
    assert not src.texts and not src.lights and not src.cameras
    dest.collections = src.collections
collection, = dest.collections
bpy.context.scene.collection.children.link(collection)
assert {o.type for o in collection.objects} == {"MESH", "CURVES"}
assert all(o.library is None and not o.hide_render for o in collection.objects)
assert any(img.packed_files for img in bpy.data.images)
assert bpy.data.materials["Glow"].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value == 3
""" % str(source)], check=True)
