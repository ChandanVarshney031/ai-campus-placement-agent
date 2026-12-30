"""Per-user AI spend budgets and quota enforcement helpers."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass
class SpendQuota:
    user_id: str
    monthly_budget_usd: float
    spent_usd: float = 0.0

    def remaining_usd(self) -> float:
        return round(max(0.0, self.monthly_budget_usd - self.spent_usd), 6)

    def can_spend(self, estimated_cost_usd: float) -> bool:
        return (self.spent_usd + max(0.0, estimated_cost_usd)) <= self.monthly_budget_usd

    def charge(self, cost_usd: float) -> float:
        amount = max(0.0, cost_usd)
        if not self.can_spend(amount):
            raise ValueError(f"Budget exceeded for user {self.user_id}")
        self.spent_usd = round(self.spent_usd + amount, 6)
        return self.remaining_usd()

    def summary(self) -> Dict[str, object]:
        pct = (
            round((self.spent_usd / self.monthly_budget_usd) * 100.0, 2)
            if self.monthly_budget_usd > 0
            else 100.0
        )
        return {
            "user_id": self.user_id,
            "monthly_budget_usd": self.monthly_budget_usd,
            "spent_usd": self.spent_usd,
            "remaining_usd": self.remaining_usd(),
            "utilization_pct": pct,
        }
