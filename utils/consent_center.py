"""Per-purpose consent management and banner deduplication helpers.

Stores normalized consent preferences for AI processing, analytics, and
notifications, and deduplicates stacked UI banners by priority.
"""

from __future__ import annotations

from typing import Dict, List


CONSENT_PURPOSES = ("ai_processing", "analytics", "notifications", "data_retention")


def normalize_consent_state(raw: Dict[str, object]) -> Dict[str, bool]:
    """Return a normalized boolean consent map for all supported purposes."""
    return {purpose: bool(raw.get(purpose, False)) for purpose in CONSENT_PURPOSES}


def select_primary_banner(banners: List[Dict[str, object]]) -> Dict[str, object] | None:
    """Return the single highest-priority active banner to avoid stacked notices."""
    active = [b for b in banners if b.get("active", True)]
    if not active:
        return None
    active.sort(key=lambda b: -int(b.get("priority", 0)))
    return active[0]
