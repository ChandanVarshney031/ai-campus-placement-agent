"""Schema version assertion helper for SQLite/Postgres migration checks.

Verifies the runtime database schema version matches the expected version.
"""

from __future__ import annotations

from typing import Dict


def assert_schema_version(current_version: int, expected_version: int) -> Dict[str, object]:
    """Compare current and expected schema versions and report readiness."""
    cur = int(current_version)
    exp = int(expected_version)
    return {
        "current_version": cur,
        "expected_version": exp,
        "up_to_date": cur == exp,
        "message": "Schema up to date." if cur == exp else f"Schema mismatch: current={cur}, expected={exp}.",
    }
