"""Scheduled Lockfile pip-audit Runner & Fixable Findings Summary (#3396).

Audits pinned requirements (`requirements-lock.txt`) with `pip-audit`, enforces
time-bound accepted risks in `.pip-audit-ignore.yml` (via
`utils.dependency_audit.validate_ignore_file`), separates findings that have
upstream fix versions, publishes a GitHub Step Summary table, writes the raw
JSON report artifact, and optionally outputs a single consolidated tracking-issue
payload.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict, List, Optional

from utils.dependency_audit import validate_ignore_file

ISSUE_TRACKER_MARKER = "<!-- pip-audit-tracker:3396 -->"
ISSUE_DEFAULT_TITLE = "security(deps): fixable pip-audit vulnerabilities in pinned requirements"


def parse_pip_audit_findings(
    raw_json: str,
    ignored_ids: Optional[set[str]] = None,
) -> Dict[str, Any]:
    """Parse pip-audit JSON output and partition findings with/without fix versions."""
    ignored = {str(x).upper() for x in (ignored_ids or set())}
    data = json.loads(raw_json) if raw_json.strip() else {}
    deps = data.get("dependencies", []) if isinstance(data, dict) else []

    fixable: List[Dict[str, Any]] = []
    unfixable: List[Dict[str, Any]] = []
    ignored_hits: List[Dict[str, Any]] = []

    for dep in deps:
        if not isinstance(dep, dict):
            continue
        pkg = str(dep.get("name") or "unknown")
        version = str(dep.get("version") or "unknown")
        for vuln in dep.get("vulns") or []:
            if not isinstance(vuln, dict):
                continue
            vid = str(vuln.get("id") or "N/A")
            aliases = [str(a) for a in (vuln.get("aliases") or []) if a]
            fix_versions = [str(fv) for fv in (vuln.get("fix_versions") or []) if fv]
            desc = str(vuln.get("description") or "").replace("\n", " ").strip()
            entry = {
                "package": pkg,
                "version": version,
                "id": vid,
                "aliases": aliases,
                "fix_versions": fix_versions,
                "description": desc[:160],
            }
            if vid.upper() in ignored or any(a.upper() in ignored for a in aliases):
                ignored_hits.append(entry)
            elif fix_versions:
                fixable.append(entry)
            else:
                unfixable.append(entry)

    fixable.sort(key=lambda item: (item["package"].lower(), item["id"]))
    unfixable.sort(key=lambda item: (item["package"].lower(), item["id"]))
    return {
        "fixable": fixable,
        "unfixable": unfixable,
        "ignored": ignored_hits,
        "raw": data,
    }


def format_pip_audit_summary(
    parsed: Dict[str, Any],
    *,
    requirements_file: str = "requirements-lock.txt",
    ignore_entries_count: int = 0,
    ignore_errors: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Render GitHub Step Summary Markdown and optional tracking-issue body."""
    fixable = parsed.get("fixable", [])
    unfixable = parsed.get("unfixable", [])
    ignored = parsed.get("ignored", [])
    errors = list(ignore_errors or [])
    total_unignored = len(fixable) + len(unfixable)

    status = "PASSED" if (total_unignored == 0 and not errors) else "ACTION REQUIRED"
    lines: List[str] = [
        "### Scheduled Python Dependency Audit (`pip-audit`)",
        "",
        f"- **Requirements Audited:** `{requirements_file}`",
        f"- **Status:** **{status}**",
        f"- **Findings With a Fix Version:** `{len(fixable)}`",
        f"- **Findings Without a Fix Version:** `{len(unfixable)}`",
        f"- **Accepted Risks (`.pip-audit-ignore.yml`):** `{ignore_entries_count}` configured (`{len(ignored)}` matched)",
        "",
    ]

    if errors:
        lines.extend(["#### Ignore Policy Errors", ""])
        for err in errors:
            lines.append(f"- {err}")
        lines.append("")

    if fixable:
        lines.extend(
            [
                "#### Findings With a Fix Version",
                "",
                "| Package | Pinned Version | Advisory | Fixed In | Summary |",
                "|---|---|---|---|---|",
            ]
        )
        for item in fixable:
            fixes = ", ".join(item["fix_versions"])
            lines.append(
                f"| `{item['package']}` | `{item['version']}` | `{item['id']}` | `{fixes}` | {item['description']} |"
            )
        lines.append("")

    if unfixable:
        lines.extend(
            [
                "#### Findings Without an Upstream Fix Yet",
                "",
                "| Package | Pinned Version | Advisory | Summary |",
                "|---|---|---|---|",
            ]
        )
        for item in unfixable:
            lines.append(
                f"| `{item['package']}` | `{item['version']}` | `{item['id']}` | {item['description']} |"
            )
        lines.append("")

    if not fixable and not unfixable and not errors:
        lines.append("No unhandled vulnerabilities found in pinned Python dependencies.\n")

    markdown = "\n".join(lines)

    issue_payload: Dict[str, Any] = {
        "should_open": bool(fixable),
        "title": ISSUE_DEFAULT_TITLE,
        "marker": ISSUE_TRACKER_MARKER,
        "body": "",
    }
    if fixable:
        scan_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        issue_lines = [
            ISSUE_TRACKER_MARKER,
            f"Scheduled `pip-audit` run (`{scan_date}`) found **{len(fixable)}** vulnerability finding(s) in `{requirements_file}` with an available fix version.",
            "",
            "| Package | Pinned Version | Advisory | Upgrade Target(s) |",
            "|---|---|---|---|",
        ]
        for item in fixable:
            issue_lines.append(
                f"| `{item['package']}` | `{item['version']}` | `{item['id']}` | `{', '.join(item['fix_versions'])}` |"
            )
        issue_lines.extend(
            [
                "",
                "### Next Steps",
                "- Upgrade the affected package pins in `requirements.txt` / `requirements-lock.txt`, or",
                "- If upgrading is blocked, document an accepted risk in `.pip-audit-ignore.yml` with both `reason` and `expiry` (`YYYY-MM-DD`).",
            ]
        )
        issue_payload["body"] = "\n".join(issue_lines)

    return {
        "markdown": markdown,
        "issue": issue_payload,
        "has_fixable": bool(fixable),
        "has_unhandled": bool(total_unignored or errors),
    }


