"""Double-submit guard state and visual feedback configuration helper."""
from __future__ import annotations

from typing import Dict


def build_submit_feedback_state(
    idle_label: str = "Submit",
    busy_label: str = "Submitting...",
) -> Dict[str, object]:
    return {
        "idle_label": idle_label,
        "busy_label": busy_label,
        "disable_on_submit": True,
        "show_spinner": True,
        "aria_busy": True,
    }
