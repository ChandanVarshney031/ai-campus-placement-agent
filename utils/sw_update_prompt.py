"""Service worker 'new version available' update prompt state helper."""
from __future__ import annotations

from typing import Dict


def build_sw_update_banner(current_version: str, available_version: str) -> Dict[str, object]:
    has_update = current_version.strip() != available_version.strip()
    return {
        "update_available": has_update,
        "current_version": current_version.strip(),
        "available_version": available_version.strip(),
        "message": f"New version {available_version} is available. Refresh to update." if has_update else "",
    }
