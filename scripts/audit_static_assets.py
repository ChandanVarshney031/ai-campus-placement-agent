#!/usr/bin/env python3
"""Audit raw vs gzip sizes for static/js and static/css assets (#2783)."""

from __future__ import annotations

import gzip
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"


def main() -> int:
    rows: list[tuple[int, int, str]] = []
    for sub in ("js", "css"):
        folder = STATIC / sub
        if not folder.exists():
            continue
        for p in sorted(folder.rglob(f"*.{sub}")):
            raw = p.read_bytes()
            gz = gzip.compress(raw, compresslevel=6)
            rows.append((len(raw), len(gz), p.relative_to(ROOT).as_posix()))

    total_raw = sum(r[0] for r in rows)
    total_gz = sum(r[1] for r in rows)
    print(f"Static assets: {len(rows)} files | raw={total_raw/1024:.1f} KB | gzip={total_gz/1024:.1f} KB")
    for raw_b, gz_b, rel in sorted(rows, reverse=True)[:10]:
        print(f"  - {rel}: raw={raw_b/1024:.1f} KB, gzip={gz_b/1024:.1f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
