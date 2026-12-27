#!/usr/bin/env python3
"""
Standalone CLI runner that discovers all GET routes across standalone Flask
Blueprints and verifies HTTP 200 responses with non-empty HTML/JSON bodies
in a single command.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.blueprint_smoke_runner import (  # noqa: E402
    BlueprintSmokeError,
    render_blueprint_smoke_markdown,
    run_blueprint_smoke_suite,
)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Discover all static GET routes across standalone Blueprints and verify "
            "HTTP 200 responses and non-empty HTML/JSON bodies."
        )
    )
    parser.add_argument(
        "--blueprints-dir",
        type=Path,
        default=Path("blueprints"),
        help="Path to the Blueprints directory (defaults to ./blueprints).",
    )
    parser.add_argument(
        "--out-md",
        type=Path,
        default=None,
        help="Optional output path to write the Markdown smoke-test report.",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=None,
        help="Optional output path to write the JSON smoke-test report.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Print JSON report to stdout instead of Markdown.",
    )

    args = parser.parse_args(argv)
    try:
        report = run_blueprint_smoke_suite(blueprints_dir=args.blueprints_dir)
    except BlueprintSmokeError as exc:
        print(f"Error: {exc.message}", file=sys.stderr)
        return 2

    md_text = render_blueprint_smoke_markdown(report)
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