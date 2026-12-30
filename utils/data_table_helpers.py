"""Reusable data-table sorting, pagination, and mobile card fallback helpers.

Provides deterministic column sorting, bounded pagination slices, and
mobile-friendly card-row conversion for tracker, history, and leaderboard tables.
"""

from __future__ import annotations

from typing import Any, Dict, List


def sort_table_rows(
    rows: List[Dict[str, Any]],
    sort_key: str,
    descending: bool = False,
) -> List[Dict[str, Any]]:
    """Sort table row dicts by sort_key while handling missing values safely."""
    def _key(row: Dict[str, Any]) -> Any:
        val = row.get(sort_key)
        if val is None:
            return (1, "")
        if isinstance(val, (int, float)):
            return (0, val)
        return (0, str(val).lower())

    return sorted(rows, key=_key, reverse=descending)


def paginate_rows(
    rows: List[Dict[str, Any]],
    page: int = 1,
    page_size: int = 20,
) -> Dict[str, Any]:
    """Slice rows into a paginated response with total-page metadata."""
    size = max(1, int(page_size))
    total = len(rows)
    total_pages = max(1, (total + size - 1) // size)
    current = min(total_pages, max(1, int(page)))
    start = (current - 1) * size
    return {
        "page": current,
        "page_size": size,
        "total_items": total,
        "total_pages": total_pages,
        "items": rows[start : start + size],
    }
