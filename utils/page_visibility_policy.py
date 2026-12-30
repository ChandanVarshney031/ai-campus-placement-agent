"""Page-visibility policy helper for pausing timers, polls, and animations."""
from __future__ import annotations

from typing import Dict


def compute_visibility_policy(is_hidden: bool, base_poll_ms: int = 15000) -> Dict[str, object]:
    return {
        "page_hidden": is_hidden,
        "pause_animations": is_hidden,
        "pause_timers": is_hidden,
        "poll_interval_ms": 0 if is_hidden else max(1000, base_poll_ms),
    }
