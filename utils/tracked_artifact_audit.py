"""Git-tracked artifact auditor to prevent committed secrets or databases.

Checks a list of tracked file paths against forbidden patterns (.env, *.db,
instance/, uploads/).
"""

from __future__ import annotations

from typing import Dict, Iterable, List


FORBIDDEN_PREFIXES = ("instance/", "uploads/")
FORBIDDEN_SUFFIXES = (".db", ".sqlite", ".sqlite3")
FORBIDDEN_NAMES = (".env",)


def audit_tracked_files(paths: Iterable[str]) -> Dict[str, object]:
    """Flag tracked file paths that match forbidden secret or artifact patterns."""
    flagged: List[str] = []
    for raw in paths:
        norm = raw.replace("\\", "/").strip()
        name = norm.rsplit("/", 1)[-1]
        if (
            name in FORBIDDEN_NAMES
            or norm.startswith(FORBIDDEN_PREFIXES)
            or norm.endswith(FORBIDDEN_SUFFIXES)
        ):
            flagged.append(norm)
    return {
        "ok": len(flagged) == 0,
        "flagged_count": len(flagged),
        "flagged_files": sorted(flagged),
    }
