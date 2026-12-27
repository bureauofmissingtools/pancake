"""Job entry point in the isolated Images/Responses SDK environment."""

import asyncio
import json
from pathlib import Path
import signal
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from openai import AsyncOpenAI, OpenAI, OpenAIError

from runtime import atomic_json, sha256, stage
from studio_agent import image, request
from studio_loop import Artist, BUDGET, MODEL, EFFORT
from studio_session import deadline, studio


async def generate(folder, executable):
    settings = json.loads((folder / "request.json").read_text())
    job = dict(settings["job"], artifacts=settings.get("artifacts", []))
    start = monotonic()
    with TemporaryDirectory(dir=folder, prefix=".studio-") as directory:
        root = Path(directory)
        inputs, out = root / "inputs", root / "out"
        inputs.mkdir()
        out.mkdir()
        atomic_json(inputs / "job.json", job)
        photo = inputs / "studio.png"
        stage("Opening a private Blender studio")
        with studio(executable, inputs, out, ["source.blend", *job["artifacts"]], BUDGET + 10) as exchange:
            with deadline(BUDGET - (monotonic() - start)):
                stage("Generating the studio reference sheet")
                with OpenAI(max_retries=2, timeout=1200) as images:
                    request(images, folder, "observe", photo)
                stage("Designing the asset with GPT-6.3 Astra")
                async with AsyncOpenAI(max_retries=2, timeout=1200) as client:
                    artist = Artist(client, exchange, job, image(photo), start + BUDGET)
                    inventory = await artist.run()
        # No guest is running when we hash or promote staged files.
        source = out / "source.blend"
        if (not isinstance(inventory, dict) or not inventory.get("objects")
                or not source.stat().st_size or source.stat().st_size > 384 * 1024**2):
            raise ValueError("Blender did not deliver a checked scene")
        artifacts = {}
        for name in job["artifacts"]:
            path = out / name
            if not 0 < path.stat().st_size <= 8 * 1024**2:
                raise ValueError("Missing or oversized studio artifact")
            artifacts[name] = sha256(path)
        report = {k: inventory[k] for k in ("dimensions_m", "center_m", "objects", "vertices",
                                           "polygons", "strands", "materials", "names", "finishes")}
        report.update(job, method="autonomous-studio-1", model="Text-to-Blender", planner=MODEL,
                      reasoning_effort=EFFORT, checked=True, label=" ".join(job["prompt"].split())[:140],
                      source_photo_sha256=sha256(photo), blend_sha256=sha256(source), artifacts=artifacts,
                      turns=artist.turns, tools=dict(artist.calls), elapsed_seconds=round(monotonic()-start, 2))
        atomic_json(out / "generation.json", report)
        for name in [*artifacts, "source.blend", "generation.json"]:
            (out / name).replace(folder / name)


def stop(*_):
    raise SystemExit("Studio cancelled")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    try:
        asyncio.run(generate(Path.cwd(), sys.argv[1]))
    except OpenAIError as exc:
        raise SystemExit(f"Studio API failed ({getattr(exc, 'status_code', None) or type(exc).__name__})") from None
