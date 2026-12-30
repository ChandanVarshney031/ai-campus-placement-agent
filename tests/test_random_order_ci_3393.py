"""
Tests for Scheduled Random-Order CI Job, Summary Helper & State Isolation (#3393).
==================================================================================
Verifies:
1. `.github/workflows/random-order-tests.yml` defines a scheduled trigger, minimal
   permissions, SHA-pinned actions, prints `--randomly-seed`, and invokes
   `scripts/ci_random_order_summary.py`.
2. `scripts/ci_random_order_summary.py` lists every failure/error with the seed
   and exact local reproduction command.
3. Known shared-state teardown fixes (`conftest.py`, `test_allowed_email_domains.py`,
   `test_email_verification.py`) restore mutated `app.config` and cache state.
4. `CONTRIBUTING.md` documents how to reproduce a failing random seed locally.
"""

from __future__ import annotations

from pathlib import Path
import re
import tempfile
import unittest
import yaml

from scripts.ci_random_order_summary import (
    build_local_repro_command,
    build_random_order_report,
    main as summary_main,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_SHA_PIN_RE = re.compile(r"^[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}$")


class TestRandomOrderCi3393(unittest.TestCase):
    """Verify workflow, summary generator, state isolation, and docs for #3393."""

    def test_scheduled_workflow_uses_pytest_randomly_pinned_actions_and_minimal_perms(self):
        wf_path = REPO_ROOT / ".github" / "workflows" / "random-order-tests.yml"
        self.assertTrue(wf_path.exists())
        wf_text = wf_path.read_text(encoding="utf-8")
        parsed = yaml.safe_load(wf_text)

        on_block = parsed.get("on", parsed.get(True))
        self.assertIn("schedule", on_block)
        self.assertIn("workflow_dispatch", on_block)
        self.assertEqual(parsed.get("permissions"), {"contents": "read"})

        job = parsed["jobs"]["random-order-pytest"]
        step_runs = []
        for step in job["steps"]:
            if "uses" in step:
                self.assertRegex(step["uses"], _SHA_PIN_RE, f"Unpinned action: {step['uses']}")
            if "run" in step:
                step_runs.append(step["run"])

        combined_runs = "\n".join(step_runs)
        self.assertIn("pytest-randomly", combined_runs)
        self.assertIn("--randomly-seed=", combined_runs)
        self.assertIn("scripts/ci_random_order_summary.py", combined_runs)

    def test_random_order_summary_lists_failures_seed_and_repro_commands(self):
        junit_xml = """<?xml version="1.0" encoding="utf-8"?>
<testsuites>
  <testsuite name="pytest" tests="4" failures="1" errors="1" skipped="0">
    <testcase classname="tests.test_alpha" name="test_pass" time="0.02"/>
    <testcase classname="tests.test_beta" name="test_leaks_state" time="0.05">
      <failure message="AssertionError: expected campus.edu leak fixed">Traceback...</failure>
    </testcase>
    <testcase classname="tests.test_gamma" name="test_setup_error" time="0.01">
      <error message="RuntimeError: leaked stub"/>
    </testcase>
    <testcase classname="tests.test_delta" name="test_ok" time="0.01"/>
  </testsuite>
</testsuites>
"""
        report = build_random_order_report(junit_xml, seed="987654321")
        self.assertEqual(report["seed"], "987654321")
        self.assertEqual(report["total"], 4)
        self.assertEqual(report["passed"], 2)
        self.assertEqual(report["failures"], 1)
        self.assertEqual(report["errors"], 1)

        md = report["markdown"]
        self.assertIn("`987654321`", md)
        self.assertIn("pytest -v --randomly-seed=987654321", md)
        self.assertIn("tests.test_beta::test_leaks_state", md)
        self.assertIn("tests.test_gamma::test_setup_error", md)
        self.assertIn('--randomly-seed=987654321', md)
        self.assertEqual(
            build_local_repro_command("987654321", test_filter="test_leaks_state"),
            'pytest -v --randomly-seed=987654321 --ignore=tests/test_playwright_student_journey.py -k "test_leaks_state"',
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            xml_file = Path(tmpdir) / "junit.xml"
            sum_file = Path(tmpdir) / "summary.md"
            xml_file.write_text(junit_xml, encoding="utf-8")
            rc_warn = summary_main(
                ["--junit-xml", str(xml_file), "--seed", "987654321", "--summary-file", str(sum_file)]
            )
            self.assertEqual(rc_warn, 0)
            self.assertIn("tests.test_beta::test_leaks_state", sum_file.read_text(encoding="utf-8"))

            rc_fail = summary_main(
                ["--junit-xml", str(xml_file), "--seed", "987654321", "--fail-on-failure"]
            )
            self.assertEqual(rc_fail, 1)

    def test_state_isolation_fixtures_and_contributing_repro_docs_present(self):
        conftest_src = (REPO_ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
        self.assertIn("reset_shared_app_and_module_state", conftest_src)
        self.assertIn("ALLOWED_EMAIL_DOMAINS", conftest_src)
        self.assertIn("_RESUME_REVIEW_CACHE", conftest_src)

        domains_test = (REPO_ROOT / "tests" / "test_allowed_email_domains.py").read_text(encoding="utf-8")
        self.assertIn("finally:", domains_test)

        email_ver_test = (REPO_ROOT / "tests" / "test_email_verification.py").read_text(encoding="utf-8")
        self.assertIn("finally:", email_ver_test)

        contrib_src = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("Reproducing Random-Order Test Failures (#3393)", contrib_src)
        self.assertIn("--randomly-seed=", contrib_src)


if __name__ == "__main__":
    unittest.main()
