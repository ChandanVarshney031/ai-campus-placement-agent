"""
Tests for Per-Blueprint Coverage Aggregator & PR Workflow (#3395).
=================================================================
Verifies:
1. `scripts/blueprint_coverage_report.py` groups Cobertura coverage XML by blueprint
   module and sorts ascending by coverage percentage.
2. Blueprints below the configurable threshold are listed as warnings in the CI job
   summary (`GITHUB_STEP_SUMMARY`) and emitted as GitHub Actions `::warning::` notices.
3. Excluded modules (configured in `pyproject.toml` `[tool.coverage.blueprint_report]` or CLI/env)
   are omitted cleanly from warnings and table rows.
4. `.github/workflows/blueprint-coverage.yml` runs ONLY on `pull_request` events that
   touch `blueprints/**` or `routes/**`.
5. `docs/COVERAGE_GUIDE.md` and `CONTRIBUTING.md` document the threshold and exclusions.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
import yaml

from scripts.blueprint_coverage_report import (
    build_blueprint_coverage_report,
    load_blueprint_coverage_config,
    main as bp_cov_main,
    parse_blueprint_coverage_xml,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_SHA_PIN_RE = re.compile(r"^[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}$")


_SAMPLE_XML = """<?xml version="1.0" ?>
<coverage version="7.4" lines-valid="100" lines-covered="62" line-rate="0.62">
  <packages>
    <package name="blueprints">
      <classes>
        <class name="senior_stories.py" filename="blueprints/senior_stories.py" line-rate="0.85">
          <lines>
            <line number="1" hits="1"/>
            <line number="2" hits="1"/>
            <line number="3" hits="1"/>
            <line number="4" hits="1"/>
            <line number="5" hits="0"/>
          </lines>
        </class>
        <class name="low_cov.py" filename="blueprints/low_cov.py" line-rate="0.25">
          <lines>
            <line number="1" hits="1"/>
            <line number="2" hits="0"/>
            <line number="3" hits="0"/>
            <line number="4" hits="0"/>
          </lines>
        </class>
        <class name="excluded_mod.py" filename="blueprints/excluded_mod.py" line-rate="0.0">
          <lines>
            <line number="1" hits="0"/>
          </lines>
        </class>
      </classes>
    </package>
    <package name="routes">
      <classes>
        <class name="__init__.py" filename="routes/__init__.py" line-rate="0.10">
          <lines>
            <line number="1" hits="0"/>
          </lines>
        </class>
        <class name="admin.py" filename="routes/admin.py" line-rate="0.40">
          <lines>
            <line number="1" hits="1"/>
            <line number="2" hits="1"/>
            <line number="3" hits="0"/>
            <line number="4" hits="0"/>
            <line number="5" hits="0"/>
          </lines>
        </class>
      </classes>
    </package>
    <package name="utils">
      <classes>
        <class name="helper.py" filename="utils/helper.py" line-rate="0.90">
          <lines>
            <line number="1" hits="1"/>
          </lines>
        </class>
      </classes>
    </package>
  </packages>
