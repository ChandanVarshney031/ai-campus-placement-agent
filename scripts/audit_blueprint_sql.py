#!/usr/bin/env python3
"""Detect direct SQL / sqlite3 usage inside blueprints/ (#2786)."""

from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
BLUEPRINTS = ROOT / "blueprints"
SQL_PATTERN = re.compile(r"\b(import\s+sqlite3|cursor\.execute|\.execute\s*\(\s*[\"']\s*(SELECT|INSERT|UPDATE|DELETE))", re.IGNORECASE)


def main() -> int:
    strict = "--strict" in sys.argv[1:]
    hits: list[str] = []
    if BLUEPRINTS.exists():
        for py in sorted(BLUEPRINTS.glob("*.py")):
            for lineno, line in enumerate(py.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
                if SQL_PATTERN.search(line):
                    hits.append(f"{py.relative_to(ROOT).as_posix()}:{lineno}: {line.strip()}")
    print(f"Direct SQL matches in blueprints/: {len(hits)}")
    for h in hits[:25]:
        print(f"  - {h}")
    return 1 if strict and hits else 0


if __name__ == "__main__":
    raise SystemExit(main())
