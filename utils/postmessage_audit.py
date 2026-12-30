"""Static auditor for postMessage origin checks and window.open noopener usage.

Scans JavaScript/HTML source text for potentially unsafe `window.open(...)`
and `postMessage(...)` calls missing origin validation or `noopener`.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List


WINDOW_OPEN_RE = re.compile(r"window\.open\s*\([^)]*\)", re.IGNORECASE)
POST_MESSAGE_RE = re.compile(r"\.postMessage\s*\([^)]*\)", re.IGNORECASE)


def audit_window_and_postmessage(source_text: str) -> Dict[str, Any]:
    """Return findings for window.open calls missing noopener or wildcard postMessage."""
    findings: List[Dict[str, object]] = []
    for lineno, line in enumerate((source_text or "").splitlines(), start=1):
        for match in WINDOW_OPEN_RE.finditer(line):
            call = match.group(0)
            if "noopener" not in call.lower():
                findings.append(
                    {
                        "line": lineno,
                        "type": "window_open_missing_noopener",
                        "snippet": call[:120],
                    }
                )
        for match in POST_MESSAGE_RE.finditer(line):
            call = match.group(0)
            if '"*"' in call or "'*'" in call:
                findings.append(
                    {
                        "line": lineno,
                        "type": "postmessage_wildcard_origin",
                        "snippet": call[:120],
                    }
                )
    return {
        "ok": len(findings) == 0,
        "finding_count": len(findings),
        "findings": findings,
    }
