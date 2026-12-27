#!/usr/bin/env python3
"""
Standalone zero-dependency CLI & CI linter scanning `templates/*.html` for:
  - <html lang="...">
  - <main> landmark
  - Non-empty <title>
  - aria-live status regions
  - Explicit <label for="..."> associations matching form control IDs
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.template_a11y_auditor import (  # noqa: E402
    TemplateA11yAuditorError,
    audit_templates_directory,
    render_a11y_audit_markdown,
)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Scan templates/*.html for <html lang>, <main>, <title>, aria-live regions, "
            "and <label for='...'> associations."
        )
    )
    parser.add_argument(
        "--templates-dir",
        type=Path,
        default=Path("templates"),
        help="Path to the HTML templates directory (defaults to ./templates).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        default=False,
        help="Treat missing aria-live status regions as CI-failing errors instead of warnings.",
    )
    parser.add_argument(
        "--out-md",
        type=Path,
        default=None,
        help="Optional output path to write the Markdown accessibility report.",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=None,
        help="Optional output path to write the JSON accessibility report.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Print JSON report to stdout instead of Markdown.",
    )

    args = parser.parse_args(argv)
    try:
        report = audit_templates_directory(
            templates_dir=args.templates_dir,
            require_aria_live=args.strict,
        )
    except TemplateA11yAuditorError as exc:
        print(f"Error: {exc.message}", file=sys.stderr)
        return 2

    md_text = render_a11y_audit_markdown(report)
    json_text = json.dumps(report, indent=2) + "\n"

    if args.out_md is not None:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(md_text, encoding="utf-8")

    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json_text, encoding="utf-8")

    if args.json:
        print(json_text.strip())
    else:
        print(md_text)

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())