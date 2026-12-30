"""Post-deploy visual smoke suite manifest and diff-threshold helpers.

Defines curated preview-deploy routes across categories (homepage, dashboard,
workspace, tools, reports), evaluates screenshot diff percentages against
configured thresholds, and tracks quarantined flaky snapshots.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Set


@dataclass(frozen=True)
class VisualSmokeTarget:
    """Single route target included in the preview-deploy visual smoke suite."""

    target_id: str
    path: str
    category: str
    max_diff_pct: float = 0.5
    viewport: str = "1280x720"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


PREVIEW_SMOKE_TARGETS: List[VisualSmokeTarget] = [
    VisualSmokeTarget("home", "/", "landing", 0.3),
    VisualSmokeTarget("demo_dashboard", "/dashboard/demo-sample-analysis", "dashboard", 0.5),
    VisualSmokeTarget("companies", "/companies", "applications", 0.5),
    VisualSmokeTarget("jobs", "/jobs", "applications", 0.5),
    VisualSmokeTarget("coding_practice", "/coding-practice", "practice", 0.8),
]


def evaluate_visual_smoke_run(
    observed_diffs: Dict[str, float],
    quarantined_ids: Set[str] | None = None,
) -> Dict[str, Any]:
    """Evaluate screenshot diff percentages against per-target thresholds."""
    quarantine = {qid.strip().lower() for qid in (quarantined_ids or set())}
    failures: List[Dict[str, Any]] = []
    quarantined: List[str] = []
    passed: List[str] = []

    for target in PREVIEW_SMOKE_TARGETS:
        diff_pct = float(observed_diffs.get(target.target_id, 0.0))
        if target.target_id.lower() in quarantine:
            quarantined.append(target.target_id)
            continue
        if diff_pct > target.max_diff_pct:
            failures.append(
                {
                    "target_id": target.target_id,
                    "path": target.path,
                    "diff_pct": round(diff_pct, 3),
                    "threshold_pct": target.max_diff_pct,
                }
            )
        else:
            passed.append(target.target_id)

    return {
        "ok": len(failures) == 0,
        "passed_count": len(passed),
        "failure_count": len(failures),
        "quarantined": sorted(quarantined),
        "failures": failures,
    }
