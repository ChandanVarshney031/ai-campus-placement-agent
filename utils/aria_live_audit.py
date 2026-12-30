"""Audit aria-live region verbosity and assertive usage in HTML templates."""
from __future__ import annotations

import re
from typing import Dict, List


ARIA_LIVE_RE = re.compile(r'aria-live=["\']([^"\']+)["\']', re.I)


def audit_aria_live_regions(html: str) -> Dict[str, object]:
    values: List[str] = [m.group(1).lower() for m in ARIA_LIVE_RE.finditer(html)]
    assertive_count = sum(1 for v in values if v == "assertive")
    polite_count = sum(1 for v in values if v == "polite")
    return {
        "total_regions": len(values),
        "polite_count": polite_count,
        "assertive_count": assertive_count,
        "high_verbosity_risk": assertive_count > 2,
    }
