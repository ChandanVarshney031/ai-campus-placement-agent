"""Phishing and job-scam red-flag detector for student safety training."""
from __future__ import annotations

import re
from typing import Dict, List


RED_FLAGS = (
    (re.compile(r"\b(registration fee|security deposit|pay .* before joining)\b", re.I), "upfront_payment_request"),
    (re.compile(r"\b(urgent|act within \d+ hours|limited slots left)\b", re.I), "artificial_urgency"),
    (re.compile(r"\b(whatsapp only|telegram interview|no interview required)\b", re.I), "unofficial_channel"),
)


def evaluate_scam_risk(message: str) -> Dict[str, object]:
    flags: List[str] = [label for pattern, label in RED_FLAGS if pattern.search(message)]
    return {
        "suspicious": len(flags) > 0,
        "risk_level": "high" if len(flags) >= 2 else ("medium" if flags else "low"),
        "red_flags": flags,
    }
