"""Reduced-data mode policy respecting Save-Data headers and user preference."""
from __future__ import annotations

from typing import Dict


def should_use_reduced_data(save_data_header: str | None = None, user_pref: bool | None = None) -> Dict[str, object]:
    if user_pref is not None:
        enabled = bool(user_pref)
        source = "user_preference"
    else:
        enabled = (save_data_header or "").strip().lower() == "on"
        source = "save_data_header"
    return {
        "reduced_data": enabled,
        "source": source,
        "disable_autoplay": enabled,
        "defer_heavy_images": enabled,
    }
