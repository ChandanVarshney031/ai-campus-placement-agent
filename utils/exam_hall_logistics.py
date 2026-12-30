"""
Exam Hall Logistics Planner for Campus Placement Drives.

Provides:
- Per-drive logistics cards (auto-filled from drive registration or manual entry)
- Printable carry-checklist with completion tracking
- Route & time buffer calculator (recommended leave-by time)
- Post-drive check-in prompt (attendance, outcome, notes)
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from db.connection import open_sqlite_connection

DEFAULT_CARRY_CHECKLIST: List[str] = [
    "College ID Card & Government Photo ID",
    "Printed Admit Card / Drive Registration Slip",
    "2-3 Printed Copies of Updated Resume",
    "Blue/Black Pens, Pencil & Rough Pad",
    "Fully Charged Laptop + Charger (if coding round)",
    "Water Bottle & Light Snack",
]


class ExamHallLogisticsError(Exception):
    """Domain error with HTTP status code for exam hall logistics."""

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
        CREATE TABLE IF NOT EXISTS exam_hall_drives (
            drive_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            company TEXT NOT NULL,
            venue TEXT NOT NULL,
            hall_room TEXT NOT NULL DEFAULT '',
            reporting_iso TEXT NOT NULL,
            commute_minutes INTEGER NOT NULL DEFAULT 30,
            buffer_minutes INTEGER NOT NULL DEFAULT 25,
            leave_by_iso TEXT NOT NULL,
            checklist_json TEXT NOT NULL,
            checkin_status TEXT NOT NULL DEFAULT 'pending',
            checkin_notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def compute_leave_by_iso(reporting_iso: str, commute_minutes: int, buffer_minutes: int) -> str:
    try:
        rep_dt = datetime.fromisoformat(reporting_iso.replace("Z", "+00:00"))
    except ValueError:
        raise ExamHallLogisticsError("Invalid reporting_iso format. Use ISO-8601 (e.g. 2026-12-28T09:00).", 400)
    total_offset = max(0, int(commute_minutes)) + max(0, int(buffer_minutes))
    leave_dt = rep_dt - timedelta(minutes=total_offset)
    return leave_dt.isoformat(timespec="minutes")


def create_drive_logistics(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    company = str(payload.get("company") or "").strip()
    venue = str(payload.get("venue") or "").strip()
    reporting_iso = str(payload.get("reporting_iso") or "").strip()
    if not company or not venue or not reporting_iso:
        raise ExamHallLogisticsError("company, venue, and reporting_iso are required.", 400)

    hall_room = str(payload.get("hall_room") or "").strip()
    try:
        commute_minutes = max(0, min(300, int(payload.get("commute_minutes", 30))))
    except (TypeError, ValueError):
        commute_minutes = 30
    try:
        buffer_minutes = max(0, min(180, int(payload.get("buffer_minutes", 25))))
    except (TypeError, ValueError):
        buffer_minutes = 25

    leave_by_iso = compute_leave_by_iso(reporting_iso, commute_minutes, buffer_minutes)
    checklist = [{"label": item, "checked": False} for item in DEFAULT_CARRY_CHECKLIST]
    drive_id = f"drv-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO exam_hall_drives (
                drive_id, user_id, company, venue, hall_room, reporting_iso,
                commute_minutes, buffer_minutes, leave_by_iso, checklist_json,
                checkin_status, checkin_notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', '', ?)
            """,
            (
                drive_id,
                user_id,
                company,
                venue,
                hall_room,
                reporting_iso,
                commute_minutes,
                buffer_minutes,
                leave_by_iso,
                json.dumps(checklist),
                now_iso,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM exam_hall_drives WHERE drive_id = ?", (drive_id,)).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "drive_id": row["drive_id"],
        "company": row["company"],
        "venue": row["venue"],
        "hall_room": row["hall_room"],
        "reporting_iso": row["reporting_iso"],
        "commute_minutes": row["commute_minutes"],
        "buffer_minutes": row["buffer_minutes"],
        "leave_by_iso": row["leave_by_iso"],
        "checklist": json.loads(row["checklist_json"]),
        "checkin_status": row["checkin_status"],
        "checkin_notes": row["checkin_notes"],
        "created_at": row["created_at"],
    }


def list_drive_logistics(user_id: str) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM exam_hall_drives WHERE user_id = ? ORDER BY reporting_iso ASC",
            (user_id,),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]
    finally:
        conn.close()


def update_drive_checklist(user_id: str, drive_id: str, checklist: List[Dict[str, Any]]) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT drive_id FROM exam_hall_drives WHERE drive_id = ? AND user_id = ?",
            (drive_id, user_id),
        ).fetchone()
        if not row:
            raise ExamHallLogisticsError("Drive logistics card not found.", 404)
        conn.execute(
            "UPDATE exam_hall_drives SET checklist_json = ? WHERE drive_id = ?",
            (json.dumps(checklist), drive_id),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM exam_hall_drives WHERE drive_id = ?", (drive_id,)).fetchone()
        return _row_to_dict(updated)
    finally:
        conn.close()


def submit_post_drive_checkin(user_id: str, drive_id: str, status: str, notes: str = "") -> Dict[str, Any]:
    if status not in ("pending", "attended", "cleared", "missed", "rescheduled"):
        raise ExamHallLogisticsError("Invalid check-in status.", 400)
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT drive_id FROM exam_hall_drives WHERE drive_id = ? AND user_id = ?",
            (drive_id, user_id),
        ).fetchone()
        if not row:
            raise ExamHallLogisticsError("Drive logistics card not found.", 404)
        conn.execute(
            "UPDATE exam_hall_drives SET checkin_status = ?, checkin_notes = ? WHERE drive_id = ?",
            (status, notes[:500], drive_id),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM exam_hall_drives WHERE drive_id = ?", (drive_id,)).fetchone()
        return _row_to_dict(updated)
    finally:
        conn.close()
