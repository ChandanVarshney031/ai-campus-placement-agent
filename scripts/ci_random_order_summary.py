"""CI Random-Order Test Failure & Seed Reproduction Summary Generator (#3393)."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional
import xml.etree.ElementTree as ET


def parse_random_order_junit(xml_content: str) -> Dict[str, Any]:
    """Parse JUnit XML test cases into pass/fail counts and detailed failure entries."""
    root = ET.fromstring(xml_content)
    suites = root.findall(".//testsuite") if root.tag == "testsuites" else [root]

    total = 0
    failures = 0
    errors = 0
    skipped = 0
    failed_cases: List[Dict[str, str]] = []

    for suite in suites:
        for tc in suite.findall("testcase"):
            total += 1
            cls = (tc.attrib.get("classname") or "").strip()
            name = (tc.attrib.get("name") or "unknown").strip()
            full_name = f"{cls}::{name}" if cls else name

            fail_node = tc.find("failure")
            err_node = tc.find("error")
            skip_node = tc.find("skipped")

            if fail_node is not None:
                failures += 1
                msg = (fail_node.attrib.get("message") or fail_node.text or "").strip()
                failed_cases.append(
                    {
                        "name": full_name,
                        "test_name": name,
                        "outcome": "failed",
                        "message": _summarize_message(msg),
                    }
                )
            elif err_node is not None:
                errors += 1
                msg = (err_node.attrib.get("message") or err_node.text or "").strip()
                failed_cases.append(
                    {
                        "name": full_name,
                        "test_name": name,
                        "outcome": "error",
                        "message": _summarize_message(msg),
                    }
                )
            elif skip_node is not None:
                skipped += 1

    passed = max(0, total - failures - errors - skipped)
    return {
        "total": total,
        "passed": passed,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "failed_cases": failed_cases,
    }


def _summarize_message(raw: str, max_len: int = 160) -> str:
    first_line = next((line.strip() for line in raw.splitlines() if line.strip()), "")
    clean = first_line.replace("|", "\\|")
    if len(clean) > max_len:
        return clean[: max_len - 3].rstrip() + "..."
    return clean or "No message recorded"


def build_local_repro_command(
    seed: str,
    *,
    test_filter: Optional[str] = None,
    ignore_paths: tuple[str, ...] = ("tests/test_playwright_student_journey.py",),
) -> str:
    """Build the copy-pasteable local pytest command for reproducing a seed."""
    parts: List[str] = ["pytest", "-v", f"--randomly-seed={str(seed).strip()}"]
    for ign in ignore_paths:
        parts.append(f"--ignore={ign}")
    if test_filter:
        parts.extend(["-k", f'"{test_filter}"'])
    return " ".join(parts)


def build_random_order_report(xml_content: str, *, seed: str) -> Dict[str, Any]:
    """Generate structured pass/fail counts and Markdown report with seed & repro command."""
    seed_str = str(seed).strip()
    if not seed_str:
        raise ValueError("seed must be non-empty")

    parsed = parse_random_order_junit(xml_content)
    full_repro_cmd = build_local_repro_command(seed_str)
    failed_count = parsed["failures"] + parsed["errors"]

    lines: List[str] = [
        "### Scheduled Random-Order Test Report (`pytest-randomly`)",
        "",
        f"- **Random Seed:** `{seed_str}`",
        f"- **Results:** `{parsed['total']}` total (`{parsed['passed']}` passed, `{failed_count}` failed/errored, `{parsed['skipped']}` skipped)",
        f"- **Reproduce Full Order Locally:** `{full_repro_cmd}`",
        "",
    ]

    if parsed["failed_cases"]:
        lines.extend(
            [
                "#### Failures & Order-Dependency Reproduction",
                "",
                "| Test | Outcome | Summary | Reproduce Locally |",
                "|---|---|---|---|",
            ]
        )
        for item in parsed["failed_cases"]:
            single_cmd = build_local_repro_command(seed_str, test_filter=item["test_name"])
            lines.append(
                f"| `{item['name']}` | {item['outcome']} | {item['message']} | `{single_cmd}` |"
            )
        lines.extend(
            [
                "",
                f"To rerun only failing tests after the first failure with the same order seed: `{full_repro_cmd} --lf`",
                "",
            ]
        )
    else:
        lines.append("All tests passed in randomized execution order with zero order-dependent failures.\n")

    return {
        **parsed,
        "seed": seed_str,
        "reproduce_command": full_repro_cmd,
        "markdown": "\n".join(lines),
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Summarize random-order pytest JUnit XML results with seed and local repro commands."
    )
    parser.add_argument("--junit-xml", required=True, help="Path to JUnit XML report generated by pytest")
    parser.add_argument("--seed", required=True, help="Seed passed to --randomly-seed")
    parser.add_argument("--summary-file", default=None, help="Optional GITHUB_STEP_SUMMARY output file")
    parser.add_argument(
        "--fail-on-failure",
        action="store_true",
        help="Exit non-zero if any failures or errors were recorded",
    )
    args = parser.parse_args(argv)

    xml_path = Path(args.junit_xml)
    if not xml_path.exists():
        print(f"[random-order-summary] JUnit XML not found at {xml_path}; seed={args.seed}")
        return 1

    report = build_random_order_report(xml_path.read_text(encoding="utf-8"), seed=args.seed)
    print(report["markdown"])

    if args.summary_file:
        with Path(args.summary_file).open("a", encoding="utf-8") as fh:
            fh.write(report["markdown"] + "\n")

    if args.fail_on_failure and (report["failures"] + report["errors"]) > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