def run_locked_pip_audit(
    requirements_path: Path,
    ignore_file_path: Path,
    *,
    report_out: Optional[Path] = None,
    json_in: Optional[Path] = None,
) -> Dict[str, Any]:
    """Validate ignore policy and audit `requirements-lock.txt` via `pip-audit`."""
    is_valid, valid_entries, ignore_errors = validate_ignore_file(ignore_file_path)
    ignored_ids = {str(entry["id"]) for entry in valid_entries}

    if json_in is not None and json_in.is_file():
        raw_stdout = json_in.read_text(encoding="utf-8")
        proc_rc = 0
        proc_stderr = ""
    else:
        cmd = [
            sys.executable,
            "-m",
            "pip_audit",
            "-r",
            str(requirements_path),
            "--disable-pip",
            "--no-deps",
            "-f",
            "json",
        ]
        for vuln_id in sorted(ignored_ids):
            cmd.extend(["--ignore-vuln", vuln_id])
        proc = subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        raw_stdout = proc.stdout or "{}"
        proc_rc = proc.returncode
        proc_stderr = proc.stderr or ""

    if report_out is not None:
        report_out.write_text(raw_stdout if raw_stdout.strip() else "{}\n", encoding="utf-8")

    parsed = parse_pip_audit_findings(raw_stdout, ignored_ids=ignored_ids)
    summary = format_pip_audit_summary(
        parsed,
        requirements_file=str(requirements_path),
        ignore_entries_count=len(valid_entries),
        ignore_errors=ignore_errors if not is_valid else [],
    )
    return {
        **summary,
        "parsed": parsed,
        "ignore_valid": is_valid,
        "ignore_errors": ignore_errors,
        "pip_audit_returncode": proc_rc,
        "pip_audit_stderr": proc_stderr,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run pip-audit against pinned requirements and summarize fixable findings."
    )
    parser.add_argument("-r", "--requirements", default="requirements-lock.txt")
    parser.add_argument("--ignore-file", default=".pip-audit-ignore.yml")
    parser.add_argument("--report-out", default="pip-audit-report.json")
    parser.add_argument("--issue-out", default="pip-audit-issue.json")
    parser.add_argument("--summary-file", default=None)
    parser.add_argument("--json-in", default=None, help="Optional pre-generated pip-audit JSON file")
    parser.add_argument("--github-output", default=None, help="Optional GITHUB_OUTPUT file")
    args = parser.parse_args(argv)

    result = run_locked_pip_audit(
        Path(args.requirements),
        Path(args.ignore_file),
        report_out=Path(args.report_out) if args.report_out else None,
        json_in=Path(args.json_in) if args.json_in else None,
    )
    print(result["markdown"])

    if args.issue_out:
        Path(args.issue_out).write_text(
            json.dumps(result["issue"], indent=2) + "\n",
            encoding="utf-8",
        )

    summary_target = args.summary_file or os.getenv("GITHUB_STEP_SUMMARY")
    if summary_target:
        with open(summary_target, "a", encoding="utf-8") as fh:
            fh.write(result["markdown"] + "\n")

    gh_output = args.github_output or os.getenv("GITHUB_OUTPUT")
    if gh_output:
        with open(gh_output, "a", encoding="utf-8") as fh:
            fh.write(f"has_fixable={'true' if result['has_fixable'] else 'false'}\n")
            fh.write(f"has_unhandled={'true' if result['has_unhandled'] else 'false'}\n")

    if not result["ignore_valid"] or result["has_unhandled"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
