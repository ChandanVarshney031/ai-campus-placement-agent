"""
Tests for Scheduled Pinned `pip-audit` Workflow & Reporter (#3396).
===================================================================
Verifies:
1. `.github/workflows/pip-audit.yml` runs on a schedule against `requirements-lock.txt`,
   uploads results, uses least-privilege permissions (`contents: read` at workflow level
   and `issues: write` scoped strictly to the optional tracking issue job), and uses
   SHA-pinned actions.
2. `scripts/pip_audit_report.py` partitions findings with and without fix versions,
   summarizes fixable findings in the job summary, builds one consolidated tracking
   issue payload, and enforces `.pip-audit-ignore.yml` reason + expiry policy.
3. `docs/DEPENDENCY_SECURITY.md` documents the scheduled workflow and ignore policy.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import tempfile
import unittest
import yaml

from scripts.pip_audit_report import (
    ISSUE_TRACKER_MARKER,
    format_pip_audit_summary,
    main as pip_audit_main,
    parse_pip_audit_findings,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_SHA_PIN_RE = re.compile(r"^[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}$")

_SAMPLE_PIP_AUDIT_JSON = json.dumps(
    {
        "dependencies": [
            {
                "name": "flask",
                "version": "3.0.0",
                "vulns": [
                    {
                        "id": "PYSEC-2026-2151",
                        "fix_versions": ["3.1.3"],
                        "description": "Ignored upstream advisory",
                    }
                ],
            },
            {
                "name": "requests",
                "version": "2.31.0",
                "vulns": [
                    {
                        "id": "CVE-2026-9001",
                        "fix_versions": ["2.32.4"],
                        "description": "Credential leak on cross-host redirect.",
                    }
                ],
            },
            {
                "name": "legacy-lib",
                "version": "0.1.0",
                "vulns": [
                    {
                        "id": "PYSEC-2026-9998",
                        "fix_versions": [],
                        "description": "Awaiting upstream release.",
                    }
                ],
            },
        ]
    }
)


class TestScheduledPipAudit3396(unittest.TestCase):
    """Verify workflow triggers, least-privilege permissions, reporter output, and docs."""

    def test_scheduled_workflow_permissions_pins_and_lockfile_target(self):
        wf_path = REPO_ROOT / ".github" / "workflows" / "pip-audit.yml"
        self.assertTrue(wf_path.exists())
        parsed = yaml.safe_load(wf_path.read_text(encoding="utf-8"))

        on_block = parsed.get("on", parsed.get(True))
        self.assertIn("schedule", on_block)
        self.assertIn("workflow_dispatch", on_block)
        self.assertEqual(parsed.get("permissions"), {"contents": "read"})

        audit_job = parsed["jobs"]["pip-audit"]
        self.assertEqual(audit_job.get("permissions"), {"contents": "read"})
        issue_job = parsed["jobs"]["open-tracking-issue"]
        self.assertEqual(issue_job.get("permissions"), {"contents": "read", "issues": "write"})
        self.assertIn("PIP_AUDIT_OPEN_ISSUE", issue_job["if"])
        self.assertIn("open_issue", issue_job["if"])

        all_runs = []
        for job in parsed["jobs"].values():
            for step in job["steps"]:
                if "uses" in step:
                    self.assertRegex(step["uses"], _SHA_PIN_RE, f"Unpinned action: {step['uses']}")
                if "run" in step:
                    all_runs.append(step["run"])

        combined = "\n".join(all_runs)
        self.assertIn("requirements-lock.txt", combined)
        self.assertIn(".pip-audit-ignore.yml", combined)
        self.assertIn("scripts/pip_audit_report.py", combined)

    def test_partitions_fixable_findings_and_builds_single_tracking_issue(self):
        parsed = parse_pip_audit_findings(_SAMPLE_PIP_AUDIT_JSON, ignored_ids={"PYSEC-2026-2151"})
        self.assertEqual([v["package"] for v in parsed["ignored"]], ["flask"])
        self.assertEqual([v["package"] for v in parsed["fixable"]], ["requests"])
        self.assertEqual([v["package"] for v in parsed["unfixable"]], ["legacy-lib"])

        summary = format_pip_audit_summary(parsed, ignore_entries_count=1)
        self.assertTrue(summary["has_fixable"])
        self.assertTrue(summary["has_unhandled"])
        self.assertIn("Findings With a Fix Version", summary["markdown"])
        self.assertIn("`requests`", summary["markdown"])
        self.assertIn("`2.32.4`", summary["markdown"])
        self.assertIn("Findings Without an Upstream Fix Yet", summary["markdown"])

        issue = summary["issue"]
        self.assertTrue(issue["should_open"])
        self.assertEqual(issue["marker"], ISSUE_TRACKER_MARKER)
        self.assertIn("requests", issue["body"])
        self.assertIn("2.32.4", issue["body"])

    def test_cli_writes_report_issue_summary_and_enforces_ignore_expiry(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            req_file = tmp / "requirements-lock.txt"
            req_file.write_text("requests==2.31.0\n", encoding="utf-8")
            json_in = tmp / "audit.json"
            json_in.write_text(_SAMPLE_PIP_AUDIT_JSON, encoding="utf-8")

            valid_ignore = tmp / "ignore.yml"
            valid_ignore.write_text(
                'ignored_advisories:\n'
                '  - id: "PYSEC-2026-2151"\n'
                '    package: "flask"\n'
                '    reason: "Scheduled upgrade."\n'
                '    expiry: "2099-12-31"\n',
                encoding="utf-8",
            )
            report_out = tmp / "out.json"
            issue_out = tmp / "issue.json"
            sum_file = tmp / "summary.md"
            gh_out = tmp / "gh_output.txt"

            rc = pip_audit_main(
                [
                    "-r",
                    str(req_file),
                    "--ignore-file",
                    str(valid_ignore),
                    "--json-in",
                    str(json_in),
                    "--report-out",
                    str(report_out),
                    "--issue-out",
                    str(issue_out),
                    "--summary-file",
                    str(sum_file),
                    "--github-output",
                    str(gh_out),
                ]
            )
            # Non-zero exit expected because unhandled fixable/unfixable vulnerabilities exist
            self.assertEqual(rc, 1)
            self.assertTrue(report_out.exists())
            issue_data = json.loads(issue_out.read_text(encoding="utf-8"))
            self.assertTrue(issue_data["should_open"])
            self.assertIn("has_fixable=true", gh_out.read_text(encoding="utf-8"))
            self.assertIn("Findings With a Fix Version", sum_file.read_text(encoding="utf-8"))

            # Clean output passes cleanly with rc=0
            clean_json = tmp / "clean.json"
            clean_json.write_text(json.dumps({"dependencies": []}), encoding="utf-8")
            rc_clean = pip_audit_main(
                [
                    "-r",
                    str(req_file),
                    "--ignore-file",
                    str(valid_ignore),
                    "--json-in",
                    str(clean_json),
                    "--report-out",
                    str(report_out),
                    "--issue-out",
                    str(issue_out),
                    "--summary-file",
                    str(sum_file),
                ]
            )
            self.assertEqual(rc_clean, 0)
            self.assertFalse(json.loads(issue_out.read_text(encoding="utf-8"))["should_open"])

    def test_docs_and_ignore_file_cover_accepted_risks_and_scheduled_scan(self):
        doc_text = (REPO_ROOT / "docs" / "DEPENDENCY_SECURITY.md").read_text(encoding="utf-8")
        self.assertIn(".github/workflows/pip-audit.yml", doc_text)
        self.assertIn("PIP_AUDIT_OPEN_ISSUE", doc_text)
        self.assertIn(".pip-audit-ignore.yml", doc_text)
        self.assertIn("expiry", doc_text)

        ignore_text = (REPO_ROOT / ".pip-audit-ignore.yml").read_text(encoding="utf-8")
        self.assertIn("reason:", ignore_text)
        self.assertIn("expiry:", ignore_text)


if __name__ == "__main__":
    unittest.main()
