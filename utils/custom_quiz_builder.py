"""Custom quiz builder selecting questions from weak topics and wrong answers.

Supports configurable length, topic filtering, and mistake-first prioritization.
"""

from __future__ import annotations

from typing import Any, Dict, List, Set


def build_custom_quiz(
    question_bank: List[Dict[str, Any]],
    weak_topics: Set[str],
    wrong_question_ids: Set[str] | None = None,
    max_questions: int = 10,
) -> List[Dict[str, Any]]:
    """Assemble a focused quiz prioritizing previously missed questions."""
    topics = {t.strip().lower() for t in weak_topics if t.strip()}
    wrong = {str(qid).strip() for qid in (wrong_question_ids or set())}

    mistakes: List[Dict[str, Any]] = []
    topic_matches: List[Dict[str, Any]] = []
    for q in question_bank:
        qid = str(q.get("id", "")).strip()
        q_topic = str(q.get("topic", "")).strip().lower()
        if qid in wrong:
            mistakes.append(q)
        elif not topics or q_topic in topics:
            topic_matches.append(q)

    combined = mistakes + topic_matches
    return combined[: max(1, int(max_questions))]
