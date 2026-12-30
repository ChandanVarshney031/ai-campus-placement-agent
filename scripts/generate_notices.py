#!/usr/bin/env python3
"""Generate or verify the repository ``NOTICES`` file (#3398).

Collects license and attribution metadata across Python dependencies, npm/CDN
frontend packages, and curated dataset metadata under ``data/``, lists any packages
lacking a recognizable open-source license for manual review, and supports
``--check`` in CI to fail when ``NOTICES`` is missing or out of date.
"""

from __future__ import annotations

import argparse
import dataclasses
import difflib
import json
import os
from pathlib import Path
import sys
from typing import Optional, Sequence

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from utils.notices_service import build_notices_context, render_notices_document  # noqa: E402


def generate_or_check_notices(
    *,
    repo_root: Path = PROJECT_ROOT,
    output_path: Optional[Path] = None,
    check: bool = False,
    fail_on_unrecognized: bool = False,
    metadata_lookup=None,
) -> tuple[int, str, dict]:
    """Generate ``NOTICES`` or check whether existing file matches generated output."""
    target = output_path or (repo_root / "NOTICES")
    context = build_notices_context(repo_root, metadata_lookup=metadata_lookup)
    expected = render_notices_document(context)

    review_count = context["counts"]["manual_review"]
    out_of_date = False
    diff_preview = ""

    if check:
        if not target.is_file():
            out_of_date = True
            diff_preview = f"Missing notices file: {target}"
        else:
            current = target.read_text(encoding="utf-8")
            if current != expected:
                out_of_date = True
                diff_lines = list(
                    difflib.unified_diff(
                        current.splitlines()[:60],
                        expected.splitlines()[:60],
                        fromfile=f"{target.name} (committed)",
                        tofile=f"{target.name} (generated)",
                        lineterm="",
                    )
                )
                diff_preview = "\n".join(diff_lines[:40])
    else:
        target.write_text(expected, encoding="utf-8")

    exit_code = 0
    if out_of_date or (fail_on_unrecognized and review_count > 0):
        exit_code = 1

    return exit_code, diff_preview, context


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate or verify the repository NOTICES attribution file."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Target path for generated NOTICES file (default: <repo_root>/NOTICES).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail with exit code 1 if NOTICES is missing or out of date.",
    )
    parser.add_argument(
        "--fail-on-unrecognized",
        action="store_true",
        help="Also fail if any package lacks a recognizable license.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Print structured notice summary as JSON.",
    )
    parser.add_argument(
        "--summary-file",
        type=Path,
        default=None,
        help="Append Markdown summary to $GITHUB_STEP_SUMMARY or given file.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint for NOTICES generation and freshness validation."""
    args = _parse_args(argv)
    exit_code, diff_preview, context = generate_or_check_notices(
        output_path=args.output,
        check=args.check,
        fail_on_unrecognized=args.fail_on_unrecognized,
    )
    counts = context["counts"]

    summary_target = args.summary_file
    if summary_target is None and os.environ.get("GITHUB_STEP_SUMMARY"):
        summary_target = Path(os.environ["GITHUB_STEP_SUMMARY"])
    if summary_target is not None:
        summary_target.parent.mkdir(parents=True, exist_ok=True)
        with summary_target.open("a", encoding="utf-8") as fh:
            fh.write(
                f"## Third-Party Notices Check\n\n"
                f"- **Dependencies:** {counts['total_dependencies']}\n"
                f"- **Datasets:** {counts['datasets']}\n"
                f"- **Manual review required:** {counts['manual_review']}\n"
                f"- **Status:** {'Out of date' if exit_code else 'Up to date'}\n\n"
            )

    if args.json_output:
        serializable = {
            **context,
            "python_dependencies": [dataclasses.asdict(d) for d in context["python_dependencies"]],
            "npm_dependencies": [dataclasses.asdict(d) for d in context["npm_dependencies"]],
            "cdn_dependencies": [dataclasses.asdict(d) for d in context["cdn_dependencies"]],
            "manual_review_dependencies": [
                dataclasses.asdict(d) for d in context["manual_review_dependencies"]
            ],
            "datasets": [dataclasses.asdict(d) for d in context["datasets"]],
            "exit_code": exit_code,
        }
        print(json.dumps(serializable, indent=2))
        return exit_code

    if args.check:
        if exit_code == 0:
            print(
                f"NOTICES check passed: {counts['total_dependencies']} dependencies, "
                f"{counts['datasets']} datasets, {counts['manual_review']} manual-review packages."
            )
        else:
            print(
                "NOTICES is missing or out of date! Regenerate with: python scripts/generate_notices.py",
                file=sys.stderr,
            )
            if diff_preview:
                print(diff_preview, file=sys.stderr)
    else:
        print(
            f"Generated NOTICES ({counts['total_dependencies']} dependencies, "
            f"{counts['datasets']} datasets, {counts['manual_review']} requiring manual review)."
        )

    for dep in context["manual_review_dependencies"]:
        print(
            f"[MANUAL REVIEW] {dep.ecosystem}:{dep.name} ({dep.version}) -> {dep.license}",
            file=sys.stderr,
        )

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
