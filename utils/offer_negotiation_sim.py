"""Offer negotiation counter-offer calculator and script generator.

Produces conservative, balanced, and ambitious counter-offer targets with a
ready-to-practice script.
"""

from __future__ import annotations

from typing import Dict


def build_negotiation_plan(
    offered_ctc_lpa: float,
    target_ctc_lpa: float,
    role: str = "Software Engineer",
) -> Dict[str, object]:
    """Return structured counter-offer bands and a practice script."""
    offered = max(0.0, float(offered_ctc_lpa))
    target = max(offered, float(target_ctc_lpa))
    midpoint = round((offered + target) / 2.0, 2)
    return {
        "offered_ctc_lpa": round(offered, 2),
        "balanced_counter_lpa": midpoint,
        "ambitious_counter_lpa": round(target, 2),
        "script": (
            f"Thank you for the {role} offer of {offered:.1f} LPA. "
            f"Based on my project experience and market benchmarks, I was hoping "
            f"we could explore something closer to {midpoint:.1f}–{target:.1f} LPA."
        ),
    }
