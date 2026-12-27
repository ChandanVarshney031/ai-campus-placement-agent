"""Edge caching Cache-Control header builder for public vs authenticated routes.

Ensures authenticated responses are never cached by shared CDN edges while
public reference pages can use safe s-maxage caching.
"""

from __future__ import annotations

from typing import Dict


def build_cache_headers(
    is_authenticated: bool,
    public_max_age: int = 300,
    stale_while_revalidate: int = 60,
) -> Dict[str, str]:
    """Return safe Cache-Control headers for the given auth state."""
    if is_authenticated:
        return {"Cache-Control": "private, no-store, max-age=0"}
    max_age = max(0, int(public_max_age))
    swr = max(0, int(stale_while_revalidate))
    return {
        "Cache-Control": f"public, s-maxage={max_age}, stale-while-revalidate={swr}"
    }
