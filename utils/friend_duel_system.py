"""Friend-dueling challenge system state and winner resolution."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass
class FriendDuel:
    duel_id: str
    challenger_id: str
    opponent_id: str
    challenger_score: int = 0
    opponent_score: int = 0

    def resolve(self) -> Dict[str, object]:
        if self.challenger_score > self.opponent_score:
            winner = self.challenger_id
        elif self.opponent_score > self.challenger_score:
            winner = self.opponent_id
        else:
            winner = "draw"
        return {
            "duel_id": self.duel_id,
            "winner": winner,
            "challenger_score": self.challenger_score,
            "opponent_score": self.opponent_score,
        }
