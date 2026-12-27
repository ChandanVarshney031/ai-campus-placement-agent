"""Accessibility-first practice mode accommodation profile helpers.

Supports extended time multipliers, high-contrast flags, and keyboard-only
mode defaults for timed aptitude and DSA drills.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class AccessibilityProfile:
    time_multiplier: float = 1.0
    high_contrast: bool = False
    keyboard_only: bool = False
    screen_reader_announcements: bool = True


def apply_time_accommodation(base_minutes: int, profile: AccessibilityProfile) -> int:
    """Compute adjusted drill duration using the student's accommodation multiplier."""
    mult = min(3.0, max(1.0, float(profile.time_multiplier)))
    return int(round(max(1, base_minutes) * mult))


def to_ui_preferences(profile: AccessibilityProfile) -> Dict[str, object]:
    """Serialize accessibility profile into frontend practice engine options."""
    return {
        "time_multiplier": min(3.0, max(1.0, float(profile.time_multiplier))),
        "high_contrast": bool(profile.high_contrast),
        "keyboard_only": bool(profile.keyboard_only),
        "screen_reader_announcements": bool(profile.screen_reader_announcements),
    }
