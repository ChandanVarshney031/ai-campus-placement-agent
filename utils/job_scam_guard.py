"""Job-scam risk scoring helper for saved application tracker URLs.

Flags suspicious domains, non-HTTPS links, and fee-request keywords so the
tracker can surface a warning badge before a student pays or shares documents.
"""

from __future__ import annotations

from typing import Dict, List
from urllib.parse import urlparse


SCAM_KEYWORDS = ("registration fee", "security deposit", "pay to apply", "whatsapp only", "guaranteed offer")


def assess_job_scam_risk(url: str, description: str = "") -> Dict[str, object]:
    """Return a 0-100 scam risk score, badge level, and list of warning flags."""
    flags: List[str] = []
    score = 0

    parsed = urlparse(url.strip())
    if parsed.scheme.lower() != "https":
        score += 20
        flags.append("non_https_url")

    host = parsed.netloc.lower()
    if any(host.endswith(tld) for tld in (".xyz", ".top", ".click", ".zip")):
        score += 30
        flags.append("suspicious_tld")

    lower_desc = description.lower()
    for kw in SCAM_KEYWORDS:
        if kw in lower_desc:
            score += 25
            flags.append(f"scam_keyword:{kw}")

    score = min(100, score)
    level = "high" if score >= 50 else ("medium" if score >= 20 else "low")
    return {
        "risk_score": score,
        "risk_level": level,
        "flags": flags,
    }
