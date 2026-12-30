"""Minimum touch-target size (44x44px) audit helper."""
from __future__ import annotations

from typing import Dict


def check_touch_target(width_px: float, height_px: float, min_px: float = 44.0) -> Dict[str, object]:
    ok = width_px >= min_px and height_px >= min_px
    return {
        "width_px": width_px,
        "height_px": height_px,
        "min_px": min_px,
        "compliant": ok,
    }
