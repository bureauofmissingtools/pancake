"""Exercise the Responses tool loop without making API calls."""

import base64
import json
import os
from email.message import Message
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from types import SimpleNamespace

from PIL import Image
import pytest

from bokehforge.review.splat_models import isolation, native_job, studio_loop, studio_references
from bokehforge.review.splat_models.pipeline import BlenderPipeline
from bokehforge.review.splat_models.runtime import atomic_json, sha256
from bokehforge.review.splat_models.studio_session import deadline, studio
from bokehforge.review.splats import Splats


def test_lead_reviews_renders_and_recovers_with_a_helper(monkeypatch):
    actions = iter([
        ("python", {"code": "edit()"}), ("view", {"path": "proof.png"}),
        ("delegate", {"task": "critique"}), ("search_references", {"query": "beetle"}),
        ("submit", {}), ("report", {}), ("submit", {}), ("python", {"code": "fix()"}),
        ("submit", {}),
    ])
    requests = []

    def respond(**options):
        requests.append(options)
        name, args = next(actions)
        if name == "report":
            return SimpleNamespace(status="completed", output=[], output_text="adjust the claws")
        fields = dict(type="function_call", name=name, arguments=json.dumps(args), call_id=str(len(requests)))
        call = SimpleNamespace(**fields, model_dump=lambda **kw: fields)
        return SimpleNamespace(status="completed", usage=None, output=[call])

    edits = []
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n").decode()

    def exchange(name, **args):
        if name == "python":
            edits.append(args["code"])
            return {"text": "ok"}
        if name == "view":
            return {"image": png}
        assert name == "submit"
        return {"inventory": {"objects": 1}} if len(edits) == 2 else {"error": "broken mesh"}

    monkeypatch.setattr(studio_loop, "search", lambda query: "found " + query)
    client = SimpleNamespace(responses=SimpleNamespace(create=respond))
    reference = studio_loop.preview(png)[0]
    artist = studio_loop.Artist(client, exchange, dict(prompt="beetle", seed=21), reference, monotonic()+60)
    assert artist.run() == {"objects": 1}
    assert edits == ["edit()", "fix()"]
    assert artist.calls["submit"] == 2
    for options in requests:
        assert options["model"] == "gpt-6.3-astra" and options["reasoning"] == {"effort": "high"}
        assert not options["store"] and not options["parallel_tool_calls"]
        assert 0 < options["timeout"] <= 60
    assert requests[2]["input"][-1]["output"] == [reference]
    assert len(requests[3]["input"]) == 1
    assert not {"delegate", "submit"}.intersection(tool["name"] for tool in requests[3]["tools"])
    assert requests[4]["input"][-1]["output"] == "found beetle"
    assert "Unavailable tool" in requests[5]["input"][-1]["output"]
    assert requests[6]["input"][-1]["output"] == "adjust the claws"
    assert requests[7]["input"][-1]["output"] == "broken mesh"
    artist.end = monotonic()-1
    with pytest.raises(TimeoutError):
        artist.run()


def test_no_arbitrary_paths_or_urls(tmp_path):
    with pytest.raises(ValueError, match="reference host"):
        studio_references.thumbnail("https://upload.wikimedia.org@localhost/asset")
    with pytest.raises(ValueError, match="deliverables"):
        native_job.generate(None, tmp_path / "request.json",
                            {"job": {}, "artifacts": ["../other"]}, None, {})
    source = tmp_path / "source.blend"
    source.write_bytes(b"test")
    digest = sha256(source)
    atomic_json(tmp_path / "generation.json", {"blend_sha256": digest, "artifacts": {"build.py": "original"}})
    (tmp_path / "build.py").write_text("changed")
    with pytest.raises(ValueError, match="artifact changed"):
        native_job.publish(tmp_path, {"studio_digest": digest, "artifacts": ["build.py"]})


def test_reference_tool_returns_images_and_degrades_on_redirect(monkeypatch):
    requests = []
    photo = BytesIO()
    Image.new("RGB", (12, 8)).save(photo, "PNG")
    page = dict(index=1, title="Stag beetle", pageid=4, extract="Description",
                thumbnail={"source": "https://upload.wikimedia.org/test.png"})
    article = json.dumps({"query": {"pages": {"4": page}}}).encode()

    class Connection:
        def __init__(self, host, timeout):
            self.host = host

        def request(self, method, path, headers):
            assert method == "GET" and set(headers) == {"User-Agent"}
            requests.append((self.host, path))

        def getresponse(self):
            wiki = self.host == "en.wikipedia.org"
            reply = BytesIO(article if wiki else photo.getvalue())
            reply.headers = Message()
            reply.headers["Content-Type"] = "application/json" if wiki else "image/png"
            reply.status = 200 if len(requests) < 3 else 302
            return reply

        def close(self):
            pass

    monkeypatch.setattr(studio_references, "HTTPSConnection", Connection)
    text, image = studio_references.search("stag beetle")
    assert "Description" in text["text"] and image["image_url"].startswith("data:image/jpeg;base64,")
    assert "gsrsearch=stag+beetle" in requests[0][1]
    assert requests[1] == ("upload.wikimedia.org", "/test.png")
    assert "unavailable" in studio_references.search("redirect")
    assert len(requests) == 3


