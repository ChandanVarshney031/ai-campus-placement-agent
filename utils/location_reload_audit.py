"""Auditor detecting internal window.location full-reload assignments in JS.

Flags `window.location.href = '/...'` and `.assign('/...')` calls that
trigger full page reloads for internal navigation.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List


LOCATION_ASSIGN_RE = re.compile(
    r"window\.location(?:\.href|\.assign|\.replace)\s*(?:=|\()\s*['\"]/[^'\"]*['\"]",
    re.IGNORECASE,
)


def audit_location_assignments(source_text: str) -> Dict[str, Any]:
    """Scan JS/HTML text for internal window.location assignments."""
    findings: List[Dict[str, object]] = []
    for lineno, line in enumerate((source_text or "").splitlines(), start=1):
        for match in LOCATION_ASSIGN_RE.finditer(line):
            findings.append({"line": lineno, "snippet": match.group(0)})
    return {
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }
