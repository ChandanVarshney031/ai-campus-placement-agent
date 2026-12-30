"""Low-bandwidth / 2G data-saver mode detection and asset-budget helpers.

Detects Save-Data headers or slow effective connection types and returns
lightweight text-first rendering flags.
"""

from __future__ import annotations

from typing import Any, Dict


def evaluate_data_saver_mode(
    save_data_header: bool = False,
    effective_type: str = "4g",
    user_toggle: bool | None = None,
) -> Dict[str, Any]:
    """Determine whether low-bandwidth mode should be enabled for a request."""
    if user_toggle is not None:
        enabled = bool(user_toggle)
        reason = "user_override"
    elif save_data_header:
        enabled = True
        reason = "save_data_header"
    elif (effective_type or "").strip().lower() in ("slow-2g", "2g"):
        enabled = True
        reason = "slow_network"
    else:
        enabled = False
        reason = "normal_network"

    return {
        "enabled": enabled,
        "reason": reason,
        "defer_images": enabled,
        "disable_animations": enabled,
    }
