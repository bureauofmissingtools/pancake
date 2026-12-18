#!/usr/bin/env -S uv run --project bokehforge --frozen python
"""Fixed, unscored comparison jobs using Stackroom. No evaluation receipt or review packet."""

from concurrent.futures import ThreadPoolExecutor
import argparse
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = {
    "thread": ("A frayed teal cotton cord tied in a compact overhand knot, 32 mm across", 4673),
    "shell": ("A single dark bronze violet ground beetle with fine gold ridges on its elytra, 22 mm long", 1729),
    "crumb": ("A torn wedge of dark rye bread with a flour-dusted blistered crust and irregular open crumb, 45 mm wide", 2243),
    "optics": ("A clear square glass perfume stopper with a ribbed cobalt knob and a frosted taper", 3359),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("cases", nargs="*")
    args = parser.parse_args()
    if not args.name.replace("-", "").isalnum() or set(args.cases) - CASES.keys():
        parser.error("Provide a run label followed by optional shell, crumb or optics")
    pool = json.loads((HERE / "prompt-pool.json").read_text())
    if any(prompt in group for prompt, _ in CASES.values() for group in pool.values()):
        raise ValueError("Development subject leaked into the evaluation pool")
    spec = importlib.util.spec_from_file_location("blender_review", HERE / "review.py")
    engine = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    root = HERE.parents[2] / "artifacts" / "studio" / args.name
    root.mkdir(exist_ok=True, parents=True)
    revision = engine.generator_revision()
    receipt = root / "digest"
    if receipt.exists() and receipt.read_text() != revision:
        raise ValueError("Different revision. Use a new run label.")
    receipt.write_text(revision)

    def build(name):
        folder = root / name
        folder.mkdir(exist_ok=True)
        engine.generate(folder, *CASES[name])
        report = json.loads((folder / "generation.json").read_text())
        print(name, {k: report.get(k) for k in ("polygons", "materials", "mapped_materials",
                                              "displaced_vertices", "strands", "dimensions_m")})

    with ThreadPoolExecutor(3) as jobs:
        list(jobs.map(build, args.cases or CASES))


if __name__ == "__main__":
    main()
