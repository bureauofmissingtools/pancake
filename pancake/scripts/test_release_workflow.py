"""Regression checks for cross-workflow dependencies that actionlint cannot prove."""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
RELEASE = (ROOT / ".github/workflows/pancake-release.yml").read_text()
CHECKS = (ROOT / ".github/workflows/pancake.yml").read_text()


def job(workflow, key):
    """Read a job block without a CI dependency on a third-party YAML parser."""
    return re.search(
        rf"^  {key}:\n((?:    .*\n|\n)+)", workflow, re.MULTILINE
    ).group(1)


class ReleaseWorkflowTests(unittest.TestCase):
    def test_source_success_is_required_after_unprivileged_work_before_signing(self):
        self.assertIn("--preparing", job(RELEASE, "prepare"))
        self.assertIn("--candidate-parent", job(RELEASE, "prepare"))
        source = job(RELEASE, "source")
        self.assertIn('release-ready --source "$GITHUB_REPOSITORY" "$GITHUB_SHA" "$GITHUB_REF_NAME"', source)
        self.assertNotIn("--preparing", source)
        self.assertNotIn("environment:", source)
        publish = job(RELEASE, "publish")
        for gate in ("source", "package", "required", "prepare", "policy"):
            self.assertRegex(publish, rf"needs: .*\b{gate}\b")
            self.assertIn(f"needs.{gate}.result == 'success'", publish)
        self.assertIn("!cancelled()", publish)
        self.assertIn("needs.publish.result == 'success'", job(RELEASE, "updates"))

    def test_browser_checks_gate_the_same_immutable_bundle_for_every_shard(self):
        chromium = job(CHECKS, "chromium")
        self.assertIn("strategy.job-index", chromium)
        self.assertIn("strategy.job-total", chromium)
        self.assertIn("needs.web.outputs.artifact", chromium)
        self.assertIn("scripts/test-web.mjs", chromium)
        self.assertIn("needs.chromium.result", job(CHECKS, "browser"))
        self.assertIn("needs.web.result", job(CHECKS, "browser"))
        self.assertIn("needs.required.outputs.browser_artifact", job(RELEASE, "publish"))

    def test_only_publishing_candidates_share_source_only_gates(self):
        self.assertIn("reuse_source: ${{ inputs.mode != 'build-only' }}", job(RELEASE, "required"))
        required = job(CHECKS, "required")
        self.assertIn("bash scripts/check.sh test", required)
        self.assertIn("candidate-lint", required)
        self.assertIn("bash scripts/check.sh lint", required)

    def test_source_checks_share_one_dependency_cache_per_kind(self):
        for name in ("required", "web", "desktop"):
            steps = job(CHECKS, name)
            self.assertEqual(steps.count("uses: ./.github/actions/ci-dependencies"), 2)
            self.assertIn("github.event_name == 'push'", steps)
        save = job(RELEASE, "package").split("- name: Save compiled release outputs")[1].split("uses:", 1)[0]
        self.assertIn("steps.build-cache.outputs.cache-matched-key == ''", save)
        self.assertIn("env.COLD_BUILD != 'true'", save)

    def test_macos_uses_a_clean_pinned_toolchain_before_querying_rustc(self):
        for workflow, name, first_rust in ((CHECKS, "desktop", "uses: ./.github/actions/ci-dependencies"),
                                           (RELEASE, "package", "rustc_info=$(rustc")):
            steps = job(workflow, name)
            self.assertLess(steps.index('RUSTUP_HOME=$RUNNER_TEMP/pancake-rustup'), steps.index(first_rust))
