"""Weekly auto-generated revision flashcard builder from weak topics.

Creates structured spaced-repetition flashcard drafts targeting the student's
weakest subtopics.
"""

from __future__ import annotations

from typing import Any, Dict, List


def generate_weak_topic_flashcards(
    weak_topics: List[str],
    deck_name: str = "Weekly Weak Topics",
) -> List[Dict[str, Any]]:
    """Build starter spaced-repetition flashcard records for each weak topic."""
    cards: List[Dict[str, Any]] = []
    for raw in weak_topics:
        topic = raw.strip()
        if not topic:
            continue
        cards.append(
            {
                "front": f"Explain the core concept and a common pitfall in {topic}.",
                "back": f"Review key rules, complexity/formulas, and 1 worked example for {topic}.",
                "deck": deck_name,
                "tags": [topic.lower().replace(" ", "_"), "weekly_auto"],
            }
        )
    return cards
