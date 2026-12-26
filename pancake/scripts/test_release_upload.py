"""Exercise the upload barriers using a local substitute for curl."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.script = Path(__file__).with_name("upload_updates.sh").resolve()
        self.files = ["pool/a", "pool/b", "pancake.asc",
                      "dists/stable/main/binary-amd64/by-hash/SHA256/hash",
                      "dists/stable/main/binary-amd64/Packages", "dists/stable/Release",
                      "dists/stable/InRelease", "updates/stable.json"]
        for name in self.files:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        curl = self.root / "curl"
        curl.write_text("""#!/usr/bin/env bash
set -eu
cat >/dev/null
if [[ $* == *tokens/verify* ]]; then
    echo '{"result":{"status":"active","id":"fixture"}}'
    exit
fi
file=${!#}
file=${file#*/pancake-native-updates/}
if [[ $file == "$FAIL" ]]; then exit 22; fi
if [[ $file == pool/a ]]; then
    # A FIFO synchronizes the two workers without waiting on the network.
    cat ready >/dev/null
elif [[ $file == pool/b ]]; then
    echo b > ready
fi
echo "$file" >> completed
""")
        curl.chmod(0o755)
        os.mkfifo(self.root / "ready")
        (self.root / "completed").touch()
        # The fixture has no need to hash the synthetic token or packages.
        checksum = self.root / "sha256sum"
        checksum.write_text('#!/bin/sh\nif [ $# = 0 ]; then cat >/dev/null; fi\necho fixture\n')
        checksum.chmod(0o755)

    def run_upload(self, fail=""):
        result = subprocess.run(["bash", self.script, self.root], capture_output=True, timeout=10,
                                env={**os.environ, "PATH": f"{self.root}:{os.environ['PATH']}",
                                     "CLOUDFLARE_API_TOKEN": "fixture", "ACCOUNT_ID": "fixture", "FAIL": fail})
        return result.returncode, (self.root / "completed").read_text().splitlines()

    def test_immutable_uploads_overlap_but_pointers_advance_last(self):
        code, completed = self.run_upload()
        self.assertEqual(code, 0)
        self.assertCountEqual(completed, self.files)
        self.assertCountEqual(completed[:4], self.files[:4])
        self.assertEqual(completed[-2:], self.files[-2:])

    def test_failed_batch_blocks_every_later_stage(self):
        for failure in ("pancake.asc", "dists/stable/Release", "dists/stable/InRelease"):
            with self.subTest(failure=failure):
                (self.root / "completed").write_text("")
                code, completed = self.run_upload(failure)
                self.assertNotEqual(code, 0)
                self.assertNotIn("updates/stable.json", completed)
                self.assertNotIn("dists/stable/InRelease", completed)
