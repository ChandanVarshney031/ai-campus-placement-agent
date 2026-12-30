"""Gap-explanation coach for framing career or academic breaks in interviews."""
from __future__ import annotations

from typing import Dict


def build_gap_response(reason: str, duration_months: int, learning_activity: str) -> Dict[str, object]:
    months = max(1, duration_months)
    script = (
        f"I took a {months}-month break primarily for {reason.strip()}. "
        f"During that time, I stayed sharp by {learning_activity.strip()}. "
        "I'm now fully ready to focus and contribute in a full-time role."
    )
    return {
        "duration_months": months,
        "suggested_response": script,
        "tips": [
            "Keep the explanation brief and matter-of-fact.",
            "Highlight concrete skills or projects completed during the break.",
            "Pivot smoothly back to why you are excited about this role.",
        ],
    }
