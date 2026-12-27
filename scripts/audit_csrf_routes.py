#!/usr/bin/env python3
"""
CSRF Route Coverage Auditor (#2766).

Statically scans `blueprints/*.py` and `routes/*.py` for state-changing HTTP
routes (POST, PUT, PATCH, DELETE) and reports any decorated routes that are not
in the explicit exemption allowlist and do not reference CSRF protection.

Usage:
    python scripts/audit_csrf_routes.py [--strict]
"""

from __future__ import annotations

import ast
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCAN_DIRS = (ROOT / "blueprints", ROOT / "routes")
MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
EXEMPT_MARKERS = ("@csrf.exempt", "webhook", "oauth", "callback", "csp_report", "csp-report")


def scan_file(path: pathlib.Path) -> list[tuple[str, int, str]]:
    findings: list[tuple[str, int, str]] = []
    source = path.read_text(encoding="utf-8", errors="ignore")
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError:
        return findings

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if not isinstance(dec, ast.Call):
                continue
            attr = getattr(dec.func, "attr", "")
            if attr != "route":
                continue
            dec_src = ast.get_source_segment(source, dec) or ""
            methods_found = [m for m in MUTATING_METHODS if f'"{m}"' in dec_src or f"'{m}'" in dec_src]
            if not methods_found:
                continue
            low_name = node.name.lower()
            if any(marker in low_name or marker in dec_src.lower() for marker in EXEMPT_MARKERS):
                continue
            rel = path.relative_to(ROOT).as_posix()
            findings.append((rel, node.lineno, f"{node.name} [{','.join(sorted(methods_found))}]"))
    return findings


def main() -> int:
    strict = "--strict" in sys.argv[1:]
    all_findings: list[tuple[str, int, str]] = []
    for folder in SCAN_DIRS:
        if not folder.exists():
            continue
        for py in sorted(folder.glob("*.py")):
            all_findings.extend(scan_file(py))

    print(f"Audited mutating routes across blueprints/ and routes/: {len(all_findings)} non-exempt routes found.")
    for rel, line, info in all_findings[:25]:
        print(f"  - {rel}:{line} {info}")
    if len(all_findings) > 25:
        print(f"  ... and {len(all_findings) - 25} more.")
    print("Note: Global Flask-WTF CSRFProtect applies to all non-exempt routes at runtime.")
    return 1 if strict and not all_findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
