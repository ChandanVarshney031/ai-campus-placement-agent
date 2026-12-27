"""Tests for CI pip lockfile caching, pytest-xdist parallelization, and slowest-10 summary (#2941)."""

import sys
import tempfile
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.ci_test_summary import (  # noqa: E402
    build_slowest_tests_summary,
    main as summary_main,
    parse_junit_testcases,
)


class TestCiCachingXdistAndSummary2941(unittest.TestCase):
    """Validate workflow caching, xdist flags, pyproject extras, and slowest-tests summary."""

    def test_workflows_parse_cleanly_and_configure_cache_xdist_and_slowest_summary(self):
        ci_path = REPO_ROOT / ".github" / "workflows" / "ci.yml"
        py_matrix_path = REPO_ROOT / ".github" / "workflows" / "python-matrix.yml"
        standalone_path = REPO_ROOT / ".github" / "workflows" / "standalone_modules_ci.yml"

        for wf_path in (ci_path, py_matrix_path, standalone_path):
            raw = wf_path.read_text(encoding="utf-8")
            parsed = yaml.safe_load(raw)
            self.assertIsInstance(parsed, dict, msg=f"Invalid YAML in {wf_path}")
            self.assertIn("jobs", parsed)
            self.assertIn("hashFiles('requirements-lock.txt', 'requirements.txt')", raw)
            self.assertIn("pytest-xdist", raw)
            self.assertIn("-n auto --dist loadscope", raw)
            self.assertIn("--durations=10", raw)
            self.assertIn("scripts/ci_test_summary.py", raw)
            self.assertIn("GITHUB_STEP_SUMMARY", raw)

        ci_raw = ci_path.read_text(encoding="utf-8")
        # Preserve existing CI contracts asserted by sibling tests
        for required_token in (
            "pytest -v",
            "--cov-config=.coveragerc",
            "utils/coverage_summary.py",
            "utils/lockfile_validator.py",
            "--require-hashes",
        ):
            self.assertIn(required_token, ci_raw)

        pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("pytest-xdist", pyproject_text)

        conftest_text = (REPO_ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
        self.assertIn("PYTEST_XDIST_WORKER", conftest_text)

    def test_slowest_tests_summary_sorts_and_limits_to_top_ten(self):
        testcases = "\n".join(
            f'<testcase classname="tests.test_mod_{i}" name="test_case_{i}" time="{0.15 * i:.3f}" />'
            for i in range(1, 16)
        )
        # Include 1 failure and 1 skip
        junit_xml = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<testsuites><testsuite name="pytest" tests="17" errors="0" failures="1" skipped="1">'
            + testcases
            + '<testcase classname="tests.test_slow_fail" name="test_slowest_failure" time="9.500"><failure message="boom"/></testcase>'
            + '<testcase classname="tests.test_skip" name="test_skipped" time="0.010"><skipped message="no flask"/></testcase>'
            + "</testsuite></testsuites>"
        )

        parsed = parse_junit_testcases(junit_xml)
        self.assertEqual(parsed["total"], 17)
        self.assertEqual(parsed["failures"], 1)
        self.assertEqual(parsed["skipped"], 1)
        self.assertEqual(parsed["passed"], 15)

        summary = build_slowest_tests_summary(
            junit_xml,
            top_n=10,
            title="Parallel Matrix Run",
            wall_seconds=12.4,
        )
        self.assertEqual(len(summary["slowest"]), 10)
        self.assertEqual(
            summary["slowest"][0]["name"],
            "tests.test_slow_fail::test_slowest_failure",
        )
        self.assertAlmostEqual(summary["slowest"][0]["duration"], 9.5)
        self.assertAlmostEqual(summary["slowest"][1]["duration"], 2.25)
        self.assertAlmostEqual(summary["slowest"][9]["duration"], 1.05)

        md = summary["markdown"]
        self.assertIn("### Parallel Matrix Run", md)
        self.assertIn("Top 10 Slowest Tests", md)
        self.assertIn("Wall-Clock Time:** `12.40s`", md)
        self.assertIn("`tests.test_mod_15::test_case_15`", md)
        self.assertNotIn("`tests.test_mod_5::test_case_5`", md)

    def test_ci_test_summary_cli_writes_github_step_summary(self):
        junit_xml = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<testsuite name="pytest" tests="2">'
            '<testcase classname="a" name="fast" time="0.05" />'
            '<testcase classname="b" name="slow" time="1.25" />'
            "</testsuite>"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            xml_file = Path(tmpdir) / "junit.xml"
            summary_file = Path(tmpdir) / "step_summary.md"
            xml_file.write_text(junit_xml, encoding="utf-8")

            rc = summary_main(
                [
                    "--junit-xml",
                    str(xml_file),
                    "--top",
                    "10",
                    "--summary-file",
                    str(summary_file),
                ]
            )
            self.assertEqual(rc, 0)
            written = summary_file.read_text(encoding="utf-8")
            self.assertIn("Top 2 Slowest Tests", written)
            self.assertIn("`b::slow`", written)
            self.assertIn("`1.250s`", written)

            missing_rc = summary_main(["--junit-xml", str(Path(tmpdir) / "missing.xml")])
            self.assertEqual(missing_rc, 1)


if __name__ == "__main__":
    unittest.main()
