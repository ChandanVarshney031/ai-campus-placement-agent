"""Audit heading hierarchy (h1-h6) and landmark roles in HTML."""
from __future__ import annotations

import re
from typing import Dict, List


HEADING_RE = re.compile(r"<h([1-6])\b", re.I)


def audit_headings_and_landmarks(html: str) -> Dict[str, object]:
    levels: List[int] = [int(m.group(1)) for m in HEADING_RE.finditer(html)]
    skips = [
        (levels[i - 1], levels[i])
        for i in range(1, len(levels))
        if levels[i] - levels[i - 1] > 1
    ]
    lowered = html.lower()
    missing_landmarks = [
        tag for tag in ("<main", "<nav")
        if tag not in lowered
    ]
    return {
        "heading_levels": levels,
        "skipped_levels": skips,
        "has_h1": 1 in levels,
        "missing_landmarks": missing_landmarks,
    }
