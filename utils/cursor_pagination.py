"""Cursor pagination and standardized list-response envelope helpers.

Wraps list endpoint results into a uniform {data, next_cursor, has_more} shape
using URL-safe base64 cursors.
"""

from __future__ import annotations

import base64
from typing import Any, Dict, List, Optional


def encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(max(0, int(offset))).encode("ascii")).decode("ascii").rstrip("=")


def decode_cursor(cursor: Optional[str]) -> int:
    if not cursor or not cursor.strip():
        return 0
    padded = cursor.strip() + "=" * (-len(cursor.strip()) % 4)
    try:
        return max(0, int(base64.urlsafe_b64decode(padded.encode("ascii")).decode("ascii")))
    except (ValueError, UnicodeDecodeError):
        return 0


def paginate_envelope(
    items: List[Any],
    cursor: Optional[str] = None,
    limit: int = 20,
) -> Dict[str, Any]:
    """Return a standardized cursor-paginated API response envelope."""
    size = max(1, min(100, int(limit)))
    start = decode_cursor(cursor)
    page_items = items[start : start + size]
    next_offset = start + len(page_items)
    has_more = next_offset < len(items)
    return {
        "data": page_items,
        "next_cursor": encode_cursor(next_offset) if has_more else None,
        "has_more": has_more,
        "total": len(items),
    }
