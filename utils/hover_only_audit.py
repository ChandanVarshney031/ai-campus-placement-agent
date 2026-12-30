"""Audit interactive elements for hover-only event handlers without keyboard/focus parity."""
from __future__ import annotations

import re
from typing import List


MOUSEOVER_RE = re.compile(r"<[a-z0-9]+\b[^>]*onmouse(?:over|enter)=[^>]*>", re.I)


def find_hover_only_elements(html: str) -> List[str]:
    findings: List[str] = []
    for match in MOUSEOVER_RE.finditer(html):
        tag = match.group(0)
        if "onfocus=" not in tag.lower():
            findings.append(tag[:120])
    return findings
