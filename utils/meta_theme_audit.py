"""Favicon, theme-color, and meta tag audit helpers for HTML templates."""
from __future__ import annotations

from typing import Dict, List


REQUIRED_META_SNIPPETS = (
    'name="theme-color"',
    'rel="icon"',
    'name="viewport"',
)


def audit_head_meta(html: str) -> Dict[str, object]:
    lowered = html.lower()
    missing: List[str] = [tag for tag in REQUIRED_META_SNIPPETS if tag not in lowered]
    return {"compliant": len(missing) == 0, "missing": missing}
