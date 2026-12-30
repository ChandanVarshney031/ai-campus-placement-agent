"""Audit CSS :hover rules to ensure touch-device media query guarding."""
from __future__ import annotations

import re
from typing import List


HOVER_RE = re.compile(r"[^{}\n]*:hover\b[^{]*\{", re.I)


def find_unguarded_hover_selectors(css: str) -> List[str]:
    if "@media (hover: hover)" in css.lower():
        return []
    return [m.group(0).strip().rstrip("{").strip() for m in HOVER_RE.finditer(css)]
