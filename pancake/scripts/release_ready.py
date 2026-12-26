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


def verify_paths(paths):
    """Only the reviewed version rewrite can share source-only checks with its parent."""
    allowed = {f"pancake/{path.as_posix()}" for path in (*RELEASE_MANIFESTS, WORKSPACE_MANIFEST)}
    allowed.update(("pancake/Cargo.lock", "pancake/dependency-policy.json"))
    if unexpected := set(paths) - allowed:
        raise ValueError(f"Unexpected candidate changes: {sorted(unexpected)}")


def source_run(runs, revision, branch, *, preparing=False):
    """Only the latest push run of pancake.yml for the dispatched SHA qualifies."""
    for run in runs:
        if (run["head_sha"], run["head_branch"], run["event"]) != (revision, branch, "push"):
            continue
        if run["status"] == "completed" and run["conclusion"] == "success":
            return run["html_url"]
        pending = run["status"] in {"queued", "in_progress", "pending", "waiting", "requested"}
        if pending and run["conclusion"] is None:
            if preparing:
                return run["html_url"]
            raise ValueError(f'Pancake checks {run["status"]}. See {run["html_url"]}. '
                             'After the source checks pass, choose Re-run failed jobs on this package run.')
        raise ValueError(f'Pancake checks {run["conclusion"] or run["status"]}. See {run["html_url"]}')
    raise ValueError(f'No Pancake push verification for {branch} at {revision}')


def verify_jobs(jobs):
    """A skipped required job must never count as evidence for a release."""
    for name in ("Pancake required", "Pancake browser build",
                 "Pancake desktop workspace (ubuntu-24.04)", "Pancake desktop workspace (macos-15)",
                 "Pancake desktop workspace (windows-2025)"):
        results = [(job["status"], job["conclusion"]) for job in jobs if job["name"] == name]
        if results != [("completed", "success")]:
            raise ValueError(f"Source job {name} did not pass exactly once: {results}")


def verified_source(repo, revision, branch, *, preparing=False):
    """Allow overlap only for unprivileged builds. Publication requires a successful push."""
    response = subprocess.check_output([
        "gh", "api", f"repos/{repo}/actions/workflows/pancake.yml/runs",
        "-X", "GET", "-f", "event=push", "-f", f"branch={branch}",
        "-f", f"head_sha={revision}", "-f", "per_page=1",
    ])
    runs = json.loads(response)["workflow_runs"]
    url = source_run(runs, revision, branch, preparing=preparing)
    if not preparing:
        run = runs[0]
        endpoint = f"repos/{repo}/actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100"
        verify_jobs(json.loads(subprocess.check_output(["gh", "api", endpoint]))["jobs"])
    print("Source CI for preparation" if preparing else "Verified source", url)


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
    parser.add_argument("--preparing", action="store_true", help="Allow building while source CI is pending")
    parser.add_argument("--candidate-parent", help="Check the candidate diff against the dispatched SHA")
    args = parser.parse_args()
    if args.preparing and not args.source:
        parser.error("--preparing requires --source")
    checks = {"Miri": lambda: validate(SOURCE), "Release manifests": manifests, "Lockfile": lockfile}
    if args.source:
        checks["Source CI"] = lambda: verified_source(*args.source, preparing=args.preparing)
    if args.candidate_parent:
        def candidate():
            paths = subprocess.check_output([
                "git", "diff", "--no-renames", "--name-only", "-z", args.candidate_parent, "HEAD",
            ], cwd=SOURCE.parent, text=True)
            verify_paths(paths.rstrip("\0").split("\0"))
        checks["Candidate scope"] = candidate
    errors = problems(checks)
    if errors:
        print(*errors, sep="\n", file=sys.stderr)
        return 1
    print("Release preflight passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
