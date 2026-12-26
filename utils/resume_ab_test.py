"""Resume A/B test variant comparison helper (#2908)."""

from __future__ import annotations

from typing import Any


def _rate(callbacks: int, sent: int) -> float:
    return round((callbacks / sent) * 100.0, 2) if sent > 0 else 0.0


def compare_resume_variants(
    *,
    variant_a_name: str,
    variant_a_sent: int,
    variant_a_callbacks: int,
    variant_b_name: str,
    variant_b_sent: int,
    variant_b_callbacks: int,
) -> dict[str, Any]:
    """Compares callback conversion rates for two resume versions."""
    a_sent, b_sent = max(0, int(variant_a_sent)), max(0, int(variant_b_sent))
    a_cb = max(0, min(a_sent, int(variant_a_callbacks)))
    b_cb = max(0, min(b_sent, int(variant_b_callbacks)))
    a_rate = _rate(a_cb, a_sent)
    b_rate = _rate(b_cb, b_sent)

    if a_rate > b_rate:
        winner = variant_a_name
    elif b_rate > a_rate:
        winner = variant_b_name
    else:
        winner = "tie"

    return {
        "variant_a": {"name": variant_a_name, "sent": a_sent, "callbacks": a_cb, "callback_rate_pct": a_rate},
        "variant_b": {"name": variant_b_name, "sent": b_sent, "callbacks": b_cb, "callback_rate_pct": b_rate},
        "winner": winner,
        "delta_pct": round(abs(a_rate - b_rate), 2),
    }
