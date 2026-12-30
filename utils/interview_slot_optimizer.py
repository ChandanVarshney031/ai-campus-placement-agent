"""
Interview Slot Optimizer for Prep Time Allocation.

Provides:
- Slot-import flow (manual entry or .ics calendar sync)
- Priority scoring (offer likelihood x deadline urgency)
- Auto-generated prep micro-schedules between interview slots
- Buffer recommendations (warm-up & cool-down windows)
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from db.connection import open_sqlite_connection


class InterviewOptimizerError(Exception):
    """Domain error with HTTP status code for interview slot optimizer."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS interview_slots (
            slot_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            company TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'Software Engineer',
            round_type TEXT NOT NULL DEFAULT 'Technical',
            start_iso TEXT NOT NULL,
            duration_minutes INTEGER NOT NULL DEFAULT 60,
            offer_likelihood REAL NOT NULL DEFAULT 0.5,
            source TEXT NOT NULL DEFAULT 'manual',
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def compute_slot_priority(offer_likelihood: float, start_dt: datetime, now_dt: Optional[datetime] = None) -> float:
    """
    Priority score = offer_likelihood (0.1..1.0) * deadline urgency (1.0..3.0) * 100.
    Closer deadlines receive higher urgency weight.
    """
    now = now_dt or _utc_now()
    if start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=timezone.utc)
    hours_until = max(1.0, (start_dt - now).total_seconds() / 3600.0)
    if hours_until <= 24:
        urgency = 3.0
    elif hours_until <= 72:
        urgency = 2.2
    elif hours_until <= 168:
        urgency = 1.5
    else:
        urgency = 1.0
    likelihood = max(0.1, min(1.0, float(offer_likelihood)))
    return round(likelihood * urgency * 100.0, 1)


def import_interview_slot(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    company = str(payload.get("company") or "").strip()
    start_iso = str(payload.get("start_iso") or "").strip()
    if not company or not start_iso:
        raise InterviewOptimizerError("company and start_iso are required.", 400)

    try:
        datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
    except ValueError:
        raise InterviewOptimizerError("Invalid start_iso format. Use ISO-8601 (e.g. 2026-12-28T10:00).", 400)

    role = str(payload.get("role") or "Software Engineer").strip()
    round_type = str(payload.get("round_type") or "Technical").strip()
    try:
        duration_minutes = max(15, min(240, int(payload.get("duration_minutes", 60))))
    except (TypeError, ValueError):
        duration_minutes = 60

    try:
        offer_likelihood = max(0.1, min(1.0, float(payload.get("offer_likelihood", 0.6))))
    except (TypeError, ValueError):
        offer_likelihood = 0.6

    source = str(payload.get("source") or "manual").strip().lower()
    if source not in ("manual", "calendar_sync"):
        source = "manual"

    slot_id = f"slot-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now().isoformat()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO interview_slots (
                slot_id, user_id, company, role, round_type, start_iso,
                duration_minutes, offer_likelihood, source, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                slot_id,
                user_id,
                company,
                role,
                round_type,
                start_iso,
                duration_minutes,
                offer_likelihood,
                source,
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {"slot_id": slot_id, "company": company, "start_iso": start_iso}


def list_interview_slots(user_id: str) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM interview_slots WHERE user_id = ? ORDER BY start_iso ASC",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    now = _utc_now()
    slots: List[Dict[str, Any]] = []
    for r in rows:
        start_dt = datetime.fromisoformat(r["start_iso"].replace("Z", "+00:00"))
        priority = compute_slot_priority(r["offer_likelihood"], start_dt, now)
        slots.append(
            {
                "slot_id": r["slot_id"],
                "company": r["company"],
                "role": r["role"],
                "round_type": r["round_type"],
                "start_iso": r["start_iso"],
                "duration_minutes": r["duration_minutes"],
                "offer_likelihood": r["offer_likelihood"],
                "priority_score": priority,
                "source": r["source"],
            }
        )
    return slots


def delete_interview_slot(user_id: str, slot_id: str) -> None:
    conn = _get_conn()
    try:
        conn.execute(
            "DELETE FROM interview_slots WHERE slot_id = ? AND user_id = ?",
            (slot_id, user_id),
        )
        conn.commit()
    finally:
        conn.close()


def optimize_prep_schedule(user_id: str, buffer_minutes: int = 20) -> Dict[str, Any]:
    """
    Generates prep micro-schedules between consecutive interview slots and
    provides warm-up / cool-down buffer recommendations.
    """
    slots = list_interview_slots(user_id)
    if not slots:
        return {
            "slots": [],
            "micro_schedule": [],
            "buffer_recommendations": [],
        }

    try:
        buf = max(10, min(60, int(buffer_minutes)))
    except (TypeError, ValueError):
        buf = 20

    micro_schedule: List[Dict[str, Any]] = []
    buffer_recommendations: List[Dict[str, Any]] = []

    for idx, slot in enumerate(slots):
        start_dt = datetime.fromisoformat(slot["start_iso"].replace("Z", "+00:00"))
        end_dt = start_dt + timedelta(minutes=slot["duration_minutes"])

        buffer_recommendations.append(
            {
                "slot_id": slot["slot_id"],
                "company": slot["company"],
                "warmup_window": f"{(start_dt - timedelta(minutes=buf)).strftime('%Y-%m-%d %H:%M')} - {start_dt.strftime('%H:%M')}",
                "cooldown_window": f"{end_dt.strftime('%Y-%m-%d %H:%M')} - {(end_dt + timedelta(minutes=buf)).strftime('%H:%M')}",
                "note": f"Reserve {buf}m warm-up (mic/notes check) and {buf}m cool-down.",
            }
        )

        if idx + 1 < len(slots):
            next_slot = slots[idx + 1]
            next_start = datetime.fromisoformat(next_slot["start_iso"].replace("Z", "+00:00"))
            gap_minutes = int((next_start - end_dt).total_seconds() // 60)
            usable_minutes = gap_minutes - (2 * buf)
            if usable_minutes >= 20:
                prep_start = end_dt + timedelta(minutes=buf)
                prep_end = next_start - timedelta(minutes=buf)
                focus = f"{next_slot['company']} ({next_slot['round_type']}) - Priority {next_slot['priority_score']}"
                micro_schedule.append(
                    {
                        "target_company": next_slot["company"],
                        "start": prep_start.strftime("%Y-%m-%d %H:%M"),
                        "end": prep_end.strftime("%Y-%m-%d %H:%M"),
                        "duration_minutes": usable_minutes,
                        "focus": focus,
                    }
                )
            elif gap_minutes >= 0:
                buffer_recommendations.append(
                    {
                        "slot_id": next_slot["slot_id"],
                        "company": next_slot["company"],
                        "warmup_window": "Tight turnaround",
                        "cooldown_window": f"Only {gap_minutes}m between {slot['company']} and {next_slot['company']}",
                        "note": "Avoid heavy cramming; use this gap strictly for hydration and reset.",
                    }
                )

    return {
        "slots": sorted(slots, key=lambda s: s["priority_score"], reverse=True),
        "micro_schedule": micro_schedule,
        "buffer_recommendations": buffer_recommendations,
    }
