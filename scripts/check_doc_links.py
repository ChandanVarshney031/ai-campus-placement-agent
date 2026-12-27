"""
Internal Documentation Link & Route Checker.
============================================
Scans markdown documentation (`README.md`, `CONTRIBUTING.md`, `docs/**/*.md`)
for broken internal file/route links, reporting the exact source file, line
number, and target.

External links (`http://`, `https://`, `mailto:`) are tracked separately and
never cause internal documentation checks to fail due to external outages.

Usage:
    python scripts/check_doc_links.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LINK_PATTERN = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
EXTERNAL_SCHEMES = ("http://", "https://", "mailto:", "tel:")


def iter_markdown_files(root: Path = PROJECT_ROOT) -> List[Path]:
    files: List[Path] = []
    for name in ("README.md", "CONTRIBUTING.md"):
        candidate = root / name
        if candidate.is_file():
            files.append(candidate)
    docs_dir = root / "docs"
    if docs_dir.is_dir():
        files.extend(sorted(docs_dir.rglob("*.md")))
    return files


def check_internal_links(root: Path = PROJECT_ROOT) -> Tuple[List[Dict[str, str]], int]:
    """
    Checks all internal markdown links in documentation files.
    Returns (broken_internal_links, external_link_count).
    """
    broken: List[Dict[str, str]] = []
    external_count = 0

    for md_file in iter_markdown_files(root):
        in_code_block = False
        lines = md_file.read_text(encoding="utf-8", errors="replace").splitlines()
        for lineno, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("```"):
                in_code_block = not in_code_block
                continue
            if in_code_block:
                continue

            for match in LINK_PATTERN.finditer(line):
                raw_target = match.group(1).strip()
                if not raw_target or raw_target.startswith("#"):
                    continue
                if raw_target.lower().startswith(EXTERNAL_SCHEMES):
                    external_count += 1
                    continue

                path_part = raw_target.split("#", 1)[0].split("?", 1)[0].strip()
                if not path_part:
                    continue

                if path_part.startswith("/"):
                    resolved = root / path_part.lstrip("/")
                else:
                    resolved = (md_file.parent / path_part).resolve()

                if not resolved.exists():
                    broken.append({
                        "source": str(md_file.relative_to(root)),
                        "line": str(lineno),
                        "target": raw_target,
                    })

    return broken, external_count


def main() -> int:
    broken, external_count = check_internal_links(PROJECT_ROOT)
    if broken:
        print(f"[FAIL] Found {len(broken)} broken internal documentation link(s):")
        for item in broken:
            print(f"  - {item['source']}:{item['line']} -> {item['target']}")
        print(f"[INFO] Skipped {external_count} external link(s) (checked separately).")
        return 1

    print(f"[PASS] All internal documentation links are valid ({external_count} external link(s) skipped).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
