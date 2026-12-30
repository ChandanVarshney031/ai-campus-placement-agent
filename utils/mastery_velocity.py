"""
Mastery-Velocity Analyzer to Identify Learning-Speed Patterns.

Provides:
- Mastery-event tracking per domain (DSA, System Design, Core CS, Aptitude, Behavioral)
- Velocity calculation per domain (points gained per study hour)
- Strength / weakness classification
- Personalized recommendations
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

DOMAINS: List[str] = ["dsa", "system_design", "core_cs", "aptitude", "behavioral"]


class MasteryVelocityError(Exception):
    """Domain error with HTTP status code for mastery-velocity analyzer."""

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
        CREATE TABLE IF NOT EXISTS mastery_velocity_events (
            event_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            domain TEXT NOT NULL,
            topic TEXT NOT NULL DEFAULT '',
            points_gained REAL NOT NULL DEFAULT 10.0,
            hours_spent REAL NOT NULL DEFAULT 1.0,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def record_mastery_event(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    domain = str(payload.get("domain") or "dsa").strip().lower()
    if domain not in DOMAINS:
        raise MasteryVelocityError(f"Invalid domain. Must be one of {DOMAINS}.", 400)

    topic = str(payload.get("topic") or "").strip()[:120]
    try:
        points_gained = max(1.0, min(100.0, float(payload.get("points_gained", 10.0))))
    except (TypeError, ValueError):
        points_gained = 10.0
    try:
        hours_spent = max(0.25, min(24.0, float(payload.get("hours_spent", 1.0))))
    except (TypeError, ValueError):
        hours_spent = 1.0

    event_id = f"mv-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO mastery_velocity_events (
                event_id, user_id, domain, topic, points_gained, hours_spent, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (event_id, user_id, domain, topic, points_gained, hours_spent, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "event_id": event_id,
        "domain": domain,
        "velocity": round(points_gained / hours_spent, 2),
        "created_at": now_iso,
    }


def get_velocity_dashboard(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            """
            SELECT domain,
                   COUNT(*) AS events_count,
                   SUM(points_gained) AS total_points,
                   SUM(hours_spent) AS total_hours
            FROM mastery_velocity_events
            WHERE user_id = ?
            GROUP BY domain
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    domains_out: List[Dict[str, Any]] = []
    recommendations: List[str] = []

    for r in rows:
        pts = float(r["total_points"] or 0.0)
        hrs = float(r["total_hours"] or 1.0)
        velocity = round(pts / hrs, 2)

        if velocity >= 12.0:
            classification = "Fast-Track Strength"
        elif velocity >= 7.0:
            classification = "Steady Progress"
        else:
            classification = "Needs Focus"
            recommendations.append(
                f"{r['domain'].upper()} velocity is {velocity} pts/hr — try shorter, spaced-repetition drills to boost retention."
            )

        domains_out.append(
            {
                "domain": r["domain"],
                "events_count": int(r["events_count"]),
                "total_points": round(pts, 1),
                "total_hours": round(hrs, 1),
                "velocity_pts_per_hr": velocity,
                "classification": classification,
            }
        )

    domains_out.sort(key=lambda d: d["velocity_pts_per_hr"], reverse=True)
    if not recommendations and domains_out:
        recommendations.append("All active domains show healthy learning velocity. Keep your current cadence!")

    return {
        "domains": domains_out,
        "recommendations": recommendations,
    }
