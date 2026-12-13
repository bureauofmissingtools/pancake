"""Package the compute worker without module imports or document dependencies."""

import re
import sys
from pathlib import Path


def initialize(source):
    """Call the engine constructors once before wasm-bindgen starts either binding."""
    start = "wasm.__wbindgen_start();"
    if source.count(start) != 1:
        raise ValueError("The generated engine initializer must contain exactly one start call.")
    return source.replace(start, "wasm.__wasm_call_ctors();\n    " + start)


def build_worker(site, distribution):
    """Keep the classic worker self-contained even when module workers cannot load."""
    engine = distribution / "engine.js"
    engine.write_text(initialize(engine.read_text(encoding="utf-8")), encoding="utf-8")
    worker = distribution / "worker.js"
    parts = ['"use strict";', initialize(worker.read_text(encoding="utf-8"))]
    for name in ("startup-wasm.js", "decode-queue.js"):
        helper = (site / name).read_text(encoding="utf-8")
        # Both helpers are single exported functions, also imported directly in tests or the UI.
        parts.append(re.sub(r"^export (?=(?:async )?function )", "", helper, flags=re.MULTILINE))
    parts.append((site / "worker.js").read_text(encoding="utf-8"))
    worker.write_text("\n".join(parts), encoding="utf-8")


if __name__ == "__main__":
    source = Path(__file__).resolve().parent.parent / "crates" / "pancake-web" / "site"
    build_worker(source, Path(sys.argv[1]))
