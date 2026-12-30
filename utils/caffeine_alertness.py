"""
Caffeine & Alertness Optimizer for Study Timing.

Provides:
- Caffeine intake logging (beverage, mg, intake time, target bedtime)
- Half-life alertness modeling (5-hour caffeine half-life)
- Optimal study-timing recommendations
- Sleep-impact warnings at target bedtime
- Effectiveness tracking
"""

from __future__ import annotations

import math
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

CAFFEINE_HALF_LIFE_HOURS: float = 5.0

BEVERAGE_MG: Dict[str, int] = {
    "espresso": 65,
    "drip_coffee": 95,
    "green_tea": 35,
    "energy_drink": 150,
    "custom": 80,
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS caffeine_logs (
            log_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            beverage TEXT NOT NULL,
            caffeine_mg INTEGER NOT NULL,
            hours_until_bedtime REAL NOT NULL,
            bedtime_remaining_mg REAL NOT NULL,
            sleep_warning INTEGER NOT NULL DEFAULT 0,
            effectiveness_rating INTEGER DEFAULT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def remaining_caffeine_mg(initial_mg: float, hours_elapsed: float) -> float:
    if hours_elapsed <= 0:
        return round(initial_mg, 1)
    return round(initial_mg * math.pow(0.5, hours_elapsed / CAFFEINE_HALF_LIFE_HOURS), 1)


def log_caffeine_intake(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    beverage = str(payload.get("beverage") or "drip_coffee").strip().lower()
    default_mg = BEVERAGE_MG.get(beverage, 95)
    try:
        caffeine_mg = max(10, min(600, int(payload.get("caffeine_mg") or default_mg)))
    except (TypeError, ValueError):
        caffeine_mg = default_mg

    try:
        hours_until_bedtime = max(1.0, min(24.0, float(payload.get("hours_until_bedtime", 9.0))))
    except (TypeError, ValueError):
        hours_until_bedtime = 9.0

    eff = payload.get("effectiveness_rating")
    eff_val = max(1, min(5, int(eff))) if eff is not None and str(eff).strip() != "" else None

    bedtime_mg = remaining_caffeine_mg(caffeine_mg, hours_until_bedtime)
    sleep_warning = 1 if bedtime_mg >= 50.0 else 0

    log_id = f"caf-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO caffeine_logs (
                log_id, user_id, beverage, caffeine_mg, hours_until_bedtime,
                bedtime_remaining_mg, sleep_warning, effectiveness_rating, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                log_id,
                user_id,
                beverage,
                caffeine_mg,
                hours_until_bedtime,
                bedtime_mg,
                sleep_warning,
                eff_val,
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return get_caffeine_dashboard(user_id)


def get_caffeine_dashboard(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM caffeine_logs WHERE user_id = ? ORDER BY created_at DESC LIMIT 15",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    logs = [dict(r) for r in rows]
    rated = [l["effectiveness_rating"] for l in logs if l["effectiveness_rating"] is not None]
    avg_eff = round(sum(rated) / len(rated), 1) if rated else None

    latest = logs[0] if logs else None
    if latest and latest["sleep_warning"]:
        recommendation = (
            f"Sleep-impact warning: ~{latest['bedtime_remaining_mg']} mg projected at bedtime. "
            "Shift caffeine intake at least 9-10 hours before sleep."
        )
    elif latest:
        recommendation = (
            f"Optimal focus window: 30-90 min post-intake. Projected bedtime level is low ({latest['bedtime_remaining_mg']} mg)."
        )
    else:
        recommendation = "Log your caffeine intake to model peak study alertness and bedtime sleep impact."

    return {
        "logs": logs,
        "avg_effectiveness": avg_eff,
        "recommendation": recommendation,
    }
