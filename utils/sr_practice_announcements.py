"""Screen-reader announcement payload builder for practice flows.

Generates polite/assertive ARIA live-region messages for timers, scores,
and question feedback in timed drills.
"""

from __future__ import annotations

from typing import Dict


def build_sr_announcement(
    event_type: str,
    detail: str,
) -> Dict[str, str]:
    """Return an ARIA live-region announcement dict for screen readers."""
    ev = (event_type or "").strip().lower()
    priority = "assertive" if ev in ("time_expired", "error") else "polite"
    return {
        "event_type": ev or "info",
        "aria_live": priority,
        "message": (detail or "").strip(),
    }
