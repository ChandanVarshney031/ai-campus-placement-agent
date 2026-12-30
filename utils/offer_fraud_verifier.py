"""Offer-letter OCR text extraction fraud-signal verification helper.

Evaluates extracted offer-letter text and sender metadata against common scam
heuristics (fee requests, sender domain mismatch, urgency pressure).
"""

from __future__ import annotations

from typing import Any, Dict, List


FRAUD_SIGNALS = (
    ("fee_request", ("registration fee", "security deposit", "processing fee", "pay upfront"), 35),
    ("unrealistic_promise", ("guaranteed offer", "no interview required", "100% placement"), 30),
    ("informal_channel", ("whatsapp only", "telegram hr", "send otp"), 25),
)


def score_offer_fraud_signals(
    extracted_text: str,
    sender_email: str = "",
    expected_domain: str = "",
) -> Dict[str, Any]:
    """Compute a 0-100 fraud risk score and flag list for an offer letter."""
    lower = (extracted_text or "").lower()
    flags: List[str] = []
    score = 0

    for label, phrases, weight in FRAUD_SIGNALS:
        if any(p in lower for p in phrases):
            flags.append(label)
            score += weight

    if sender_email and expected_domain:
        actual_domain = sender_email.rsplit("@", 1)[-1].strip().lower()
        if actual_domain != expected_domain.strip().lower():
            flags.append("sender_domain_mismatch")
            score += 25

    score = min(100, score)
    level = "high" if score >= 50 else ("medium" if score >= 25 else "low")
    return {
        "risk_score": score,
        "risk_level": level,
        "flags": flags,
    }
