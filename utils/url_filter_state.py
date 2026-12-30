"""Persistent URL query-param serializer/parser for data-table filters.

Makes tracker, history, job board, and leaderboard filter views shareable and
bookmarkable with deterministic query strings.
"""

from __future__ import annotations

from typing import Dict, Iterable, List
from urllib.parse import parse_qs, urlencode


def serialize_filter_state(
    filters: Dict[str, object],
    allowed_keys: Iterable[str] | None = None,
) -> str:
    """Serialize non-empty filter values into a sorted URL query string."""
    allow = {k.strip() for k in allowed_keys} if allowed_keys is not None else None
    pairs: List[tuple[str, str]] = []
    for key in sorted(filters.keys()):
        if allow is not None and key not in allow:
            continue
        raw = filters[key]
        if raw is None:
            continue
        text = str(raw).strip()
        if text:
            pairs.append((key, text))
    return urlencode(pairs)


def parse_filter_state(
    query_string: str,
    defaults: Dict[str, str] | None = None,
    allowed_keys: Iterable[str] | None = None,
) -> Dict[str, str]:
    """Parse a URL query string into a flat filter dict merged with defaults."""
    allow = {k.strip() for k in allowed_keys} if allowed_keys is not None else None
    result: Dict[str, str] = dict(defaults or {})
    parsed = parse_qs(query_string.lstrip("?"), keep_blank_values=False)
    for key, values in parsed.items():
        if allow is not None and key not in allow:
            continue
        if values and values[0].strip():
            result[key] = values[0].strip()
    return result


def build_shareable_view_url(
    base_path: str,
    filters: Dict[str, object],
    allowed_keys: Iterable[str] | None = None,
) -> str:
    """Combine a route path with serialized filter query parameters."""
    qs = serialize_filter_state(filters, allowed_keys=allowed_keys)
    path = base_path.strip() or "/"
    return f"{path}?{qs}" if qs else path
