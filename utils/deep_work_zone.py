"""Deep-work zone configuration for distraction blocking and ambient sound presets."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


AMBIENT_PRESETS = ("rain", "lofi", "brown_noise", "library", "silence")


@dataclass
class DeepWorkZone:
    duration_minutes: int = 50
    ambient_sound: str = "rain"
    blocked_sites: List[str] = field(default_factory=lambda: ["youtube.com", "reddit.com", "x.com"])

    def config(self) -> Dict[str, object]:
        sound = self.ambient_sound if self.ambient_sound in AMBIENT_PRESETS else "silence"
        return {
            "duration_minutes": max(15, self.duration_minutes),
            "ambient_sound": sound,
            "blocked_sites": list(self.blocked_sites),
            "notifications_muted": True,
        }
