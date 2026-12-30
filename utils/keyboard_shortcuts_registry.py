"""Keyboard shortcut registry backing the '?' help overlay."""
from __future__ import annotations

from typing import Dict, List


DEFAULT_SHORTCUTS: List[Dict[str, str]] = [
    {"keys": "?", "description": "Open keyboard shortcut help"},
    {"keys": "/", "description": "Focus search input"},
    {"keys": "Esc", "description": "Close active modal or overlay"},
    {"keys": "g then d", "description": "Go to Dashboard"},
    {"keys": "g then r", "description": "Go to Resume Analyzer"},
]


def get_shortcuts_overlay() -> Dict[str, object]:
    return {"title": "Keyboard Shortcuts", "shortcuts": list(DEFAULT_SHORTCUTS)}
