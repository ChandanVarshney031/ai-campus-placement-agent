"""CI test timing & slowest-tests Markdown summary generator (#2941)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional
import xml.etree.ElementTree as ET


def parse_junit_testcases(xml_content: str) -> Dict[str, Any]:
    """Parse JUnit XML testcases into aggregate counts and per-test duration entries."""
    root = ET.fromstring(xml_content)
    suites = root.findall(".//testsuite") if root.tag == "testsuites" else [root]

    total = 0
    failures = 0
    errors = 0
    skipped = 0
    total_time = 0.0
    cases: List[Dict[str, Any]] = []

    for suite in suites:
        for tc in suite.findall("testcase"):
            total += 1
            duration = float(tc.attrib.get("time", "0.0") or 0.0)
            total_time += duration
            cls = (tc.attrib.get("classname") or "").strip()
            name = (tc.attrib.get("name") or "unknown").strip()
            label = f"{cls}::{name}" if cls else name

            if tc.find("failure") is not None:
                failures += 1
                outcome = "failed"
            elif tc.find("error") is not None:
                errors += 1
                outcome = "error"
            elif tc.find("skipped") is not None:
                skipped += 1
                outcome = "skipped"
            else:
                outcome = "passed"

            cases.append(
                {
                    "name": label,
                    "duration": duration,
                    "outcome": outcome,
                }
            )

    cases.sort(key=lambda item: (-item["duration"], item["name"]))
    passed = max(0, total - failures - errors - skipped)
    return {
        "total": total,
        "passed": passed,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "total_time_seconds": round(total_time, 3),
        "cases": cases,
    }


def build_slowest_tests_summary(
    xml_content: str,
    *,
    top_n: int = 10,
    title: str = "CI Test Execution Summary",
    wall_seconds: Optional[float] = None,
) -> Dict[str, Any]:
    """Build Markdown summary highlighting totals and the `top_n` slowest tests."""
    parsed = parse_junit_testcases(xml_content)
    limit = max(1, int(top_n))
    slowest = parsed["cases"][:limit]

    lines: List[str] = [
        f"### {title}",
        "",
        f"- **Tests Run:** `{parsed['total']}` (`{parsed['passed']}` passed, `{parsed['failures'] + parsed['errors']}` failed, `{parsed['skipped']}` skipped)",
        f"- **Summed Test Time:** `{parsed['total_time_seconds']:.2f}s`",
    ]
    if wall_seconds is not None:
        lines.append(f"- **Wall-Clock Time:** `{float(wall_seconds):.2f}s`")
    lines.extend(
        [
            "",
            f"#### Top {min(limit, len(slowest))} Slowest Tests",
            "",
        ]
    )

    if slowest:
        lines.extend(
            [
                "| Rank | Test | Duration | Status |",
                "|---:|---|---:|---|",
            ]
        )
        for idx, tc in enumerate(slowest, start=1):
            lines.append(
                f"| {idx} | `{tc['name']}` | `{tc['duration']:.3f}s` | {tc['outcome']} |"
            )
        lines.append("")
    else:
        lines.append("_No test cases recorded._\n")

    return {
        **parsed,
        "slowest": slowest,
        "markdown": "\n".join(lines),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Summarize JUnit XML results and list the 10 slowest tests in CI job summaries."
    )
    parser.add_argument("--junit-xml", required=True, help="Path to pytest JUnit XML report")
    parser.add_argument("--top", type=int, default=10, help="Number of slowest tests to list (default: 10)")
    parser.add_argument("--title", default="CI Test Execution Summary", help="Markdown section heading")
    parser.add_argument("--wall-seconds", type=float, default=None, help="Optional measured wall-clock seconds")
    parser.add_argument("--summary-file", default=None, help="Optional path (e.g. $GITHUB_STEP_SUMMARY)")
    parser.add_argument("--output", default=None, help="Optional path to write standalone Markdown file")
    args = parser.parse_args(argv)

    xml_path = Path(args.junit_xml)
    if not xml_path.is_file():
        print(f"JUnit XML file not found: {xml_path}", file=sys.stderr)
        return 1

    result = build_slowest_tests_summary(
        xml_path.read_text(encoding="utf-8"),
        top_n=args.top,
        title=args.title,
        wall_seconds=args.wall_seconds,
    )
    print(result["markdown"])

    if args.summary_file:
        with open(args.summary_file, "a", encoding="utf-8") as fh:
            fh.write(result["markdown"] + "\n")
    if args.output:
        Path(args.output).write_text(result["markdown"], encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
