"""Faceted search builder with dynamic facet discovery and filtering."""
from __future__ import annotations

from collections import Counter
from typing import Dict, Iterable, List


def build_faceted_results(
    items: Iterable[Dict[str, object]],
    facet_fields: List[str],
    selected_filters: Dict[str, str] | None = None,
) -> Dict[str, object]:
    filters = {k: v.strip().lower() for k, v in (selected_filters or {}).items() if v.strip()}
    matched: List[Dict[str, object]] = []
    for item in items:
        ok = True
        for fk, fv in filters.items():
            if str(item.get(fk, "")).strip().lower() != fv:
                ok = False
                break
        if ok:
            matched.append(item)

    facets: Dict[str, Dict[str, int]] = {}
    for field in facet_fields:
        counts = Counter(str(item.get(field) or "").strip() for item in matched if item.get(field))
        facets[field] = dict(counts.most_common())

    return {"total": len(matched), "results": matched, "facets": facets}
