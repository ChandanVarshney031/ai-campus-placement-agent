"""Head-to-head prep battle challenge evaluation helpers.

Compares scores and completion times between two participants on a shared drill.
"""

from __future__ import annotations

from typing import Dict


def resolve_prep_battle(
    challenger_id: str,
    challenger_score: float,
    opponent_id: str,
    opponent_score: float,
) -> Dict[str, object]:
    """Determine the winner of a head-to-head prep battle challenge."""
    c_score = round(float(challenger_score), 2)
    o_score = round(float(opponent_score), 2)
    if c_score > o_score:
        winner = challenger_id
    elif o_score > c_score:
        winner = opponent_id
    else:
        winner = "draw"
    return {
        "challenger_id": challenger_id,
        "challenger_score": c_score,
        "opponent_id": opponent_id,
        "opponent_score": o_score,
        "winner": winner,
        "margin": round(abs(c_score - o_score), 2),
    }
