"""Application deadline reminder filtering and urgency helpers."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Optional

from utils.user_timezone_service import get_user_reference_date
from utils.utc_datetime import parse_utc_timestamp, reference_date_for_timezone, utc_today


def get_upcoming_deadline_reminders(
    applications: Iterable[Dict[str, Any]],
    within_days: int = 7,
    today: Optional[date] = None,
    *,
    student_id: Optional[str] = None,
    timezone_name: Optional[str] = None,
    now_utc: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """Return applications whose deadline is within `within_days` days in the user's timezone."""
    if today is not None:
        ref_date = today
    elif student_id or timezone_name:
        ref_date, _ = get_user_reference_date(
            student_id or "",
            now_utc=now_utc,
            timezone_override=timezone_name,
        )
    else:
        ref_date = utc_today()
    reminders: List[Dict[str, Any]] = []
    for app in applications or []:
        raw_deadline = str(app.get("deadline") or "").strip()
        if not raw_deadline:
            continue
        parsed_due = parse_utc_timestamp(raw_deadline)
        if parsed_due is None:
            continue
        due = (
            reference_date_for_timezone(parsed_due, timezone_name=timezone_name)
            if timezone_name and ("T" in raw_deadline or ":" in raw_deadline)
            else parsed_due.date()
        )
        days_left = (due - ref_date).days
        if 0 <= days_left <= within_days:
            item = dict(app)
            item["days_left"] = days_left
            reminders.append(item)
    return sorted(reminders, key=lambda x: x["days_left"])
