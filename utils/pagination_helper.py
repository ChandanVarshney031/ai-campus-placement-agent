"""Reusable bounded pagination helper for list endpoints (#2784)."""

from __future__ import annotations

from typing import Any, Sequence

DEFAULT_PER_PAGE = 20
MAX_PER_PAGE = 100


def parse_pagination_args(raw_page: Any = 1, raw_per_page: Any = DEFAULT_PER_PAGE, *, max_per_page: int = MAX_PER_PAGE) -> tuple[int, int]:
    """Parses and clamps pagination arguments safely."""
    try:
        page = max(1, int(raw_page))
    except (TypeError, ValueError):
        page = 1
    try:
        per_page = max(1, min(max_per_page, int(raw_per_page)))
    except (TypeError, ValueError):
        per_page = DEFAULT_PER_PAGE
    return page, per_page


def paginate_sequence(items: Sequence[Any], *, page: int = 1, per_page: int = DEFAULT_PER_PAGE) -> dict[str, Any]:
    """Slices a sequence and returns items alongside standard pagination metadata."""
    page, per_page = parse_pagination_args(page, per_page)
    total = len(items)
    total_pages = max(1, (total + per_page - 1) // per_page)
    start = (page - 1) * per_page
    end = start + per_page
    return {
        "items": list(items[start:end]),
        "page": page,
        "per_page": per_page,
        "total": total,
        "total_pages": total_pages,
        "has_next": page < total_pages,
        "has_prev": page > 1,
    }
