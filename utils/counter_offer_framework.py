"""Counter-offer evaluation worksheet and scripted email composer.

Helps students evaluate competing offers and counter-offers objectively using
weighted factors (total compensation, growth, learning, stability, obligations).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List


DEFAULT_COUNTER_WEIGHTS: Dict[str, float] = {
    "compensation": 0.30,
    "growth": 0.25,
    "learning": 0.20,
    "stability": 0.15,
    "obligations": 0.10,
}


@dataclass(frozen=True)
class OfferScenario:
    """Represents either the new external offer or a matching counter-offer."""

    label: str
    company: str
    total_ctc_lpa: float
    fixed_ctc_lpa: float
    scores: Dict[str, float]  # 0-10 scale per factor
    bond_months: int = 0


def evaluate_counter_offer(
    external_offer: OfferScenario,
    counter_offer: OfferScenario,
    weights: Dict[str, float] | None = None,
) -> Dict[str, Any]:
    """Compare an external offer against a counter-offer using weighted factors."""
    active = weights or DEFAULT_COUNTER_WEIGHTS
    total_w = sum(max(0.0, float(v)) for v in active.values()) or 1.0
    norm = {k: max(0.0, float(v)) / total_w for k, v in active.items()}

    def _score(scenario: OfferScenario) -> float:
        base = sum(min(10.0, max(0.0, float(scenario.scores.get(k, 5.0)))) * w for k, w in norm.items())
        bond_penalty = min(1.5, scenario.bond_months * 0.05)
        return round(max(0.0, base - bond_penalty), 2)

    ext_score = _score(external_offer)
    cnt_score = _score(counter_offer)
    ctc_diff = round(counter_offer.total_ctc_lpa - external_offer.total_ctc_lpa, 2)

    if ext_score > cnt_score:
        recommendation = external_offer.label
        rationale = f"{external_offer.company} scores higher overall ({ext_score} vs {cnt_score})."
    elif cnt_score > ext_score:
        recommendation = counter_offer.label
        rationale = f"{counter_offer.company} scores higher overall ({cnt_score} vs {ext_score})."
    else:
        recommendation = "tie"
        rationale = "Both offers score identically — decide based on manager fit and long-term goals."

    return {
        "external_score": ext_score,
        "counter_score": cnt_score,
        "ctc_difference_lpa": ctc_diff,
        "recommendation": recommendation,
        "rationale": rationale,
        "weights": norm,
    }


def compose_counter_offer_email(
    recipient_name: str,
    company: str,
    role: str,
    current_offer_lpa: float,
    requested_lpa: float,
    deadline_date: str = "",
) -> str:
    """Draft a polite, professional counter-offer negotiation email."""
    deadline_clause = f" before {deadline_date}" if deadline_date.strip() else ""
    return (
        f"Subject: Follow-up on {role} Offer — {company}\n\n"
        f"Dear {recipient_name},\n\n"
        f"Thank you again for the {role} offer of {current_offer_lpa:.1f} LPA at {company}. "
        f"I am genuinely excited about the team and the role.\n\n"
        f"As I finalize my decision{deadline_clause}, I would like to ask if there is flexibility "
        f"to align the total compensation closer to {requested_lpa:.1f} LPA given my competing offer "
        f"and project background.\n\n"
        f"Thank you for your time and consideration!\nBest regards"
    )
