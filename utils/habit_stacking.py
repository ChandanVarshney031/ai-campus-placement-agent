"""
Habit-Stacking and Implementation-Intention Prompts.

Provides:
- Implementation-intention builder ("When [cue], I will [action]...")
- Habit-stack suggestions from detected daily routines
- Adherence tracking (check-ins & adherence percentage)
- Plan-template integration
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

ROUTINE_SUGGESTIONS: List[Dict[str, str]] = [
    {
        "routine": "After morning coffee / breakfast",
        "suggested_stack": "Solve 1 Easy/Medium DSA problem for 25 minutes",
        "location": "Study desk",
    },
    {
        "routine": "Right after last college lecture",
        "suggested_stack": "Review 10 Core CS flashcards (OS/DBMS/CN) for 15 minutes",
        "location": "Library or quiet room",
    },
    {
        "routine": "Before dinner",
        "suggested_stack": "Practice 1 STAR behavioral story out loud for 10 minutes",
        "location": "Desk",
    },
]


class HabitStackError(Exception):
    """Domain error with HTTP status code for habit-stacking."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS habit_intentions (
            intention_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            cue_routine TEXT NOT NULL,
            prep_action TEXT NOT NULL,
            duration_minutes INTEGER NOT NULL DEFAULT 20,
            location TEXT NOT NULL DEFAULT 'Desk',
            statement TEXT NOT NULL,
            checkins_completed INTEGER NOT NULL DEFAULT 0,
            checkins_total INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def create_implementation_intention(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    cue = str(payload.get("cue_routine") or "").strip()
    action = str(payload.get("prep_action") or "").strip()
    if not cue or not action:
        raise HabitStackError("cue_routine and prep_action are required.", 400)

    try:
        duration = max(5, min(180, int(payload.get("duration_minutes", 20))))
    except (TypeError, ValueError):
        duration = 20
    location = str(payload.get("location") or "Desk").strip()
    statement = f"When {cue}, I will {action} for {duration} minutes at {location}."

    intention_id = f"hab-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO habit_intentions (
                intention_id, user_id, cue_routine, prep_action, duration_minutes,
                location, statement, checkins_completed, checkins_total, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
            """,
            (intention_id, user_id, cue, action, duration, location, statement, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {"intention_id": intention_id, "statement": statement}


def record_adherence_checkin(user_id: str, intention_id: str, completed: bool = True) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM habit_intentions WHERE intention_id = ? AND user_id = ?",
            (intention_id, user_id),
        ).fetchone()
        if not row:
            raise HabitStackError("Implementation intention not found.", 404)

        new_total = int(row["checkins_total"]) + 1
        new_completed = int(row["checkins_completed"]) + (1 if completed else 0)
        conn.execute(
            "UPDATE habit_intentions SET checkins_completed = ?, checkins_total = ? WHERE intention_id = ?",
            (new_completed, new_total, intention_id),
        )
        conn.commit()
        rate = round((new_completed / new_total) * 100.0, 1) if new_total else 0.0
        return {"intention_id": intention_id, "adherence_pct": rate}
    finally:
        conn.close()


def list_intentions_dashboard(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM habit_intentions WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    intentions: List[Dict[str, Any]] = []
    for r in rows:
        total = int(r["checkins_total"])
        done = int(r["checkins_completed"])
        rate = round((done / total) * 100.0, 1) if total else 0.0
        intentions.append(
            {
                "intention_id": r["intention_id"],
                "cue_routine": r["cue_routine"],
                "prep_action": r["prep_action"],
                "duration_minutes": r["duration_minutes"],
                "location": r["location"],
                "statement": r["statement"],
                "checkins_completed": done,
                "checkins_total": total,
                "adherence_pct": rate,
            }
        )

    return {"suggestions": ROUTINE_SUGGESTIONS, "intentions": intentions}
