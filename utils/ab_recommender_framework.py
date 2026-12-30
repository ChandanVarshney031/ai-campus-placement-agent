"""A/B testing framework for recommendation algorithms with deterministic bucketing."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import math
from typing import Dict, List


@dataclass
class VariantStats:
    name: str
    impressions: int = 0
    conversions: int = 0

    def conversion_rate(self) -> float:
        return round(self.conversions / self.impressions, 6) if self.impressions > 0 else 0.0


@dataclass
class RecommenderExperiment:
    experiment_id: str
    control_name: str = "control"
    treatment_name: str = "treatment"
    traffic_split: float = 0.5
    stats: Dict[str, VariantStats] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.stats.setdefault(self.control_name, VariantStats(self.control_name))
        self.stats.setdefault(self.treatment_name, VariantStats(self.treatment_name))

    def assign_variant(self, user_id: str) -> str:
        digest = hashlib.sha256(f"{self.experiment_id}:{user_id}".encode("utf-8")).hexdigest()
        bucket = int(digest[:8], 16) / 0xFFFFFFFF
        return self.treatment_name if bucket < self.traffic_split else self.control_name

    def record_impression(self, variant: str) -> None:
        self.stats[variant].impressions += 1

    def record_conversion(self, variant: str) -> None:
        self.stats[variant].conversions += 1

    def z_score(self) -> float:
        c = self.stats[self.control_name]
        t = self.stats[self.treatment_name]
        if c.impressions == 0 or t.impressions == 0:
            return 0.0
        p1, p2 = c.conversion_rate(), t.conversion_rate()
        pooled = (c.conversions + t.conversions) / (c.impressions + t.impressions)
        se = math.sqrt(max(1e-12, pooled * (1.0 - pooled) * (1.0 / c.impressions + 1.0 / t.impressions)))
        return round((p2 - p1) / se, 4)

    def report(self) -> Dict[str, object]:
        c = self.stats[self.control_name]
        t = self.stats[self.treatment_name]
        z = self.z_score()
        return {
            "experiment_id": self.experiment_id,
            "control": {"name": c.name, "impressions": c.impressions, "conversions": c.conversions, "rate": c.conversion_rate()},
            "treatment": {"name": t.name, "impressions": t.impressions, "conversions": t.conversions, "rate": t.conversion_rate()},
            "z_score": z,
            "significant_95": abs(z) >= 1.96,
        }
