"""Verified alumni/recruiter Q&A badge and karma scoring helpers.

Checks institutional/corporate email domains for verifier badges and calculates
contributor karma from answers and accepted marks.
"""

from __future__ import annotations

from typing import Dict


def is_verified_answer_domain(email: str, allowed_domains: tuple[str, ...] = ("google.com", "amazon.com", "microsoft.com", "tcs.com")) -> bool:
    """Return True if an email belongs to an allowlisted corporate/alumni domain."""
    if "@" not in email:
        return False
    domain = email.rsplit("@", 1)[-1].strip().lower()
    return domain in {d.lower() for d in allowed_domains}


def compute_qa_karma(answers_posted: int, accepted_answers: int, upvotes: int) -> Dict[str, object]:
    """Compute Q&A reputation karma and tier badge."""
    score = max(0, int(answers_posted)) * 5 + max(0, int(accepted_answers)) * 15 + max(0, int(upvotes)) * 2
    tier = "Top Mentor" if score >= 200 else ("Verified Contributor" if score >= 50 else "Member")
    return {"karma": score, "tier": tier}
