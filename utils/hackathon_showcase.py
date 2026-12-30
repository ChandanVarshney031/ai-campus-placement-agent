"""Hackathon project showcase and team-formation board helpers."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Set


@dataclass
class HackathonTeam:
    team_id: str
    project_title: str
    max_size: int = 4
    members: List[str] = field(default_factory=list)
    needed_skills: Set[str] = field(default_factory=set)

    def has_open_slot(self) -> bool:
        return len(self.members) < self.max_size

    def join(self, user_id: str) -> bool:
        if user_id in self.members or not self.has_open_slot():
            return False
        self.members.append(user_id)
        return True


def find_matching_teams(teams: List[HackathonTeam], skills: Set[str]) -> List[Dict[str, object]]:
    user_skills = {s.lower() for s in skills}
    matches: List[Dict[str, object]] = []
    for team in teams:
        if not team.has_open_slot():
            continue
        needed = {s.lower() for s in team.needed_skills}
        overlap = sorted(user_skills & needed)
        if overlap:
            matches.append({
                "team_id": team.team_id,
                "project_title": team.project_title,
                "open_slots": team.max_size - len(team.members),
                "matched_skills": overlap,
            })
    matches.sort(key=lambda m: (-len(m["matched_skills"]), m["project_title"]))
    return matches
