"""Privacy-first product analytics event taxonomy and funnel conversion helpers.

Computes step-to-step conversion rates across the activation funnel without
storing personally identifiable information.
"""

from __future__ import annotations

from typing import Dict, List


ACTIVATION_FUNNEL = (
    "landing_viewed",
    "demo_started",
    "signup_completed",
    "first_analysis_completed",
    "second_session_started",
)


def compute_funnel_metrics(event_counts: Dict[str, int]) -> List[Dict[str, object]]:
    """Compute step-by-step conversion rates for the activation funnel."""
    metrics: List[Dict[str, object]] = []
    prev_count = 0
    for idx, event_name in enumerate(ACTIVATION_FUNNEL):
        count = max(0, int(event_counts.get(event_name, 0)))
        if idx == 0:
            rate = 100.0 if count > 0 else 0.0
        else:
            rate = round((count / prev_count) * 100.0, 2) if prev_count > 0 else 0.0
        metrics.append(
            {
                "step": event_name,
                "count": count,
                "conversion_pct": rate,
            }
        )
        prev_count = count
    return metrics
