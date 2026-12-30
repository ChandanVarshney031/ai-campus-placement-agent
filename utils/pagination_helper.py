"""Consistent pagination metadata helper for list and table endpoints."""
from __future__ import annotations

import math
from typing import Dict, List, TypeVar

T = TypeVar("T")


def paginate_items(items: List[T], page: int = 1, per_page: int = 20) -> Dict[str, object]:
    safe_per_page = max(1, min(100, per_page))
    total = len(items)
    total_pages = max(1, math.ceil(total / safe_per_page))
    safe_page = max(1, min(page, total_pages))
    start = (safe_page - 1) * safe_per_page
    end = start + safe_per_page
    return {
        "items": items[start:end],
        "page": safe_page,
        "per_page": safe_per_page,
        "total": total,
        "total_pages": total_pages,
        "has_next": safe_page < total_pages,
        "has_prev": safe_page > 1,
    }
