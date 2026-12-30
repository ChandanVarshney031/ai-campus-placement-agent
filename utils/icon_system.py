"""Iconography size-token registry and icon-only button accessibility helpers.

Defines standard icon sizes (sm/md/lg/xl) and validates that icon-only
buttons include accessible aria-label attributes.
"""

from __future__ import annotations

from typing import Dict


ICON_SIZE_TOKENS: Dict[str, int] = {
    "xs": 14,
    "sm": 16,
    "md": 20,
    "lg": 24,
    "xl": 32,
}


def get_icon_size(token: str = "md") -> int:
    """Resolve an icon size token name to pixel dimensions."""
    return ICON_SIZE_TOKENS.get(token.strip().lower(), 20)


def validate_icon_button_a11y(aria_label: str, title: str = "") -> Dict[str, object]:
    """Verify an icon-only button exposes a non-empty accessible label."""
    label = (aria_label or "").strip() or (title or "").strip()
    return {
        "ok": bool(label),
        "resolved_label": label,
        "error": "" if label else "Icon-only buttons must provide an aria-label.",
    }
