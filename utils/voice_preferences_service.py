"""
Per-Student Voice Feedback Settings Persistence (#2717).

Stores ONLY preferences (`custom_fillers`, `pace_min_wpm`, `pace_max_wpm`) and
optional aggregate numeric pace metrics per session (`wpm`, `filler_count`,
`pace_target_min`, `pace_target_max`, `within_target`).
NEVER stores or accepts audio blobs or speech transcripts — all speech analysis
runs strictly locally in the student's browser.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Dict, List, Optional

from db.connection import get_db_connection
from utils.utc_datetime import utc_now_iso

DEFAULT_PACE_MIN_WPM = 110
DEFAULT_PACE_MAX_WPM = 165


def ensure_voice_preferences_tables(conn: sqlite3.Connection) -> None:
    """Creates per-student voice settings and aggregate pace progress tables."""
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS voice_feedback_preferences (
            student_id TEXT PRIMARY KEY,
            custom_fillers_json TEXT NOT NULL DEFAULT '[]',
            pace_min_wpm INTEGER NOT NULL DEFAULT 110,
            pace_max_wpm INTEGER NOT NULL DEFAULT 165,
            updated_at TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS voice_pace_progress (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            wpm INTEGER NOT NULL,
            filler_count INTEGER NOT NULL DEFAULT 0,
            pace_target_min INTEGER NOT NULL,
            pace_target_max INTEGER NOT NULL,
            within_target INTEGER NOT NULL DEFAULT 0,
            recorded_at TEXT NOT NULL,
            UNIQUE(student_id, session_id)
        )
    """)
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_vpp_student ON voice_pace_progress(student_id, recorded_at DESC)"
    )
    conn.commit()


def normalize_custom_fillers(raw_fillers: Any) -> List[str]:
    items: List[Any]
    if isinstance(raw_fillers, list):
        items = raw_fillers
    elif isinstance(raw_fillers, str):
        items = raw_fillers.replace("\n", ",").split(",")
    else:
        items = []

    seen = set()
    cleaned: List[str] = []
    for item in items:
        norm = " ".join(str(item or "").strip().lower().split())
        if not norm or norm in seen:
            continue
        seen.add(norm)
        cleaned.append(norm)
    return cleaned


def normalize_pace_range(min_wpm: Any, max_wpm: Any) -> tuple[int, int]:
    try:
        min_val = int(round(float(min_wpm)))
    except (TypeError, ValueError):
        min_val = DEFAULT_PACE_MIN_WPM
    try:
        max_val = int(round(float(max_wpm)))
    except (TypeError, ValueError):
        max_val = DEFAULT_PACE_MAX_WPM

    if min_val <= 0:
        min_val = DEFAULT_PACE_MIN_WPM
    if max_val <= 0:
        max_val = DEFAULT_PACE_MAX_WPM

    min_val = max(60, min(230, min_val))
    max_val = max(70, min(240, max_val))
    if min_val > max_val:
        min_val, max_val = max_val, min_val
    return min_val, max_val


def get_voice_preferences(student_id: Optional[str]) -> Dict[str, Any]:
    """Returns per-student custom filler words and target WPM pace range."""
    clean_id = str(student_id or "default_student").strip() or "default_student"
    with get_db_connection() as conn:
        ensure_voice_preferences_tables(conn)
        row = conn.execute(
            "SELECT * FROM voice_feedback_preferences WHERE student_id = ?",
            (clean_id,),
        ).fetchone()
        if not row:
            return {
                "student_id": clean_id,
                "custom_fillers": [],
                "pace_min_wpm": DEFAULT_PACE_MIN_WPM,
                "pace_max_wpm": DEFAULT_PACE_MAX_WPM,
                "pace_target_label": f"{DEFAULT_PACE_MIN_WPM}-{DEFAULT_PACE_MAX_WPM} WPM",
                "is_default": True,
            }

        try:
            custom_fillers = json.loads(row["custom_fillers_json"] or "[]")
            if not isinstance(custom_fillers, list):
                custom_fillers = []
        except Exception:
            custom_fillers = []

        pmin, pmax = normalize_pace_range(row["pace_min_wpm"], row["pace_max_wpm"])
        return {
            "student_id": clean_id,
            "custom_fillers": normalize_custom_fillers(custom_fillers),
            "pace_min_wpm": pmin,
            "pace_max_wpm": pmax,
            "pace_target_label": f"{pmin}-{pmax} WPM",
            "updated_at": row["updated_at"],
            "is_default": False,
        }


def save_voice_preferences(
    student_id: Optional[str],
    custom_fillers: Any = None,
    pace_min_wpm: Any = None,
    pace_max_wpm: Any = None,
) -> Dict[str, Any]:
    """Saves custom filler list and target pace range per student."""
    clean_id = str(student_id or "default_student").strip() or "default_student"
    clean_fillers = normalize_custom_fillers(custom_fillers)
    pmin, pmax = normalize_pace_range(pace_min_wpm, pace_max_wpm)
    now_iso = utc_now_iso()

    with get_db_connection() as conn:
        ensure_voice_preferences_tables(conn)
        conn.execute(
            """
            INSERT INTO voice_feedback_preferences (
                student_id, custom_fillers_json, pace_min_wpm, pace_max_wpm, updated_at
            ) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(student_id) DO UPDATE SET
                custom_fillers_json = excluded.custom_fillers_json,
                pace_min_wpm = excluded.pace_min_wpm,
                pace_max_wpm = excluded.pace_max_wpm,
                updated_at = excluded.updated_at
            """,
            (clean_id, json.dumps(clean_fillers), pmin, pmax, now_iso),
        )
        conn.commit()

    return get_voice_preferences(clean_id)


def reset_voice_preferences(student_id: Optional[str]) -> Dict[str, Any]:
    """Resets custom filler words and target pace range for the student back to defaults."""
    clean_id = str(student_id or "default_student").strip() or "default_student"
    with get_db_connection() as conn:
        ensure_voice_preferences_tables(conn)
        conn.execute("DELETE FROM voice_feedback_preferences WHERE student_id = ?", (clean_id,))
        conn.commit()
    return get_voice_preferences(clean_id)
