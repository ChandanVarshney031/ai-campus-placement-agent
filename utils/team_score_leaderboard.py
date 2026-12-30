"""Team-score leaderboard aggregation for group challenges."""
from __future__ import annotations

from typing import Dict, List


def compute_team_leaderboard(team_members: Dict[str, List[str]], scores_by_user: Dict[str, int]) -> List[Dict[str, object]]:
    board: List[Dict[str, object]] = []
    for team, members in team_members.items():
        total = sum(scores_by_user.get(m, 0) for m in members)
        avg = round(total / len(members), 2) if members else 0.0
        board.append({"team": team, "total_score": total, "avg_score": avg, "members": len(members)})
    board.sort(key=lambda r: (-int(r["total_score"]), str(r["team"])))
    for idx, row in enumerate(board, start=1):
        row["rank"] = idx
    return board
