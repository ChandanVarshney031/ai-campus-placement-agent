"""Interview-question prediction engine with confidence scores and freshness.

Aggregates reported interview questions by company/role, computes appearance
probabilities with Wilson-like uncertainty bounds, and tracks prediction accuracy.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
import math
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class ReportedQuestion:
    """Single reported question observation from a student interview."""

    question_text: str
    company: str
    role: str
    reported_date: str  # YYYY-MM-DD
    topic: str = "general"


@dataclass(frozen=True)
class PredictedQuestion:
    """Aggregated prediction with appearance rate and confidence interval."""

    question_text: str
    topic: str
    appearances: int
    total_sessions: int
    probability_pct: float
    ci_low_pct: float
    ci_high_pct: float
    confidence_label: str
    freshness_days: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _normalize(text: str) -> str:
    return " ".join(text.strip().lower().split())


def _confidence_interval(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Compute a bounded Wilson score 95% confidence interval (0-100%)."""
    if n <= 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    low = max(0.0, (center - half) * 100.0)
    high = min(100.0, (center + half) * 100.0)
    return (round(low, 1), round(high, 1))


def predict_interview_questions(
    reports: List[ReportedQuestion],
    company: str,
    role: str,
    total_sessions: int,
    today: Optional[date] = None,
    limit: int = 15,
) -> List[PredictedQuestion]:
    """Predict likely interview questions with confidence intervals and freshness."""
    ref = today or date.today()
    c_key = _normalize(company)
    r_key = _normalize(role)

    buckets: Dict[str, Dict[str, Any]] = {}
    for rep in reports:
        if _normalize(rep.company) != c_key or _normalize(rep.role) != r_key:
            continue
        q_key = _normalize(rep.question_text)
        if not q_key:
            continue
        try:
            rep_dt = date.fromisoformat(rep.reported_date.strip())
            age_days = max(0, (ref - rep_dt).days)
        except ValueError:
            age_days = 999

        if q_key not in buckets:
            buckets[q_key] = {
                "question_text": rep.question_text.strip(),
                "topic": rep.topic.strip() or "general",
                "appearances": 0,
                "min_age_days": age_days,
            }
        buckets[q_key]["appearances"] += 1
        buckets[q_key]["min_age_days"] = min(buckets[q_key]["min_age_days"], age_days)

    denom = max(1, int(total_sessions))
    predictions: List[PredictedQuestion] = []
    for entry in buckets.values():
        k = int(entry["appearances"])
        prob = min(100.0, (k / denom) * 100.0)
        low, high = _confidence_interval(min(k, denom), denom)
        freshness = int(entry["min_age_days"])
        if k >= 5 and freshness <= 120:
            label = "high"
        elif k >= 2 and freshness <= 240:
            label = "medium"
        else:
            label = "low"
        predictions.append(
            PredictedQuestion(
                question_text=entry["question_text"],
                topic=entry["topic"],
                appearances=k,
                total_sessions=denom,
                probability_pct=round(prob, 1),
                ci_low_pct=low,
                ci_high_pct=high,
                confidence_label=label,
                freshness_days=freshness,
            )
        )

    predictions.sort(key=lambda item: (-item.probability_pct, item.freshness_days, item.question_text))
    return predictions[: max(1, limit)]


def evaluate_prediction_hit_rate(
    predicted_questions: List[str],
    actual_questions: List[str],
) -> Dict[str, Any]:
    """Measure how many predicted questions actually appeared in an interview."""
    pred_set = {_normalize(q) for q in predicted_questions if q.strip()}
    act_set = {_normalize(q) for q in actual_questions if q.strip()}
    hits = sorted(pred_set & act_set)
    precision = (len(hits) / len(pred_set) * 100.0) if pred_set else 0.0
    recall = (len(hits) / len(act_set) * 100.0) if act_set else 0.0
    return {
        "predicted_count": len(pred_set),
        "actual_count": len(act_set),
        "hits": hits,
        "hit_count": len(hits),
        "precision_pct": round(precision, 1),
        "recall_pct": round(recall, 1),
    }
