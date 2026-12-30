"""Friendly HTTP 429 rate-limit response context with Retry-After countdown.

Provides humane messages and helpful fallback links when campus Wi-Fi NAT or
burst limits trigger a 429 response.
"""

from __future__ import annotations

from typing import Any, Dict


def build_rate_limit_context(
    retry_after_seconds: int = 30,
    scope: str = "user",
) -> Dict[str, Any]:
    """Build a friendly 429 context payload with Retry-After countdown metadata."""
    wait = max(1, int(retry_after_seconds))
    return {
        "status_code": 429,
        "scope": scope.strip().lower(),
        "retry_after_seconds": wait,
        "title": "You're moving fast — take a short breather",
        "message": f"We paused requests temporarily to keep things smooth. Please retry in {wait}s.",
        "alternative_links": [
            {"label": "Browse Company Prep Guides", "url": "/companies"},
            {"label": "Back to Dashboard", "url": "/dashboard"},
        ],
    }
