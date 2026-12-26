#!/usr/bin/env python3
"""CLI runner for mutation testing on scoring and resume parsing modules (#2440).

Writes JSON and Markdown reports listing mutation score vs recorded baseline and
surviving mutants with file and line numbers. Runs in informational mode by default
so CI reports mutation health without blocking unrelated changes.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
from typing import Optional, Sequence

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from utils.mutation_runner import (  # noqa: E402
    format_mutation_report_markdown,
    run_mutation_suite,
)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Execute AST mutation testing suite and emit JSON/Markdown summaries."""
    parser = argparse.ArgumentParser(
        description="Run bounded mutation testing across ATS scoring and resume parsing modules."
    )
    parser.add_argument(
        "--max-mutants-per-module",
        type=int,
        default=None,
        help="Optional cap on mutants evaluated per module.",
    )
    parser.add_argument(
        "--max-seconds",
        type=float,
        default=None,
        help="Total time budget in seconds across all modules.",
    )
    parser.add_argument(
        "--per-mutant-timeout",
        type=float,
        default=None,
        help="Timeout in seconds for evaluating a single mutant.",
    )
    parser.add_argument(
        "--report",
        default="",
        help="Optional output path for JSON mutation report.",
    )
    parser.add_argument(
        "--markdown",
        default="",
        help="Optional output path for Markdown mutation report.",
    )
    parser.add_argument(
        "--summary-file",
        default=os.environ.get("GITHUB_STEP_SUMMARY", ""),
        help="Optional Markdown summary append target (e.g., GITHUB_STEP_SUMMARY).",
    )
    parser.add_argument(
        "--min-score",
        type=float,
        default=None,
        help="Optional minimum mutation score percentage threshold (exit 1 if below).",
    )
    args = parser.parse_args(argv)

    report = run_mutation_suite(
        repo_root=REPO_ROOT,
        max_mutants_per_module=args.max_mutants_per_module,
        per_mutant_timeout_seconds=args.per_mutant_timeout,
        max_total_seconds=args.max_seconds,
    )
    markdown = format_mutation_report_markdown(report)
    print(markdown)

    if args.report:
        out_json = pathlib.Path(args.report)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if args.markdown:
        out_md = pathlib.Path(args.markdown)
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(markdown, encoding="utf-8")

    if args.summary_file:
        summary_target = pathlib.Path(args.summary_file)
        summary_target.parent.mkdir(parents=True, exist_ok=True)
        with summary_target.open("a", encoding="utf-8") as fh:
            fh.write(markdown)

    if args.min_score is not None and report["mutation_score_pct"] < args.min_score:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
