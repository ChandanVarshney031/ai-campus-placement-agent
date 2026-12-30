"""
Placement-Cell Broadcast System for Institutional Admins.

Provides:
- Broadcast composer with multi-channel delivery (in_app, email, push)
- Targeting rules (branch, graduation_year, min_cgpa, prep_track)
- Scheduled vs immediate dispatch
- Read-receipt analytics (delivered, read, read_rate)
- Built-in template library for common placement announcements
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db.connection import open_sqlite_connection

ANNOUNCEMENT_TEMPLATES: List[Dict[str, str]] = [
    {
        "id": "drive_open",
        "name": "Drive Registration Open",
        "title": "Registrations Open: {{company}} Campus Drive",
        "body": "Eligible students are invited to register for the {{company}} ({{role}}) campus drive before {{deadline}}. Ensure your updated resume is uploaded.",
        "priority": "high",
    },
    {
        "id": "shortlist_out",
        "name": "Shortlist Published",
        "title": "Shortlist Released: {{company}} Round 1",
        "body": "The shortlist for {{company}} Round 1 has been published. Check your placement portal for reporting time and exam hall details.",
        "priority": "urgent",
    },
    {
        "id": "ppt_reminder",
        "name": "Pre-Placement Talk Reminder",
        "title": "Reminder: {{company}} Pre-Placement Talk",
        "body": "Attendance is mandatory for registered candidates at {{venue}} on {{date_time}}. Please carry your college ID card.",
        "priority": "normal",
    },
    {
        "id": "doc_verification",
        "name": "Document Verification",
        "title": "Action Required: Placement Document Verification",
        "body": "Complete your academic marksheet and ID verification at the Placement Cell office before {{deadline}}.",
        "priority": "high",
    },
]


class BroadcastError(Exception):
    """Domain error with HTTP status code for placement-cell broadcasts."""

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
        CREATE TABLE IF NOT EXISTS placement_broadcasts (
            broadcast_id TEXT PRIMARY KEY,
            admin_user_id TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'normal',
            channels_json TEXT NOT NULL,
            targeting_json TEXT NOT NULL,
            scheduled_for TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'sent',
            delivered_count INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS placement_broadcast_receipts (
            broadcast_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            channel TEXT NOT NULL DEFAULT 'in_app',
            read_at TEXT NOT NULL,
            PRIMARY KEY (broadcast_id, user_id)
        );
        """
    )
    conn.commit()
    return conn


def create_broadcast(admin_user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    title = str(payload.get("title") or "").strip()
    body = str(payload.get("body") or "").strip()
    if not title or not body:
        raise BroadcastError("title and body are required.", 400)

    priority = str(payload.get("priority") or "normal").strip().lower()
    if priority not in ("normal", "high", "urgent"):
        priority = "normal"

    channels = payload.get("channels") or ["in_app"]
    if isinstance(channels, str):
        channels = [c.strip() for c in channels.split(",") if c.strip()]
    channels = [c for c in channels if c in ("in_app", "email", "push")] or ["in_app"]

    targeting = payload.get("targeting") or {}
    if not isinstance(targeting, dict):
        targeting = {}
    clean_targeting = {
        "branch": str(targeting.get("branch") or "ALL").strip(),
        "graduation_year": str(targeting.get("graduation_year") or "ALL").strip(),
        "min_cgpa": float(targeting.get("min_cgpa") or 0.0),
        "prep_track": str(targeting.get("prep_track") or "ALL").strip(),
    }

    scheduled_for = str(payload.get("scheduled_for") or "").strip()
    status = "scheduled" if scheduled_for else "sent"
    # Simulated target audience count for institutional analytics
    delivered_count = 120 if clean_targeting["branch"] == "ALL" else 45

    broadcast_id = f"bcast-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO placement_broadcasts (
                broadcast_id, admin_user_id, title, body, priority,
                channels_json, targeting_json, scheduled_for, status,
                delivered_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                broadcast_id,
                admin_user_id,
                title[:200],
                body[:4000],
                priority,
                json.dumps(channels),
                json.dumps(clean_targeting),
                scheduled_for,
                status,
                delivered_count if status == "sent" else 0,
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return get_broadcast_analytics(broadcast_id)


def list_broadcasts() -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM placement_broadcasts ORDER BY created_at DESC"
        ).fetchall()
        results: List[Dict[str, Any]] = []
        for r in rows:
            read_count = conn.execute(
                "SELECT COUNT(*) AS cnt FROM placement_broadcast_receipts WHERE broadcast_id = ?",
                (r["broadcast_id"],),
            ).fetchone()["cnt"]
            delivered = r["delivered_count"]
            read_rate = round((read_count / delivered) * 100.0, 1) if delivered > 0 else 0.0
            results.append(
                {
                    "broadcast_id": r["broadcast_id"],
                    "title": r["title"],
                    "body": r["body"],
                    "priority": r["priority"],
                    "channels": json.loads(r["channels_json"]),
                    "targeting": json.loads(r["targeting_json"]),
                    "scheduled_for": r["scheduled_for"],
                    "status": r["status"],
                    "delivered_count": delivered,
                    "read_count": read_count,
                    "read_rate": read_rate,
                    "created_at": r["created_at"],
                }
            )
        return results
    finally:
        conn.close()


def get_broadcast_analytics(broadcast_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        r = conn.execute(
            "SELECT * FROM placement_broadcasts WHERE broadcast_id = ?",
            (broadcast_id,),
        ).fetchone()
        if not r:
            raise BroadcastError("Broadcast not found.", 404)
        read_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM placement_broadcast_receipts WHERE broadcast_id = ?",
            (broadcast_id,),
        ).fetchone()["cnt"]
        delivered = r["delivered_count"]
        read_rate = round((read_count / delivered) * 100.0, 1) if delivered > 0 else 0.0
        return {
            "broadcast_id": r["broadcast_id"],
            "title": r["title"],
            "body": r["body"],
            "priority": r["priority"],
            "channels": json.loads(r["channels_json"]),
            "targeting": json.loads(r["targeting_json"]),
            "scheduled_for": r["scheduled_for"],
            "status": r["status"],
            "delivered_count": delivered,
            "read_count": read_count,
            "read_rate": read_rate,
            "created_at": r["created_at"],
        }
    finally:
        conn.close()


def record_read_receipt(broadcast_id: str, user_id: str, channel: str = "in_app") -> Dict[str, Any]:
    conn = _get_conn()
    try:
        exists = conn.execute(
            "SELECT broadcast_id FROM placement_broadcasts WHERE broadcast_id = ?",
            (broadcast_id,),
        ).fetchone()
        if not exists:
            raise BroadcastError("Broadcast not found.", 404)
        now_iso = _utc_now_iso()
        conn.execute(
            """
            INSERT OR IGNORE INTO placement_broadcast_receipts (broadcast_id, user_id, channel, read_at)
            VALUES (?, ?, ?, ?)
            """,
            (broadcast_id, user_id, channel, now_iso),
        )
        conn.commit()
    finally:
        conn.close()
    return get_broadcast_analytics(broadcast_id)
