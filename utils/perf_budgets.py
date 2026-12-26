"""Per-route-category Lighthouse performance budget definitions and checks.

Defines tailored LCP/CLS/TBT budgets for public landing pages, interactive
tool pages, and report pages.
"""

from __future__ import annotations

from typing import Dict, List


ROUTE_BUDGETS: Dict[str, Dict[str, float]] = {
    "landing": {"lcp_ms": 2500.0, "cls": 0.10, "tbt_ms": 200.0},
    "tool": {"lcp_ms": 3500.0, "cls": 0.15, "tbt_ms": 350.0},
    "report": {"lcp_ms": 4000.0, "cls": 0.15, "tbt_ms": 400.0},
}


def check_performance_budget(
    category: str,
    lcp_ms: float,
    cls: float,
    tbt_ms: float,
) -> Dict[str, object]:
    """Check observed Web Vitals against the budget for the given route category."""
    budget = ROUTE_BUDGETS.get(category.lower(), ROUTE_BUDGETS["tool"])
    violations: List[str] = []
    if lcp_ms > budget["lcp_ms"]:
        violations.append(f"LCP {lcp_ms}ms > {budget['lcp_ms']}ms")
    if cls > budget["cls"]:
        violations.append(f"CLS {cls} > {budget['cls']}")
    if tbt_ms > budget["tbt_ms"]:
        violations.append(f"TBT {tbt_ms}ms > {budget['tbt_ms']}ms")
    return {
        "category": category,
        "within_budget": len(violations) == 0,
        "violations": violations,
    }
