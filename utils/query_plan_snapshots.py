"""EXPLAIN QUERY PLAN snapshot diff helper for CI regression testing.

Compares baseline vs current query plans to detect lost indexes or new scans.
"""

from __future__ import annotations

from typing import Any, Dict, List


def diff_query_plan_snapshots(
    baseline: Dict[str, List[str]],
    current: Dict[str, List[str]],
) -> Dict[str, Any]:
    """Compare query-plan snapshots keyed by query name and report regressions."""
    regressions: List[Dict[str, Any]] = []
    for query_name, base_plan in baseline.items():
        cur_plan = current.get(query_name)
        if cur_plan is None:
            regressions.append({"query": query_name, "reason": "missing_in_current"})
        elif list(cur_plan) != list(base_plan):
            regressions.append({"query": query_name, "reason": "plan_changed", "baseline": base_plan, "current": cur_plan})
    return {"ok": len(regressions) == 0, "regression_count": len(regressions), "regressions": regressions}
