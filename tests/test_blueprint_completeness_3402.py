"""Tests for blueprint completeness audit, exceptions allowlist, CI workflow, and docs (#3402)."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
import yaml

from scripts import audit_blueprints as ab

REPO_ROOT = Path(__file__).resolve().parent.parent


def _write_minimal_repo(root: Path, *, include_docs: bool = True, include_test: bool = True, extends_base: bool = True, include_nav: bool = True) -> None:
    (root / "blueprints").mkdir(parents=True)
    (root / "routes").mkdir(parents=True)
    (root / "templates").mkdir(parents=True)
    (root / "utils").mkdir(parents=True)
    (root / "tests").mkdir(parents=True)
    (root / "docs").mkdir(parents=True)
    (root / "data").mkdir(parents=True)

    (root / "blueprints" / "demo_tool.py").write_text(
        'from flask import Blueprint, render_template\n'
        'demo_tool_bp = Blueprint("demo_tool", __name__)\n'
        '@demo_tool_bp.route("/demo-tool")\n'
        'def demo_tool_page():\n'
        '    return render_template("demo_tool.html")\n',
        encoding="utf-8",
    )
    tpl_content = (
        '{% extends "base.html" %}\n{% block content %}Demo{% endblock %}\n'
        if extends_base
        else "<html><body>Standalone</body></html>\n"
    )
    (root / "templates" / "demo_tool.html").write_text(tpl_content, encoding="utf-8")
    (root / "templates" / "base.html").write_text(
        "<nav><a href='/demo-tool'>Demo</a></nav>\n" if include_nav else "<nav></nav>\n",
        encoding="utf-8",
    )
    (root / "utils" / "tools_registry.py").write_text("TOOLS_REGISTRY = ()\n", encoding="utf-8")
    (root / "routes" / "common.py").write_text("", encoding="utf-8")
    if include_test:
        (root / "tests" / "test_demo_tool.py").write_text(
            "from blueprints.demo_tool import demo_tool_bp\n", encoding="utf-8"
        )
    if include_docs:
        (root / "docs" / "API_ENDPOINTS_REFERENCE.md").write_text(
            "- `/demo-tool` (`demo_tool`)\n", encoding="utf-8"
        )
    (root / "data" / "blueprint_audit_exceptions.json").write_text(
        json.dumps({"schema_version": "1.0", "exceptions": {}}, indent=2),
        encoding="utf-8",
    )


class BlueprintCompletenessAuditTests(unittest.TestCase):
    """Verify blueprint completeness checks, exception handling, CI workflow, and docs."""

    def test_compliant_synthetic_blueprint_passes_without_exceptions(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_minimal_repo(root)
            report = ab.audit_blueprints(root)
            self.assertEqual(report.total_blueprints, 1)
            self.assertEqual(report.violating_blueprints, 0)
            self.assertEqual(report.exit_code, 0)

    def test_missing_checks_fail_with_actionable_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_minimal_repo(
                root,
                include_docs=False,
                include_test=False,
                extends_base=False,
                include_nav=False,
            )
            report = ab.audit_blueprints(root)
            self.assertEqual(report.violating_blueprints, 1)
            self.assertEqual(report.exit_code, 1)
            res = report.results[0]
            self.assertEqual(set(res.violations), set(ab.CHECK_NAMES))
            md = ab.render_markdown_summary(report)
            self.assertIn("How to Fix", md)
            self.assertIn("demo_tool", md)

    def test_exception_requires_reason_and_detects_stale_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            _write_minimal_repo(root, include_docs=False, extends_base=False)
            exc_path = root / "data" / "blueprint_audit_exceptions.json"

            # Missing reason must fail validation
            exc_path.write_text(
                json.dumps(
                    {
                        "exceptions": {
                            "blueprints/demo_tool.py": {
                                "blueprint": "demo_tool",
                                "allowed_missing": ["base_template", "docs_entry"],
                                "reason": "",
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            bad_report = ab.audit_blueprints(root)
            self.assertTrue(bad_report.invalid_exceptions)
            self.assertEqual(bad_report.exit_code, 1)

            # Valid reason passes
            exc_path.write_text(
                json.dumps(
                    {
                        "exceptions": {
                            "blueprints/demo_tool.py": {
                                "blueprint": "demo_tool",
                                "allowed_missing": ["base_template", "docs_entry"],
                                "reason": "Legacy standalone page pending migration.",
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            ok_report = ab.audit_blueprints(root)
            self.assertEqual(ok_report.exit_code, 0)
            self.assertEqual(ok_report.exempted_blueprints, 1)

            # Fixing docs without removing docs_entry from exception flags stale exception
            (root / "docs" / "API_ENDPOINTS_REFERENCE.md").write_text("demo_tool\n", encoding="utf-8")
            stale_report = ab.audit_blueprints(root)
            self.assertTrue(stale_report.stale_exceptions)
            self.assertEqual(stale_report.exit_code, 1)

    def test_repository_blueprints_pass_with_documented_exceptions(self) -> None:
        report = ab.audit_blueprints(REPO_ROOT)
        self.assertGreaterEqual(report.total_blueprints, 150)
        self.assertEqual(report.violating_blueprints, 0, msg=ab.render_markdown_summary(report))
        self.assertEqual(report.stale_exceptions, ())
        self.assertEqual(report.invalid_exceptions, ())
        self.assertEqual(report.exit_code, 0)

    def test_workflow_and_documentation_files_valid(self) -> None:
        wf_path = REPO_ROOT / ".github" / "workflows" / "blueprint-completeness.yml"
        self.assertTrue(wf_path.is_file())
        parsed = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
        # PyYAML parses bare `on:` as boolean True
        triggers = parsed.get(True) or parsed.get("on")
        self.assertIsInstance(triggers, dict)
        pr_paths = triggers["pull_request"]["paths"]
        self.assertIn("blueprints/**", pr_paths)
        self.assertIn("routes/**", pr_paths)

        doc_text = (REPO_ROOT / "docs" / "BLUEPRINT_COMPLETENESS_CHECK.md").read_text(encoding="utf-8")
        self.assertIn("How to Fix Violations", doc_text)
        contrib_text = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("Blueprint Completeness Audit", contrib_text)


if __name__ == "__main__":
    unittest.main()
