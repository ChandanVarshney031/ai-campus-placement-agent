"""Scroll-restoration and anchor-offset helpers for sticky headers."""
from __future__ import annotations

from typing import Dict


def sticky_scroll_css(header_height_px: int = 72) -> Dict[str, object]:
    offset = max(0, header_height_px)
    return {
        "header_height_px": offset,
        "css": f"html {{ scroll-padding-top: {offset}px; }}\n[id] {{ scroll-margin-top: {offset}px; }}\n",
    }
