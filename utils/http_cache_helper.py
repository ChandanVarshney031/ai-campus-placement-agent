"""HTTP Cache-Control and ETag helper for public endpoints (#2781)."""

from __future__ import annotations

import hashlib
from typing import Mapping


def compute_etag(payload_bytes: bytes, *, weak: bool = True) -> str:
    """Computes an HTTP ETag header value from serialized response bytes."""
    digest = hashlib.sha256(payload_bytes).hexdigest()[:16]
    return f'W/"{digest}"' if weak else f'"{digest}"'


def is_not_modified(request_headers: Mapping[str, str], etag: str) -> bool:
    """Checks `If-None-Match` against the computed `etag`."""
    inm = str(request_headers.get("If-None-Match") or "").strip()
    if not inm or not etag:
        return False
    return inm == "*" or etag in {tag.strip() for tag in inm.split(",")}


def public_cache_control(*, max_age: int = 300, stale_while_revalidate: int = 600) -> str:
    """Builds a CDN-friendly public Cache-Control header value."""
    return f"public, max-age={max(0, int(max_age))}, stale-while-revalidate={max(0, int(stale_while_revalidate))}"