</coverage>
"""


class TestBlueprintCoverageReport3395(unittest.TestCase):
    """Verify grouping, sorting, warnings, exclusions, CI trigger, and documentation."""

    def test_groups_by_blueprint_and_sorts_ascending_while_applying_exclusions(self):
        parsed = parse_blueprint_coverage_xml(
            _SAMPLE_XML,
            exclude=("routes/__init__.py", "blueprints/excluded_mod.py"),
        )
        modules = parsed["modules"]
        self.assertEqual(
            [m["module"] for m in modules],
            [
                "blueprints/low_cov.py",
                "routes/admin.py",
                "blueprints/senior_stories.py",
            ],
        )
        self.assertEqual([m["coverage_pct"] for m in modules], [25.0, 40.0, 80.0])
        self.assertEqual(
            parsed["excluded_modules"],
            ["blueprints/excluded_mod.py", "routes/__init__.py"],
        )

    def test_below_threshold_blueprints_appear_as_warning_in_job_summary(self):
        report = build_blueprint_coverage_report(
            _SAMPLE_XML,
            threshold=50.0,
            exclude=("routes/__init__.py", "blueprints/excluded_mod.py"),
        )
        below = [m["module"] for m in report["below_threshold"]]
        self.assertEqual(below, ["blueprints/low_cov.py", "routes/admin.py"])

        md = report["markdown"]
        self.assertIn("> [!WARNING]", md)
        self.assertIn("2 blueprint module(s) are below the `50.0%` coverage warning threshold", md)
        self.assertIn("`blueprints/low_cov.py`", md)
        self.assertIn("`routes/admin.py`", md)

        with tempfile.TemporaryDirectory() as tmpdir:
            xml_file = Path(tmpdir) / "bp.xml"
            sum_file = Path(tmpdir) / "summary.md"
            xml_file.write_text(_SAMPLE_XML, encoding="utf-8")

            with patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}, clear=False):
                rc = bp_cov_main(
                    [
                        "--xml",
                        str(xml_file),
                        "--pyproject",
                        str(REPO_ROOT / "pyproject.toml"),
                        "--threshold",
                        "50",
                        "--exclude",
                        "blueprints/excluded_mod.py",
                        "--summary-file",
                        str(sum_file),
                    ]
                )
            self.assertEqual(rc, 0)
            written = sum_file.read_text(encoding="utf-8")
            self.assertIn("Blueprints Below Threshold", written)
            self.assertIn("`blueprints/low_cov.py`", written)

    def test_config_loads_threshold_and_exclusions_with_env_override(self):
        cfg = load_blueprint_coverage_config(REPO_ROOT / "pyproject.toml")
        self.assertEqual(cfg["threshold"], 50.0)
        self.assertIn("routes/__init__.py", cfg["exclude"])

        with patch.dict(
            os.environ,
            {
                "BLUEPRINT_COVERAGE_THRESHOLD": "72.5",
                "BLUEPRINT_COVERAGE_EXCLUDE": "blueprints/demo_*.py",
            },
            clear=False,
        ):
            cfg_env = load_blueprint_coverage_config(REPO_ROOT / "pyproject.toml")
            self.assertEqual(cfg_env["threshold"], 72.5)
            self.assertIn("blueprints/demo_*.py", cfg_env["exclude"])

    def test_ci_workflow_runs_only_on_prs_touching_blueprint_code(self):
        wf_path = REPO_ROOT / ".github" / "workflows" / "blueprint-coverage.yml"
        self.assertTrue(wf_path.exists())
        parsed = yaml.safe_load(wf_path.read_text(encoding="utf-8"))

        on_block = parsed.get("on", parsed.get(True))
        self.assertEqual(list(on_block.keys()), ["pull_request"])
        self.assertEqual(on_block["pull_request"]["paths"], ["blueprints/**", "routes/**"])
        self.assertEqual(parsed.get("permissions"), {"contents": "read"})

        job = parsed["jobs"]["blueprint-coverage"]
        for step in job["steps"]:
            if "uses" in step:
                self.assertRegex(step["uses"], _SHA_PIN_RE, f"Unpinned action: {step['uses']}")

    def test_docs_explain_threshold_and_module_exclusion(self):
        guide = (REPO_ROOT / "docs" / "COVERAGE_GUIDE.md").read_text(encoding="utf-8")
        self.assertIn("[tool.coverage.blueprint_report]", guide)
        self.assertIn("BLUEPRINT_COVERAGE_THRESHOLD", guide)
        self.assertIn("BLUEPRINT_COVERAGE_EXCLUDE", guide)
        self.assertIn("Excluding a Blueprint Module", guide)

        contrib = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("blueprint-coverage.yml", contrib)


if __name__ == "__main__":
    unittest.main()
