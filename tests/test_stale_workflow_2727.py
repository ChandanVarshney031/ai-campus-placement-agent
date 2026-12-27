"""
Tests for Issue #2727: Stale Issues & Pull Requests Scheduled Workflow & Policy.
"""

from __future__ import annotations

import pathlib
import re
import unittest

import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
STALE_WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "stale.yml"
CONTRIBUTING_PATH = REPO_ROOT / "CONTRIBUTING.md"

SHA_PIN_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}$")


class TestStaleWorkflow2727(unittest.TestCase):
    def test_stale_workflow_exists_with_pinned_action_minimal_permissions_and_schedule(self):
        self.assertTrue(STALE_WORKFLOW_PATH.is_file(), "Missing .github/workflows/stale.yml")
        raw = STALE_WORKFLOW_PATH.read_text(encoding="utf-8")
        data = yaml.safe_load(raw)

        triggers = data.get(True) or data.get("on") or {}
        self.assertIn("schedule", triggers)
        self.assertTrue(any("cron" in entry for entry in triggers["schedule"]))

        # Minimal read-only top-level permissions; job elevates only issues/PR writes
        self.assertEqual(data.get("permissions"), {"contents": "read"})
        stale_job = data["jobs"]["stale"]
        job_perms = stale_job["permissions"]
        self.assertEqual(job_perms.get("contents"), "read")
        self.assertEqual(job_perms.get("issues"), "write")
        self.assertEqual(job_perms.get("pull-requests"), "write")
        self.assertEqual(set(job_perms.keys()), {"contents", "issues", "pull-requests"})

        steps = stale_job["steps"]
        stale_step = next(s for s in steps if str(s.get("uses", "")).startswith("actions/stale@"))
        self.assertRegex(stale_step["uses"], SHA_PIN_RE)
        self.assertIn("# v", raw)

        cfg = stale_step["with"]
        self.assertEqual(cfg["days-before-issue-stale"], 30)
        self.assertEqual(cfg["days-before-pr-stale"], 30)
        self.assertEqual(cfg["days-before-issue-close"], 14)
        self.assertEqual(cfg["days-before-pr-close"], 14)
        self.assertEqual(cfg["stale-issue-label"], "stale")
        self.assertEqual(cfg["stale-pr-label"], "stale")
        self.assertTrue(cfg["remove-stale-when-updated"])
        self.assertTrue(cfg["remove-issue-stale-when-updated"])
        self.assertTrue(cfg["remove-pr-stale-when-updated"])

        exempt_issue_labels = {
            lbl.strip().lower() for lbl in str(cfg["exempt-issue-labels"]).split(",")
        }
        self.assertTrue({"pinned", "security", "good first issue"}.issubset(exempt_issue_labels))
        exempt_pr_labels = {
            lbl.strip().lower() for lbl in str(cfg["exempt-pr-labels"]).split(",")
        }
        self.assertTrue({"pinned", "security"}.issubset(exempt_pr_labels))
        self.assertTrue(str(cfg["stale-issue-message"]).strip())
        self.assertTrue(str(cfg["stale-pr-message"]).strip())

    def test_contributing_documents_stale_policy(self):
        doc = CONTRIBUTING_PATH.read_text(encoding="utf-8")
        self.assertIn("Stale Issue & Pull Request Policy", doc)
        self.assertIn(".github/workflows/stale.yml", doc)
        self.assertIn("30 days", doc)
        self.assertIn("14 more days", doc)
        self.assertIn("good first issue", doc)
        self.assertIn("pinned", doc)
        self.assertIn("security", doc)


if __name__ == "__main__":
    unittest.main()
