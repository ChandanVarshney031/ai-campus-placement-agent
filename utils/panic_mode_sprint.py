"""48-hour 'panic mode' interview prep sprint generator.

Produces a focused hour-by-hour prep plan prioritizing weak topics and
company-specific questions before an imminent interview.
"""

from __future__ import annotations

from typing import Dict, List


def generate_panic_sprint(
    company: str,
    hours_available: int,
    weak_topics: List[str],
) -> Dict[str, object]:
    """Build a prioritized sprint timetable for an upcoming short-notice interview."""
    total_hours = max(1, min(48, int(hours_available)))
    topics = [t.strip() for t in weak_topics if t.strip()] or ["core fundamentals"]
    blocks: List[Dict[str, object]] = []
    for hour in range(total_hours):
        if hour == total_hours - 1:
            focus = f"{company} quick review & rest"
        else:
            topic = topics[hour % len(topics)]
            focus = f"Drill: {topic}"
        blocks.append({"hour": hour + 1, "focus": focus})
    return {
        "company": company.strip(),
        "total_hours": total_hours,
        "blocks": blocks,
    }
