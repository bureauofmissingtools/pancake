"""Exercise the release gate without GitHub or a package build."""

import unittest
from release_ready import source_run, problems


class ReadinessTests(unittest.TestCase):
    def test_only_latest_successful_push_on_exact_branch_and_revision_qualifies(self):
        run = dict(head_sha="abc", head_branch="main", event="push", conclusion="success",
                   html_url="https://example.org/run", status="completed")
        self.assertEqual(source_run([run], "abc", "main"), run["html_url"])
        for key, value in (("head_sha", "old"), ("event", "pull_request"), ("head_branch", "dev")):
            with self.assertRaises(ValueError):
                source_run([{**run, key: value}], "abc", "main")
        for conclusion in ("cancelled", "failure", None):
            with self.assertRaisesRegex(ValueError, run["html_url"]):
                source_run([{**run, "conclusion": conclusion}, run], "abc", "main")

    def test_collects_independent_problems(self):
        def fail():
            raise ValueError("incorrect")
        self.assertEqual(problems({"first": fail, "second": fail}), ["first: incorrect", "second: incorrect"])

    def test_only_build_preparation_can_accept_an_unfinished_exact_push(self):
        run = dict(head_sha="abc", head_branch="main", event="push", conclusion=None,
                   html_url="https://example.org/run", status="in_progress")
        for status in ("queued", "in_progress", "pending", "waiting", "requested"):
            pending = {**run, "status": status}
            self.assertEqual(source_run([pending], "abc", "main", preparing=True), run["html_url"])
            with self.assertRaisesRegex(ValueError, "Re-run failed jobs"):
                source_run([pending], "abc", "main")
        for change in (dict(status="completed"), dict(status="unknown"), dict(head_sha="old"),
                       dict(event="pull_request"), dict(head_branch="evil"), dict(conclusion="cancelled"),
                       dict(status="completed", conclusion="failure")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                source_run([{**run, **change}], "abc", "main", preparing=True)
        with self.assertRaises(ValueError):
            source_run([], "abc", "main", preparing=True)

    def test_reuse_requires_a_version_only_candidate(self):
        from release_ready import verify_paths
        verify_paths(["pancake/Cargo.toml", "pancake/Cargo.lock", "pancake/dependency-policy.json",
                      "pancake/crates/pancake-workspace/Cargo.toml"])
        for path in (".github/workflows/pancake.yml", "pancake/src/lib.rs", "pancake/scripts/check.sh",
                     "pancake/crates/other/Cargo.toml", "pancake/tests/cpu_job.rs"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Unexpected"):
                verify_paths(["pancake/Cargo.lock", path])

    def test_incomplete_or_skipped_source_jobs_fail_closed(self):
        from release_ready import verify_jobs
        names = ["Pancake required", "Pancake browser build", *(
            f"Pancake desktop workspace ({os})" for os in ("ubuntu-24.04", "macos-15", "windows-2025")
        )]
        jobs = [dict(name=name, conclusion="success", status="completed") for name in names]
        verify_jobs(jobs)
        for bad in (jobs[1:], jobs + [jobs[0]], [*jobs[:-1], {**jobs[-1], "conclusion": "skipped"}],
                    [*jobs[:-1], {**jobs[-1], "status": "in_progress"}]):
            with self.assertRaisesRegex(ValueError, "Source"):
                verify_jobs(bad)
