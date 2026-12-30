"""Notice-period and current-job explanation coach for experienced candidates."""
from __future__ import annotations

from typing import Dict


def build_notice_period_script(
    notice_days: int,
    negotiable: bool = True,
    buyout_available: bool = False,
) -> Dict[str, object]:
    days = max(0, notice_days)
    parts = [f"My official notice period is {days} days."]
    if negotiable:
        parts.append("I'm open to discussing an earlier release once my handoff plan is approved.")
    if buyout_available:
        parts.append("A notice-period buyout option is also available if we want to accelerate the start date.")
    return {
        "notice_days": days,
        "negotiable": negotiable,
        "buyout_available": buyout_available,
        "suggested_response": " ".join(parts),
    }
