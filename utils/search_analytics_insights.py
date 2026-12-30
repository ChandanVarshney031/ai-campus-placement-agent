"""Search analytics aggregation helpers for query-pattern insights."""
from __future__ import annotations

from collections import Counter
from typing import Dict, Iterable, List


def analyze_search_logs(events: Iterable[Dict[str, object]], top_n: int = 10) -> Dict[str, object]:
    query_counts: Counter[str] = Counter()
    zero_result_queries: Counter[str] = Counter()
    total = 0
    clicks = 0

    for ev in events:
        total += 1
        q = str(ev.get("query") or "").strip().lower()
        if q:
            query_counts[q] += 1
            if int(ev.get("result_count") or 0) == 0:
                zero_result_queries[q] += 1
        if ev.get("clicked"):
            clicks += 1

    ctr = round((clicks / total) * 100.0, 2) if total > 0 else 0.0
    return {
        "total_searches": total,
        "click_through_rate_pct": ctr,
        "top_queries": [{"query": q, "count": c} for q, c in query_counts.most_common(top_n)],
        "zero_result_queries": [{"query": q, "count": c} for q, c in zero_result_queries.most_common(top_n)],
    }
