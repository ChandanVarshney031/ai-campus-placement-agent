"""Console-error budget evaluation and benign-noise filter helpers.

Classifies captured browser console messages into actionable errors vs
known-benign noise for E2E CI gating.
"""

from __future__ import annotations

from typing import Any, Dict, List


BENIGN_SUBSTRINGS = (
    "favicon.ico",
    "ResizeObserver loop",
    "extension://",
)


def evaluate_console_budget(
    errors: List[str],
    max_errors: int = 0,
) -> Dict[str, Any]:
    """Filter benign noise and check remaining console errors against budget."""
    actionable: List[str] = []
    ignored: List[str] = []
    for msg in errors:
        text = str(msg or "").strip()
        if not text:
            continue
        if any(marker.lower() in text.lower() for marker in BENIGN_SUBSTRINGS):
            ignored.append(text)
        else:
            actionable.append(text)
    return {
        "ok": len(actionable) <= max(0, int(max_errors)),
        "actionable_count": len(actionable),
        "ignored_count": len(ignored),
        "actionable_errors": actionable,
    }
