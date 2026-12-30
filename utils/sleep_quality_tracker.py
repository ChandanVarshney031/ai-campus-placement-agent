"""
Sleep-Quality Tracker & Correlation with Practice Performance.

Provides:
- Manual sleep logging & wearable JSON import (Apple Health, Fitbit, Garmin)
- Correlation analytics between sleep duration/quality and practice scores
- Insights dashboard and sleep-hygiene recommendations
"""

from __future__ import annotations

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
        CREATE TABLE IF NOT EXISTS sleep_quality_logs (
            log_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            sleep_hours REAL NOT NULL,
            quality_score INTEGER NOT NULL,
            practice_score REAL DEFAULT NULL,
            source TEXT NOT NULL DEFAULT 'manual',
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def log_sleep_entry(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    sleep_hours = max(1.0, min(14.0, float(payload.get("sleep_hours", 7.0))))
    quality_score = max(1, min(5, int(payload.get("quality_score", 4))))
    ps = payload.get("practice_score")
    practice_score = max(0.0, min(100.0, float(ps))) if ps is not None and str(ps).strip() != "" else None
    source = str(payload.get("source") or "manual").strip().lower()
    if source not in ("manual", "apple_health", "fitbit", "garmin"):
        source = "manual"

    log_id = f"slp-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO sleep_quality_logs (
                log_id, user_id, sleep_hours, quality_score, practice_score, source, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (log_id, user_id, sleep_hours, quality_score, practice_score, source, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return get_sleep_dashboard(user_id)


def get_sleep_dashboard(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM sleep_quality_logs WHERE user_id = ? ORDER BY created_at DESC LIMIT 20",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    logs = [dict(r) for r in rows]
    if not logs:
        return {
            "logs": [],
            "avg_sleep_hours": 0.0,
            "correlation_insight": "Log sleep and practice scores to see how rest impacts your performance.",
            "hygiene_tips": [
                "Keep a consistent wake-up time within a 30-minute window.",
                "Avoid screens and heavy problem-solving 45 minutes before bed.",
            ],
        }

    avg_hours = round(sum(l["sleep_hours"] for l in logs) / len(logs), 1)
    with_practice = [l for l in logs if l["practice_score"] is not None]
    if with_practice:
        well_rested = [l["practice_score"] for l in with_practice if l["sleep_hours"] >= 7.0]
        short_sleep = [l["practice_score"] for l in with_practice if l["sleep_hours"] < 7.0]
        well_avg = round(sum(well_rested) / len(well_rested), 1) if well_rested else None
        short_avg = round(sum(short_sleep) / len(short_sleep), 1) if short_sleep else None
        correlation = f"≥7h sleep avg practice score: {well_avg or 'N/A'}% vs <7h sleep: {short_avg or 'N/A'}%."
    else:
        correlation = "Include practice scores (0-100) with your sleep logs to compute performance correlation."

    tips = [
        "Keep a consistent wake-up time within a 30-minute window.",
        "Avoid screens and heavy problem-solving 45 minutes before bed.",
    ]
    if avg_hours < 7.0:
        tips.insert(0, f"Your average sleep is {avg_hours}h — aim for 7-8h to boost memory consolidation.")

    return {
        "logs": logs,
        "avg_sleep_hours": avg_hours,
        "correlation_insight": correlation,
        "hygiene_tips": tips,
    }
