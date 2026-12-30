"""
Cognitive-Load Estimator for Session Planning.

Provides:
- Topic difficulty scoring
- Load estimation model (topic difficulty x duration x fatigue factor)
- Session-cap recommendations
- Performance correlation tracking in SQLite
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

TOPIC_DIFFICULTY: Dict[str, int] = {
    "dynamic_programming": 9,
    "graphs_trees": 8,
    "system_design": 8,
    "core_cs": 6,
    "sql_dbms": 6,
    "aptitude": 5,
    "behavioral": 4,
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS cognitive_load_sessions (
            session_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            topic TEXT NOT NULL,
            duration_minutes INTEGER NOT NULL,
            fatigue_level INTEGER NOT NULL,
            load_score INTEGER NOT NULL,
            recommended_cap_minutes INTEGER NOT NULL,
            performance_score INTEGER DEFAULT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def estimate_session_load(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    topic = str(payload.get("topic") or "dynamic_programming").strip().lower()
    difficulty = TOPIC_DIFFICULTY.get(topic, 6)
    duration = max(15, min(240, int(payload.get("duration_minutes", 60))))
    fatigue = max(1, min(5, int(payload.get("fatigue_level", 2))))
    perf = payload.get("performance_score")
    perf_val = max(1, min(10, int(perf))) if perf is not None and str(perf).strip() != "" else None

    raw_load = (difficulty * 6.5) + (duration / 4.0) + (fatigue * 4.0)
    load_score = min(100, round(raw_load))

    if load_score >= 80:
        cap = 50
        rec = "High cognitive load: cap this session at 50 min and follow with a 15-min break."
    elif load_score >= 60:
        cap = 75
        rec = "Moderate-high load: cap at 75 min; avoid stacking another hard topic immediately."
    else:
        cap = 90
        rec = "Sustainable load: up to 90 min is fine for this topic."

    session_id = f"cl-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO cognitive_load_sessions (
                session_id, user_id, topic, duration_minutes, fatigue_level,
                load_score, recommended_cap_minutes, performance_score, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (session_id, user_id, topic, duration, fatigue, load_score, cap, perf_val, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "session_id": session_id,
        "topic": topic,
        "difficulty": difficulty,
        "load_score": load_score,
        "recommended_cap_minutes": cap,
        "recommendation": rec,
    }


def get_load_dashboard(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM cognitive_load_sessions WHERE user_id = ? ORDER BY created_at DESC LIMIT 15",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    sessions = [dict(r) for r in rows]
    with_perf = [s for s in sessions if s["performance_score"] is not None]
    if with_perf:
        high_load = [s["performance_score"] for s in with_perf if s["load_score"] >= 75]
        normal_load = [s["performance_score"] for s in with_perf if s["load_score"] < 75]
        high_avg = round(sum(high_load) / len(high_load), 1) if high_load else None
        norm_avg = round(sum(normal_load) / len(normal_load), 1) if normal_load else None
        correlation = f"High-load sessions avg performance: {high_avg or 'N/A'}/10 vs Normal-load: {norm_avg or 'N/A'}/10."
    else:
        correlation = "Log post-session performance (1-10) to see load vs performance correlation."

    return {"sessions": sessions, "correlation": correlation}
