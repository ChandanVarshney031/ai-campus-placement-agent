"""Salary-expectation handling scripts and negotiation ladder helpers."""
from __future__ import annotations

from typing import Dict


def build_negotiation_ladder(current_ctc: float, target_ctc: float, walkaway_ctc: float) -> Dict[str, object]:
    anchor = round(max(target_ctc * 1.1, walkaway_ctc * 1.05), 2)
    return {
        "current_ctc": current_ctc,
        "walkaway_ctc": walkaway_ctc,
        "target_ctc": target_ctc,
        "anchor_ctc": anchor,
        "scripts": {
            "deflect": "I'd love to learn more about the role scope and total compensation band before sharing a number.",
            "anchor": f"Based on the role and market benchmarks, I'm targeting around {anchor} total compensation.",
            "counter": f"If we can move closer to {target_ctc}, I'd be excited to sign promptly.",
        },
    }
