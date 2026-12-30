"""Design token auditor detecting hardcoded hex colors outside token files.

Scans CSS or template text for raw hex color literals to enforce semantic
token usage across light and dark themes.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List


HEX_COLOR_RE = re.compile(r"#[0-9A-Fa-f]{3,8}\b")


def audit_hardcoded_hex_colors(text: str, allowlist: set[str] | None = None) -> Dict[str, Any]:
    """Find hardcoded hex color literals in CSS or HTML text."""
    allowed = {c.lower() for c in (allowlist or set())}
    violations: List[Dict[str, object]] = []
    for lineno, line in enumerate((text or "").splitlines(), start=1):
        for match in HEX_COLOR_RE.finditer(line):
            color = match.group(0).lower()
            if color not in allowed:
                violations.append({"line": lineno, "color": color})
    return {
        "ok": len(violations) == 0,
        "violation_count": len(violations),
        "violations": violations,
    }
