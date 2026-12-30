"""
Distraction-Log Analyzer with Countermeasures.

Provides:
- Low-friction distraction logger
- Analytics dashboard (top triggers, minutes lost)
- Countermeasure recommendations per distraction category
- Focus-score correlation
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

COUNTERMEASURES: Dict[str, str] = {
    "phone_social": "Enable Focus/DND mode and place your phone in another room during study blocks.",
    "tab_switching": "Use a single-tab browser window and a 25-minute Pomodoro timer.",
    "noise_environment": "Use noise-canceling headphones or instrumental focus audio.",
    "fatigue": "Take a 10-minute hydration/walk break before resuming.",
    "notifications": "Mute desktop Slack/Discord/email notifications for 60 minutes.",
}


class DistractionError(Exception):
    """Domain error with HTTP status code for distraction analyzer."""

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
        CREATE TABLE IF NOT EXISTS distraction_logs (
            log_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            category TEXT NOT NULL,
            minutes_lost INTEGER NOT NULL DEFAULT 10,
            focus_score INTEGER NOT NULL DEFAULT 7,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def log_distraction(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    category = str(payload.get("category") or "phone_social").strip().lower()
    if category not in COUNTERMEASURES:
        category = "phone_social"

    try:
        minutes_lost = max(1, min(180, int(payload.get("minutes_lost", 10))))
    except (TypeError, ValueError):
        minutes_lost = 10

    try:
        focus_score = max(1, min(10, int(payload.get("focus_score", 7))))
    except (TypeError, ValueError):
        focus_score = 7

    note = str(payload.get("note") or "").strip()[:300]
    log_id = f"dist-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO distraction_logs (
                log_id, user_id, category, minutes_lost, focus_score, note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (log_id, user_id, category, minutes_lost, focus_score, note, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "log_id": log_id,
        "category": category,
        "minutes_lost": minutes_lost,
        "focus_score": focus_score,
        "countermeasure": COUNTERMEASURES[category],
        "created_at": now_iso,
    }


def get_distraction_analytics(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM distraction_logs WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    if not rows:
        return {
            "total_logs": 0,
            "total_minutes_lost": 0,
            "avg_focus_score": 10.0,
            "top_triggers": [],
            "recommendations": [],
            "correlation_insight": "Log distractions during study sessions to see focus-score correlations.",
            "logs": [],
        }

    total_minutes = sum(int(r["minutes_lost"]) for r in rows)
    avg_focus = round(sum(int(r["focus_score"]) for r in rows) / len(rows), 1)

    by_cat: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        cat = r["category"]
        if cat not in by_cat:
            by_cat[cat] = {"category": cat, "count": 0, "minutes_lost": 0}
        by_cat[cat]["count"] += 1
        by_cat[cat]["minutes_lost"] += int(r["minutes_lost"])

    top_triggers = sorted(by_cat.values(), key=lambda x: x["minutes_lost"], reverse=True)
    recommendations = [
        {
            "category": t["category"],
            "minutes_lost": t["minutes_lost"],
            "countermeasure": COUNTERMEASURES.get(t["category"], ""),
        }
        for t in top_triggers[:3]
    ]

    low_focus_logs = [r for r in rows if int(r["minutes_lost"]) >= 15]
    if low_focus_logs:
        low_avg = round(sum(int(r["focus_score"]) for r in low_focus_logs) / len(low_focus_logs), 1)
        correlation_insight = f"Sessions with ≥15m distractions averaged a {low_avg}/10 focus score vs {avg_focus}/10 overall."
    else:
        correlation_insight = f"Short distractions (<15m) kept your average focus score at {avg_focus}/10."

    # Time-of-day pattern detection & blocker recommendations
    time_buckets: Dict[str, int] = {"morning": 0, "afternoon": 0, "evening": 0, "late_night": 0}
    for r in rows:
        try:
            hr = datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")).hour
        except ValueError:
            hr = 14
        if 5 <= hr < 12:
            time_buckets["morning"] += 1
        elif 12 <= hr < 17:
            time_buckets["afternoon"] += 1
        elif 17 <= hr < 22:
            time_buckets["evening"] += 1
        else:
            time_buckets["late_night"] += 1

    peak_window = max(time_buckets, key=lambda k: time_buckets[k])
    blocker_recommendations = [
        "Use a browser site-blocker (e.g., LeechBlock / StayFocusd) during your peak distraction window.",
        f"Peak distraction window detected: {peak_window.replace('_', ' ').title()} — schedule lighter or shorter blocks then.",
    ]

    return {
        "total_logs": len(rows),
        "total_minutes_lost": total_minutes,
        "avg_focus_score": avg_focus,
        "top_triggers": top_triggers,
        "recommendations": recommendations,
        "peak_distraction_window": peak_window,
        "blocker_recommendations": blocker_recommendations,
        "correlation_insight": correlation_insight,
        "logs": [dict(r) for r in rows[:20]],
    }
