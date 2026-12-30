"""Modal/drawer focus-trap and keyboard-navigation metadata helpers.

Defines standard aria-modal attributes and Escape/focus-restoration rules for
shared dialog primitives.
"""

from __future__ import annotations

from typing import Any, Dict


def build_modal_a11y_spec(
    modal_id: str,
    title_id: str,
    close_on_escape: bool = True,
    trap_focus: bool = True,
) -> Dict[str, Any]:
    """Return ARIA and keyboard-behavior metadata for an accessible modal dialog."""
    return {
        "modal_id": modal_id.strip(),
        "role": "dialog",
        "aria_modal": "true",
        "aria_labelledby": title_id.strip(),
        "close_on_escape": bool(close_on_escape),
        "trap_focus": bool(trap_focus),
        "restore_focus_on_close": True,
    }
