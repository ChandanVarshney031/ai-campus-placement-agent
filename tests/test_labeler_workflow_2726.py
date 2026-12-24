"""Tests for Automated PR & Issue Labeler workflow, rules, and docs (#2726)."""

import io
import json
import re
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import yaml

from scripts.classify_issue_labels import classify_issue_title, load_issue_label_rules, main

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "labeler.yml"
PR_LABELER_PATH = REPO_ROOT / ".github" / "labeler.yml"
ISSUE_LABELER_PATH = REPO_ROOT / ".github" / "issue-labeler.yml"
CONTRIBUTING_PATH = REPO_ROOT / "CONTRIBUTING.md"
CONTRIBUTING_HI_PATH = REPO_ROOT / "CONTRIBUTING.hi.md"

SHA_PIN_PATTERN = re.compile(r"^[^@]+@[0-9a-f]{40}$")


def _get_on_block(workflow: dict) -> dict:
    # PyYAML parses unquoted `on:` as boolean True unless YAML 1.2 loader is used.
    if "on" in workflow:
        return workflow["on"]
    return workflow.get(True, {})


class TestLabelerWorkflow2726(unittest.TestCase):
    def test_workflow_triggers_permissions_and_pinned_actions(self):
        workflow = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
        on_block = _get_on_block(workflow)

        self.assertIn("pull_request_target", on_block)
        self.assertIn("issues", on_block)
        self.assertEqual(
            on_block["issues"].get("types"),
            ["opened", "edited"],
        )

        # Minimal read-only default permissions at workflow level
        self.assertEqual(workflow.get("permissions"), {"contents": "read"})

        jobs = workflow.get("jobs", {})
        self.assertIn("pr-labeler", jobs)
        self.assertIn("issue-labeler", jobs)

        self.assertEqual(
            jobs["pr-labeler"].get("permissions"),
            {"contents": "read", "pull-requests": "write"},
        )
        self.assertEqual(
            jobs["issue-labeler"].get("permissions"),
            {"contents": "read", "issues": "write"},
        )

        # Verify every uses entry is pinned to a 40-char commit SHA with version comment
        raw_lines = WORKFLOW_PATH.read_text(encoding="utf-8").splitlines()
        uses_lines = [line.strip() for line in raw_lines if "uses:" in line]
        self.assertGreaterEqual(len(uses_lines), 4)
        for line in uses_lines:
            self.assertIn("# v", line, f"Missing version comment on pinned action: {line}")
            action_ref = line.split("uses:", 1)[1].split("#", 1)[0].strip()
            self.assertRegex(action_ref, SHA_PIN_PATTERN)

        # Issue title must be passed via env var, not interpolated inline into shell script
        classify_step = next(
            step for step in jobs["issue-labeler"]["steps"] if step.get("id") == "classify"
        )
        self.assertIn("ISSUE_TITLE", classify_step.get("env", {}))
        self.assertNotIn("github.event.issue.title", classify_step.get("run", ""))

    def test_pr_labeler_path_mappings_cover_repo_areas(self):
        config = yaml.safe_load(PR_LABELER_PATH.read_text(encoding="utf-8"))
        expected_labels = {
            "area: backend",
            "area: frontend",
            "area: data",
            "area: tests",
            "area: ci-cd",
            "documentation",
            "dependencies",
        }
        self.assertTrue(expected_labels.issubset(set(config.keys())))

        for label in expected_labels:
            entries = config[label]
            self.assertIsInstance(entries, list)
            globs = entries[0]["changed-files"][0]["any-glob-to-any-file"]
            self.assertGreaterEqual(len(globs), 1, f"{label} has no globs")

        backend_globs = config["area: backend"][0]["changed-files"][0]["any-glob-to-any-file"]
        self.assertIn("app.py", backend_globs)
        self.assertIn("routes/**", backend_globs)
        frontend_globs = config["area: frontend"][0]["changed-files"][0]["any-glob-to-any-file"]
        self.assertIn("templates/**", frontend_globs)
        self.assertIn("static/**", frontend_globs)

    def test_issue_labeler_classifier_prefixes_and_keywords(self):
        raw_yaml = yaml.safe_load(ISSUE_LABELER_PATH.read_text(encoding="utf-8"))
        parsed_rules = load_issue_label_rules(ISSUE_LABELER_PATH)
        self.assertEqual(set(parsed_rules.keys()), set(raw_yaml.keys()))

        cases = [
            ("[NSoC26][BUG] SQLite crash on empty upload", ["bug"]),
            ("[NSoC26][FEATURE] Add dark mode toggle", ["enhancement"]),
            ("[NSoC26] feat(roadmap): add spaced repetition", ["enhancement"]),
            ("docs: update deployment guide", ["documentation"]),
            ("security: sanitize XSS in export modal", ["security"]),
            ("test: add Playwright coverage for upload", ["testing"]),
            ("ci: pin workflow actions", ["ci/cd"]),
            ("[a11y] Missing screen reader label on timer", ["accessibility"]),
            ("chore: clean up temporary files", ["chore"]),
            ("General question about setup", []),
            ("", []),
        ]
        for title, expected in cases:
            with self.subTest(title=title):
                matched = classify_issue_title(title, rules=parsed_rules)
                for exp in expected:
                    self.assertIn(exp, matched)
                if not expected:
                    self.assertEqual(matched, [])

    def test_cli_reads_issue_title_from_env_and_emits_json(self):
        buf = io.StringIO()
        with patch.dict("os.environ", {"ISSUE_TITLE": "[NSoC26][BUG] Upload traceback"}), redirect_stdout(buf):
            rc = main(["--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["labels"], ["bug"])

    def test_contributing_docs_explain_label_mappings(self):
        text = CONTRIBUTING_PATH.read_text(encoding="utf-8")
        self.assertIn("Automated PR & Issue Labeling (#2726)", text)
        self.assertIn(".github/labeler.yml", text)
        self.assertIn(".github/issue-labeler.yml", text)
        self.assertIn("area: backend", text)
        self.assertIn("area: frontend", text)
        self.assertIn("[NSoC26][BUG]", text)

        hi_text = CONTRIBUTING_HI_PATH.read_text(encoding="utf-8")
        self.assertIn("2726", hi_text)
        self.assertIn(".github/labeler.yml", hi_text)
        self.assertIn(".github/issue-labeler.yml", hi_text)


if __name__ == "__main__":
    unittest.main()
