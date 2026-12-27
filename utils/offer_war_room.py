"""Offer comparison war room with personalized factor weighting and risk scoring.

Scores multiple job offers against student-defined factor weights (growth,
learning, location, brand, compensation) with optional startup risk adjustment.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


DEFAULT_WEIGHTS: Dict[str, float] = {
    "compensation": 0.30,
    "growth": 0.25,
    "learning": 0.20,
    "location": 0.15,
    "brand": 0.10,
}


@dataclass(frozen=True)
class OfferOption:
    company: str
    role: str
    factors: Dict[str, float]
    risk_discount: float = 0.0


def normalize_weights(weights: Dict[str, float]) -> Dict[str, float]:
    """Normalize factor weights so they sum to 1.0."""
    positive = {k: max(0.0, float(v)) for k, v in weights.items()}
    total = sum(positive.values())
    if total <= 0:
        return dict(DEFAULT_WEIGHTS)
    return {k: v / total for k, v in positive.items()}


def score_offer(offer: OfferOption, weights: Dict[str, float]) -> Dict[str, object]:
    """Compute weighted and risk-adjusted score for a single offer."""
    norm = normalize_weights(weights)
    raw = sum(
        min(10.0, max(0.0, float(offer.factors.get(k, 5.0)))) * w
        for k, w in norm.items()
    )
    discount = min(0.5, max(0.0, float(offer.risk_discount)))
    adjusted = raw * (1.0 - discount)
    weakest_factor = min(
        norm.keys(),
        key=lambda k: float(offer.factors.get(k, 5.0)),
    )
    return {
        "company": offer.company,
        "role": offer.role,
        "raw_score": round(raw, 2),
        "risk_adjusted_score": round(adjusted, 2),
        "risk_discount": discount,
        "negotiation_priority": weakest_factor,
    }


def compare_offers(
    offers: List[OfferOption],
    weights: Dict[str, float] | None = None,
) -> Dict[str, object]:
    """Rank offers using personalized weights and return a decision memo summary."""
    active_weights = weights or DEFAULT_WEIGHTS
    ranked = [score_offer(o, active_weights) for o in offers]
    ranked.sort(key=lambda item: -float(item["risk_adjusted_score"]))
    winner = ranked[0]["company"] if ranked else None
    return {
        "recommended_company": winner,
        "weights": normalize_weights(active_weights),
        "ranked_offers": ranked,
    }
