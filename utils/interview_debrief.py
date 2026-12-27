"""Structured post-interview debrief flow for per-question recall and learning loops.

Captures question-level recall within 24 hours of an interview, tags weak
topics, generates improvement summaries, and schedules spaced-repetition reviews.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional


@dataclass
class QuestionRecall:
    question: str
    my_answer: str
    what_to_change: str
    topic: str = "general"
    confidence: int = 3


@dataclass
class InterviewDebrief:
    debrief_id: str
    company: str
    role: str
    interview_date: str
    questions: List[QuestionRecall] = field(default_factory=list)
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


def should_prompt_debrief(interview_time_iso: str, window_hours: int = 24) -> bool:
    """Return True if the interview ended recently and is within the debrief window."""
    try:
        interview_dt = datetime.fromisoformat(interview_time_iso.replace("Z", "+00:00"))
    except ValueError:
        return False
    now = datetime.now(timezone.utc)
    if interview_dt > now:
        return False
    return (now - interview_dt) <= timedelta(hours=max(1, window_hours))


def add_question_recall(
    debrief: InterviewDebrief,
    question: str,
    my_answer: str,
    what_to_change: str,
    topic: str = "general",
    confidence: int = 3,
) -> QuestionRecall:
    """Append a structured question recall entry to a debrief."""
    entry = QuestionRecall(
        question=question.strip(),
        my_answer=my_answer.strip(),
        what_to_change=what_to_change.strip(),
        topic=topic.strip().lower() or "general",
        confidence=min(5, max(1, int(confidence))),
    )
    debrief.questions.append(entry)
    return entry


def extract_weak_topics(debrief: InterviewDebrief, threshold: int = 3) -> List[str]:
    """Identify topics where average confidence is at or below the threshold."""
    buckets: Dict[str, List[int]] = {}
    for q in debrief.questions:
        buckets.setdefault(q.topic, []).append(q.confidence)

    weak = [
        topic
        for topic, scores in buckets.items()
        if (sum(scores) / len(scores)) <= threshold
    ]
    return sorted(weak)


def build_debrief_summary(debrief: InterviewDebrief) -> Dict[str, object]:
    """Build an actionable summary with weak topics and spaced-repetition dates."""
    weak_topics = extract_weak_topics(debrief)
    now = datetime.now(timezone.utc)
    review_schedule = [
        {"interval_days": d, "due_date": (now + timedelta(days=d)).date().isoformat()}
        for d in (1, 3, 7, 14)
    ]
    return {
        "debrief_id": debrief.debrief_id,
        "company": debrief.company,
        "role": debrief.role,
        "questions_logged": len(debrief.questions),
        "weak_topics": weak_topics,
        "improvements": [q.what_to_change for q in debrief.questions if q.what_to_change],
        "review_schedule": review_schedule,
    }
