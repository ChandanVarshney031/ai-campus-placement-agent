"""WhatsApp/SMS digest channel formatting and quiet-hours gating helpers.

Respects user opt-in and quiet hours before dispatching drive alerts.
"""

from __future__ import annotations

from typing import Dict


def can_send_message(
    opted_in: bool,
    current_hour_local: int,
    quiet_start: int = 22,
    quiet_end: int = 7,
) -> Dict[str, object]:
    """Check whether a WhatsApp/SMS nudge can be sent at the given local hour."""
    if not opted_in:
        return {"allowed": False, "reason": "opted_out"}
    hour = int(current_hour_local) % 24
    in_quiet = (hour >= quiet_start or hour < quiet_end) if quiet_start > quiet_end else (quiet_start <= hour < quiet_end)
    if in_quiet:
        return {"allowed": False, "reason": "quiet_hours"}
    return {"allowed": True, "reason": "ok"}
