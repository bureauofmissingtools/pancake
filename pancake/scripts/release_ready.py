"""Cheap, read-only checks shared by local development and release preparation."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from miri_host_policy import validate
from release_plan import SOURCE, WORKSPACE_MANIFEST, update_manifests, versioned_lock
from release_support import RELEASE_MANIFESTS, release_version


def source_run(runs, revision, branch):
    """Only the latest push run of pancake.yml for the dispatched SHA qualifies."""
    for run in runs:
        if (run["head_sha"], run["head_branch"], run["event"]) != (revision, branch, "push"):
            continue
        if run["status"] == "completed" and run["conclusion"] == "success":
            return run["html_url"]
        raise ValueError(f'Pancake checks {run["conclusion"] or run["status"]}. See {run["html_url"]}')
    raise ValueError(f'No Pancake push verification for {branch} at {revision}')


def verified_source(repo, revision, branch):
    """Query GitHub once. The workflow itself requires all five checks."""
    response = subprocess.check_output([
        "gh", "api", f"repos/{repo}/actions/workflows/pancake.yml/runs",
        "-X", "GET", "-f", "event=push", "-f", f"branch={branch}",
        "-f", f"head_sha={revision}", "-f", "per_page=1",
    ])
    print("Verified source", source_run(json.loads(response)["workflow_runs"], revision, branch))


def manifests():
    """Exercise the real version rewrite outside of the checkout."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for path in (*RELEASE_MANIFESTS, WORKSPACE_MANIFEST):
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_bytes((SOURCE / path).read_bytes())
        update_manifests(root, "0.0.0-rc.1")


def lockfile():
    """Require all release versions in the committed lock before staging."""
    versioned_lock(SOURCE / "Cargo.lock", release_version(SOURCE), "0.0.0-rc.1")


def problems(checks):
    """Run independent checks even when another check fails."""
    errors = []
    for label, check in checks.items():
        try:
            check()
        except (ValueError, OSError, KeyError, TypeError, subprocess.CalledProcessError) as error:
            errors.append(f"{label}: {error}")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", nargs=3, metavar=("REPO", "SHA", "BRANCH"))
    args = parser.parse_args()
    checks = {"Miri": lambda: validate(SOURCE), "Release manifests": manifests, "Lockfile": lockfile}
    if args.source:
        checks["Source CI"] = lambda: verified_source(*args.source)
    errors = problems(checks)
    if errors:
        print(*errors, sep="\n", file=sys.stderr)
        return 1
    print("Release preflight passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
