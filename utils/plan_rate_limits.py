"""Per-plan and per-endpoint rate-limit policy lookup and quota header builder.

Defines daily analysis quotas across Free/Pro/Institution tiers and formats
standard X-RateLimit-* response headers.
"""

from __future__ import annotations

from typing import Dict


PLAN_DAILY_LIMITS: Dict[str, Dict[str, int]] = {
    "free": {"analyze": 10, "mock_interview": 2, "default": 120},
    "pro": {"analyze": 100, "mock_interview": 30, "default": 600},
    "institution": {"analyze": 500, "mock_interview": 100, "default": 2000},
}


def get_plan_rate_limit(plan: str, endpoint: str = "default") -> int:
    """Return daily request limit for the given plan and endpoint key."""
    tier = PLAN_DAILY_LIMITS.get((plan or "free").strip().lower(), PLAN_DAILY_LIMITS["free"])
    return int(tier.get((endpoint or "default").strip().lower(), tier["default"]))


def build_quota_headers(limit: int, used: int, reset_seconds: int = 3600) -> Dict[str, str]:
    """Build standard rate-limit quota headers for API responses."""
    remaining = max(0, int(limit) - max(0, int(used)))
    return {
        "X-RateLimit-Limit": str(max(0, int(limit))),
        "X-RateLimit-Remaining": str(remaining),
        "Retry-After": str(max(1, int(reset_seconds))) if remaining == 0 else "0",
    }
