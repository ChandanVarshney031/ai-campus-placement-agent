"""Accessibility metadata and keyboard-alternative checklist for custom widgets.

Provides ARIA role/attribute contracts for sliders, kanban drag-drop lists,
live timers, and canvas tools so interactive widgets stay keyboard-operable.
"""

from __future__ import annotations

from typing import Dict, List


WIDGET_A11Y_SPECS: Dict[str, Dict[str, object]] = {
    "slider": {
        "role": "slider",
        "required_attrs": ["aria-valuemin", "aria-valuemax", "aria-valuenow", "aria-label"],
        "keyboard_ops": ["ArrowLeft", "ArrowRight", "Home", "End"],
    },
    "kanban": {
        "role": "list",
        "required_attrs": ["aria-label", "aria-grabbed"],
        "keyboard_ops": ["Space", "ArrowUp", "ArrowDown", "Enter"],
    },
    "timer": {
        "role": "timer",
        "required_attrs": ["aria-live", "aria-atomic"],
        "keyboard_ops": ["Space", "Escape"],
    },
    "flashcard": {
        "role": "button",
        "required_attrs": ["aria-pressed", "aria-label"],
        "keyboard_ops": ["Enter", "Space", "ArrowLeft", "ArrowRight"],
    },
}


def check_widget_a11y(widget_type: str, present_attrs: List[str]) -> Dict[str, object]:
    """Validate whether a custom widget includes its required ARIA attributes."""
    spec = WIDGET_A11Y_SPECS.get(widget_type.strip().lower())
    if spec is None:
        return {"known_widget": False, "ok": False, "missing_attrs": []}

    present = {a.strip().lower() for a in present_attrs}
    required = [str(a) for a in spec["required_attrs"]]
    missing = [a for a in required if a.lower() not in present]
    return {
        "known_widget": True,
        "role": spec["role"],
        "ok": len(missing) == 0,
        "missing_attrs": missing,
        "keyboard_ops": list(spec["keyboard_ops"]),
    }
