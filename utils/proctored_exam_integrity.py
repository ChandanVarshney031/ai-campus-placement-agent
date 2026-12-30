"""Proctored certification exam integrity telemetry and revocation helpers.

Computes attempt integrity scores from tab-switch and clipboard telemetry and
flags high-risk attempts for human review or revocation.
"""

from __future__ import annotations

from typing import Any, Dict


def evaluate_attempt_integrity(
    tab_switches: int,
    fullscreen_exits: int,
    clipboard_events: int,
    review_threshold: float = 70.0,
) -> Dict[str, Any]:
    """Score proctoring integrity (0-100) and flag attempts needing review."""
    penalty = (
        max(0, int(tab_switches)) * 8.0
        + max(0, int(fullscreen_exits)) * 10.0
        + max(0, int(clipboard_events)) * 6.0
    )
    score = round(max(0.0, min(100.0, 100.0 - penalty)), 2)
    flagged = score < float(review_threshold)
    return {
        "integrity_score": score,
        "flagged_for_review": flagged,
        "status": "flagged" if flagged else "clear",
    }
