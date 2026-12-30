"""Per-interview log of questions asked with follow-up status tracking."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class AskedQuestionEntry:
    company: str
    round_name: str
    question: str
    difficulty: str = "medium"
    answered_well: bool = True
    follow_up_needed: bool = False


class InterviewQuestionsLog:
    def __init__(self) -> None:
        self.entries: List[AskedQuestionEntry] = []

    def add(self, entry: AskedQuestionEntry) -> None:
        self.entries.append(entry)

    def pending_followups(self) -> List[AskedQuestionEntry]:
        return [e for e in self.entries if e.follow_up_needed]

    def summary_by_company(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for e in self.entries:
            counts[e.company] = counts.get(e.company, 0) + 1
        return counts
