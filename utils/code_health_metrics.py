"""Code-health metrics snapshot and threshold evaluation helpers.

Tracks tech-debt indicators (large files, TODO counts, test coverage) over
time and flags regressions against configured budgets.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class HealthSnapshot:
    date: str
    large_file_count: int
    todo_count: int
    coverage_pct: float


def evaluate_health_thresholds(
    snapshot: HealthSnapshot,
    max_large_files: int = 20,
    max_todos: int = 100,
    min_coverage_pct: float = 60.0,
) -> Dict[str, object]:
    """Compare a health snapshot against target thresholds and report warnings."""
    warnings: List[str] = []
    if snapshot.large_file_count > max_large_files:
        warnings.append(
            f"Large files ({snapshot.large_file_count}) exceed budget ({max_large_files})."
        )
    if snapshot.todo_count > max_todos:
        warnings.append(
            f"TODO count ({snapshot.todo_count}) exceeds budget ({max_todos})."
        )
    if snapshot.coverage_pct < min_coverage_pct:
        warnings.append(
            f"Coverage ({snapshot.coverage_pct:.1f}%) below target ({min_coverage_pct:.1f}%)."
        )
    return {
        "date": snapshot.date,
        "healthy": len(warnings) == 0,
        "warnings": warnings,
    }
