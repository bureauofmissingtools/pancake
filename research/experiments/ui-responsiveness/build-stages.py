"""Link stages.rs to the locked release build without modifying the Rust workspace."""

import json
import subprocess
from argparse import ArgumentParser
from pathlib import Path

source = Path(__file__).with_name("stages.rs")
parser = ArgumentParser(description=__doc__)
parser.add_argument("output", type=Path)
parser.add_argument("--baseline", action="store_true")
args = parser.parse_args()
messages = subprocess.check_output(
    [
        "cargo",
        "build",
        "--release",
        "--locked",
        "-p",
        "pancake-gui",
        "--message-format=json",
    ]
)
libraries = [
    Path(name)
    for line in messages.splitlines()
    for name in json.loads(line).get("filenames", [])
    if name.endswith((".rlib", ".so"))
]
(core,) = [
    lib
    for lib in libraries
    if lib.name.startswith("libpancake-") and lib.suffix == ".rlib"
]
subprocess.run(
    [
        "rustc",
        "--edition=2024",
        "-Copt-level=3",
        "-Coverflow-checks=yes",
        "-Clto=thin",
        "--extern",
        f"pancake={core}",
        *(
            f"-Ldependency={directory}"
            for directory in sorted({lib.parent for lib in libraries})
        ),
        *(["--cfg", "audit_baseline"] if args.baseline else []),
        source,
        "-o",
        args.output,
    ],
    check=True,
)
