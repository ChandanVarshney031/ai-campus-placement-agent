"""Post-session reflection template with lightweight keyword insight extraction."""
from __future__ import annotations

from typing import Dict, List


def extract_reflection_insights(went_well: str, struggled_with: str, next_action: str) -> Dict[str, object]:
    insights: List[str] = []
    if struggled_with.strip():
        insights.append("Focus next warmup on the topic you struggled with.")
    if next_action.strip():
        insights.append("Lock your next concrete action into the roadmap.")
    return {
        "went_well": went_well.strip(),
        "struggled_with": struggled_with.strip(),
        "next_action": next_action.strip(),
        "insights": insights,
    }
