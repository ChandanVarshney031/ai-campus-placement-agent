"""Deterministic question-of-the-day selector keyed by calendar date.

Selects one consistent featured question per date so all students see the
same daily challenge linked to their practice streak.
"""

from __future__ import annotations

from datetime import date
import hashlib
from typing import Any, Dict, List


def select_question_of_the_day(
    question_pool: List[Dict[str, Any]],
    target_date: date | None = None,
) -> Dict[str, Any] | None:
    """Deterministically pick one question from question_pool for target_date."""
    if not question_pool:
        return None
    ref = target_date or date.today()
    digest = hashlib.sha256(ref.isoformat().encode("utf-8")).hexdigest()
    index = int(digest[:8], 16) % len(question_pool)
    selected = dict(question_pool[index])
    selected["featured_date"] = ref.isoformat()
    return selected
