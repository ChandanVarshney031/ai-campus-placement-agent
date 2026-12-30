"""Pre-prompt UX copy and state guidance for camera, mic, and notification permissions."""
from __future__ import annotations

from typing import Dict


PERMISSION_GUIDANCE: Dict[str, Dict[str, str]] = {
    "microphone": {
        "title": "Enable Microphone",
        "reason": "Used only during voice-first HR and GD practice sessions.",
        "fallback": "You can switch to typed answers at any time.",
    },
    "camera": {
        "title": "Enable Camera",
        "reason": "Used for optional mock-interview body language practice.",
        "fallback": "You can complete the mock interview in audio-only mode.",
    },
    "notifications": {
        "title": "Enable Reminders",
        "reason": "Used to alert you before drive deadlines and scheduled mocks.",
        "fallback": "You can still view all reminders inside the dashboard.",
    },
}


def get_permission_prompt_copy(permission: str) -> Dict[str, str]:
    key = permission.strip().lower()
    return dict(PERMISSION_GUIDANCE.get(key, PERMISSION_GUIDANCE["notifications"]))
