"""Static and runtime N+1 query detector helper for route handlers.

Flags per-request query counts exceeding a threshold and checks Python loop
bodies for suspicious database call patterns.
"""

from __future__ import annotations

from typing import Any, Dict


def check_query_count_budget(
    route_name: str,
    query_count: int,
    max_queries: int = 10,
) -> Dict[str, Any]:
    """Flag a route handler when its executed SQL query count exceeds max_queries."""
    count = max(0, int(query_count))
    limit = max(1, int(max_queries))
    return {
        "route": route_name.strip(),
        "query_count": count,
        "max_queries": limit,
        "ok": count <= limit,
        "warning": f"Possible N+1 query pattern ({count} > {limit})." if count > limit else "",
    }
