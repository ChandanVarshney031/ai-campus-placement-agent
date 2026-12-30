"""
Burnout-Risk Dashboard with Intervention Suggestions.

Provides:
- Risk-signal extraction (study hours, consecutive days, sleep, stress)
- Risk-scoring model (0-100) and tier classification
- Intervention workflow with completion tracking
- Opt-out controls for student privacy
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS burnout_checkins (
            checkin_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            daily_hours REAL NOT NULL,
            consecutive_days INTEGER NOT NULL,
            sleep_hours REAL NOT NULL,
            stress_level INTEGER NOT NULL,
            risk_score INTEGER NOT NULL,
            risk_level TEXT NOT NULL,
            interventions_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS burnout_preferences (
            user_id TEXT PRIMARY KEY,
            opted_out INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def set_burnout_opt_out(user_id: str, opted_out: bool) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO burnout_preferences (user_id, opted_out, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                opted_out = excluded.opted_out,
                updated_at = excluded.updated_at
            """,
            (user_id, 1 if opted_out else 0, _utc_now_iso()),
        )
        conn.commit()
    finally:
        conn.close()
    return {"user_id": user_id, "opted_out": bool(opted_out)}


def get_burnout_opt_out(user_id: str) -> bool:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT opted_out FROM burnout_preferences WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return bool(row["opted_out"]) if row else False
    finally:
        conn.close()


def evaluate_burnout_risk(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    daily_hours = max(0.0, min(18.0, float(payload.get("daily_hours", 4.0))))
    consecutive_days = max(0, min(60, int(payload.get("consecutive_days", 3))))
    sleep_hours = max(2.0, min(12.0, float(payload.get("sleep_hours", 7.0))))
    stress_level = max(1, min(5, int(payload.get("stress_level", 3))))

    score = 0
    interventions: List[str] = []

    if daily_hours >= 9.0:
        score += 30
        interventions.append("Cap daily prep at 6 hours and insert a mandatory 60-min evening break.")
    elif daily_hours >= 7.0:
        score += 18

    if consecutive_days >= 10:
        score += 25
        interventions.append("Schedule a full 24-hour rest day with zero coding or mock tests.")
    elif consecutive_days >= 6:
        score += 15

    if sleep_hours < 6.0:
        score += 25
        interventions.append("Prioritize 7+ hours of sleep tonight; defer late-night cramming.")
    elif sleep_hours < 7.0:
        score += 12

    score += stress_level * 5
    if stress_level >= 4:
        interventions.append("Switch next session to low-friction flashcard review or a peer check-in.")

    score = min(100, score)
    if score >= 75:
        level = "Critical"
    elif score >= 50:
        level = "High"
    elif score >= 25:
        level = "Moderate"
    else:
        level = "Low"

    if not interventions:
        interventions.append("Burnout risk is low. Maintain your balanced pace and regular rest days.")

    checkin_id = f"brn-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO burnout_checkins (
                checkin_id, user_id, daily_hours, consecutive_days, sleep_hours,
                stress_level, risk_score, risk_level, interventions_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                checkin_id,
                user_id,
                daily_hours,
                consecutive_days,
                sleep_hours,
                stress_level,
                score,
                level,
                json.dumps(interventions),
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return get_burnout_dashboard(user_id)


def get_burnout_dashboard(user_id: str) -> Dict[str, Any]:
    opted_out = get_burnout_opt_out(user_id)
    if opted_out:
        return {
            "opted_out": True,
            "risk_score": 0,
            "risk_level": "Opted Out",
            "interventions": [],
            "history": [],
        }

    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM burnout_checkins WHERE user_id = ? ORDER BY created_at DESC LIMIT 10",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return {
            "opted_out": False,
            "risk_score": 0,
            "risk_level": "Low",
            "interventions": ["Log a quick check-in to monitor burnout risk."],
            "history": [],
        }

    latest = rows[0]
    return {
        "opted_out": False,
        "risk_score": latest["risk_score"],
        "risk_level": latest["risk_level"],
        "interventions": json.loads(latest["interventions_json"]),
        "history": [
            {
                "checkin_id": r["checkin_id"],
                "risk_score": r["risk_score"],
                "risk_level": r["risk_level"],
                "daily_hours": r["daily_hours"],
                "sleep_hours": r["sleep_hours"],
                "created_at": r["created_at"],
            }
            for r in rows
        ],
    }
