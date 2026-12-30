"""Audit helpers for mobile form attributes: inputmode, autocomplete, enterkeyhint."""
from __future__ import annotations

import re
from typing import Dict, List


INPUT_RE = re.compile(r"<input\b[^>]*>", re.I)


def audit_mobile_input_attrs(html: str) -> List[Dict[str, object]]:
    findings: List[Dict[str, object]] = []
    for match in INPUT_RE.finditer(html):
        tag = match.group(0)
        lowered = tag.lower()
        if 'type="hidden"' in lowered or "type='hidden'" in lowered:
            continue
        missing = [
            attr for attr in ("inputmode", "autocomplete", "enterkeyhint")
            if attr not in lowered
        ]
        if missing:
            findings.append({"tag": tag[:120], "missing": missing})
    return findings