def test_failed_session_is_discarded_before_manual_retry(tmp_path, monkeypatch):
    failed, done = Event(), Event()
    attempts = []

    class Subscriber:
        def publish(self, name, snapshot):
            for job in snapshot()["jobs"]:
                if job["status"] == "failed":
                    failed.set()
                elif job["status"] == "completed":
                    done.set()

    def run(self, command, request, control, emit):
        attempts.append(request)
        assert list(request.parent.iterdir()) == [request]
        if len(attempts) == 1:
            (request.parent / ".studio-partial").mkdir()
            raise RuntimeError("interrupted export")
        source = request.parent / "source.blend"
        source.write_bytes(b"finished")
        job = json.loads(request.read_text())["job"]
        atomic_json(request.parent / "generation.json", dict(job, blend_sha256=sha256(source)))

    monkeypatch.setattr(BlenderPipeline, "generate", run)
    app = Splats(SimpleNamespace(root=tmp_path), Subscriber())
    try:
        job = app.start(dict(prompt="a seed", seed=4, asset_type="blender"))
        assert failed.wait(5) and len(attempts) == 1
        app.retry(job["id"])
        assert done.wait(5) and len(attempts) == 2
        assert not app._output(job).exists()
    finally:
        app.close()


BLENDER = os.environ.get("STACKROOM_TEST_BLENDER")


@pytest.mark.skipif(not BLENDER, reason="Requires Linux Blender and user systemd")
def test_persistent_scene_recovers_and_packed_map_survives_teardown(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "not-for-the-guest")
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    atomic_json(inputs / "job.json", dict(seed=7, prompt="test cube", artifacts=["build.py"]))
    with studio(BLENDER, inputs, tmp_path, ["source.blend", "build.py"], 90) as call, deadline(60):
        assert "Write the requested" in call("submit")["error"]
        assert "error" in call("view", path="/input/job.json")
        assert "error" in call("python", code="n = 5; raise ValueError()")
        assert call("python", code="print(n)")["text"].strip() == "5"
        result = call("python", code="""
import os, socket
assert not Path('/home').exists() and 'OPENAI_API_KEY' not in os.environ
assert Path.cwd() == Path('/work')
try:
    socket.socket()
except PermissionError:
    pass
else:
    raise AssertionError('network available')
Path('build.py').write_text('import bpy')
bpy.ops.mesh.primitive_cube_add(size=.01)
m = bpy.data.materials.new('Texture')
m.use_nodes = True
bpy.context.object.data.materials.append(m)
img = bpy.data.images.new('test', width=16, height=16)
img.filepath_raw = '/work/map.png'
img.file_format = 'PNG'
img.save()
m.node_tree.nodes.new('ShaderNodeTexImage').image = img
""")
        assert "error" not in result
        assert call("view", path="map.png")["image"]
        assert "error" not in call("checkpoint")
        assert "reopened" in call("python", code="import os; os._exit(73)")["error"]
        export = call("submit")
        assert "error" not in export, export.get("error")
        assert export["inventory"]["objects"] == 1
    assert (tmp_path / "build.py").read_text() == "import bpy"
    assert not (tmp_path / "map.png").exists()
    verify = tmp_path / "verify.py"
    verify.write_text("""
import bpy
from pathlib import Path
assert not Path('/work').exists()
bpy.ops.wm.open_mainfile(filepath='/input/source.blend', use_scripts=False)
assert bpy.data.images['test'].packed_file.size > 0
assert len(bpy.context.scene.objects) == 1
""")
    isolation.run(BLENDER, verify, {"source.blend": tmp_path / "source.blend"}, {}, timeout=30)


@pytest.mark.skipif(not BLENDER, reason="Requires Linux Blender and user systemd")
def test_aborted_export_discards_partial_file(tmp_path):
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    atomic_json(inputs / "job.json", dict(seed=9, prompt="test cube", artifacts=[]))
    with pytest.raises(SystemExit, match="time limit"), TemporaryDirectory(dir=tmp_path) as name:
        with studio(BLENDER, inputs, Path(name), ["source.blend"], 60) as call:
            result = call("python", code="""
import time
bpy.ops.mesh.primitive_cube_add(size=.01)
def block_save(*args):
    Path('/out/source.blend').write_bytes(b'partial')
    time.sleep(60)
bpy.app.handlers.save_pre.append(block_save)
""")
            assert "error" not in result
            with deadline(2):
                try:
                    call("submit")
                finally:
                    assert (Path(name) / "source.blend").read_bytes() == b"partial"
    assert not Path(name).exists()
