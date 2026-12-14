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
