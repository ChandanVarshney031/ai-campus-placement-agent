#!/usr/bin/env python3
"""
Standalone CLI that introspects registered Flask Blueprint URL rules and
docstrings to emit a standalone OpenAPI 3.0.3 JSON specification file.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from utils.openapi_spec_exporter import (  # noqa: E402
    OpenApiExporterError,
    generate_openapi_spec,
    write_openapi_spec_file,
)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Introspect standalone Flask Blueprint URL rules and docstrings to emit "
            "an OpenAPI 3.0 JSON specification file."
        )
    )
    parser.add_argument(
        "--blueprints-dir",
        type=Path,
        default=Path("blueprints"),
        help="Path to the Blueprints directory (defaults to ./blueprints).",
    )
    parser.add_argument(
        "--title",
        default="AI Campus Placement Agent API",
        help="OpenAPI info.title value.",
    )
    parser.add_argument(
        "--version",
        default="1.0.0",
        help="OpenAPI info.version value.",
    )
    parser.add_argument(
        "--server-url",
        default="http://127.0.0.1:5000",
        help="Base server URL listed under OpenAPI servers[].",
    )
    parser.add_argument(
        "--api-only",
        action="store_true",
        default=False,
        help="Export only `/api/*` routes and omit HTML page routes.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("docs/openapi.json"),
        help="Output JSON file path (default: docs/openapi.json).",
    )
    parser.add_argument(
        "--stdout",
        action="store_true",
        default=False,
        help="Print OpenAPI JSON specification to stdout instead of writing summary.",
    )

    args = parser.parse_args(argv)
    try:
        result = generate_openapi_spec(
            blueprints_dir=args.blueprints_dir,
            title=args.title,
            version=args.version,
            server_url=args.server_url,
            include_html_routes=not args.api_only,
        )
    except OpenApiExporterError as exc:
        print(f"Error: {exc.message}", file=sys.stderr)
        return 2

    spec = result["spec"]
    summary = result["summary"]

    if args.stdout:
        print(json.dumps(spec, indent=2))
    else:
        written = write_openapi_spec_file(args.out, spec)
        print("=== OpenAPI 3.0.3 Specification Export ===")
        print(f"Output File         : {written}")
        print(f"Blueprints Scanned  : {summary['blueprints_scanned']}")
        print(f"Paths / Operations  : {summary['paths_exported']} paths / {summary['operations_exported']} operations")
        if summary["import_errors"]:
            print(f"Import Warnings     : {len(summary['import_errors'])} module(s) skipped")
            for err in summary["import_errors"]:
                print(f"  - {err['file']}: {err['error']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())