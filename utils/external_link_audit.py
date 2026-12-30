"""Audit target=_blank links for rel=noopener safety."""
from __future__ import annotations

import re
from typing import List


ANCHOR_BLANK_RE = re.compile(r'<a\b[^>]*target=["\']_blank["\'][^>]*>', re.I)


def find_unsafe_blank_links(html: str) -> List[str]:
    findings: List[str] = []
    for match in ANCHOR_BLANK_RE.finditer(html):
        tag = match.group(0)
        if "noopener" not in tag.lower():
            findings.append(tag)
    return findings
