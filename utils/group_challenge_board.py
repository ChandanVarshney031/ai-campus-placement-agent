"""Group-challenge state tracker with team leaderboard ranking."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class GroupChallenge:
    challenge_id: str
    title: str
    team_scores: Dict[str, int] = field(default_factory=dict)

    def add_points(self, team_name: str, points: int) -> int:
        self.team_scores[team_name] = self.team_scores.get(team_name, 0) + max(0, points)
        return self.team_scores[team_name]

    def rankings(self) -> List[Dict[str, object]]:
        ordered = sorted(self.team_scores.items(), key=lambda kv: (-kv[1], kv[0]))
        return [{"rank": idx + 1, "team": team, "score": score} for idx, (team, score) in enumerate(ordered)]
