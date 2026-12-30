"""Confidence-calibration trainer comparing predicted confidence vs actual accuracy."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List


@dataclass(frozen=True)
class PredictionAttempt:
    predicted_confidence: float  # 0.0 to 1.0
    is_correct: bool


def brier_score(attempts: Iterable[PredictionAttempt]) -> float:
    items = list(attempts)
    if not items:
        return 0.0
    total = sum(
        (max(0.0, min(1.0, a.predicted_confidence)) - (1.0 if a.is_correct else 0.0)) ** 2
        for a in items
    )
    return round(total / len(items), 4)


def calibration_buckets(attempts: Iterable[PredictionAttempt], bins: int = 5) -> List[Dict[str, float]]:
    if bins <= 0:
        raise ValueError("bins must be positive")
    grouped: List[List[PredictionAttempt]] = [[] for _ in range(bins)]
    for a in attempts:
        conf = max(0.0, min(1.0, a.predicted_confidence))
        idx = min(bins - 1, int(conf * bins))
        grouped[idx].append(a)

    results: List[Dict[str, float]] = []
    for idx, bucket in enumerate(grouped):
        if not bucket:
            continue
        avg_conf = sum(a.predicted_confidence for a in bucket) / len(bucket)
        accuracy = sum(1 for a in bucket if a.is_correct) / len(bucket)
        results.append({
            "bin_start": round(idx / bins, 2),
            "bin_end": round((idx + 1) / bins, 2),
            "count": float(len(bucket)),
            "avg_confidence": round(avg_conf, 4),
            "actual_accuracy": round(accuracy, 4),
            "gap": round(avg_conf - accuracy, 4),
        })
    return results
