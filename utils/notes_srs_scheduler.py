"""
Spaced-Repetition Scheduler for Notes and Highlights (FSRS-style).

Provides:
- Note/highlight extraction into reviewable cards
- FSRS-inspired stability & difficulty scheduling
- Configurable FSRS parameters (request_retention, max_interval_days)
- Due review queue and review analytics in SQLite
"""

from __future__ import annotations

import math
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS notes_srs_cards (
            card_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            source_title TEXT NOT NULL,
            highlight_text TEXT NOT NULL,
            stability REAL NOT NULL DEFAULT 2.0,
            difficulty REAL NOT NULL DEFAULT 5.0,
            reps INTEGER NOT NULL DEFAULT 0,
            next_review_date TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS notes_fsrs_params (
            user_id TEXT PRIMARY KEY,
            request_retention REAL NOT NULL DEFAULT 0.9,
            max_interval_days INTEGER NOT NULL DEFAULT 180,
            updated_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def get_fsrs_params(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT request_retention, max_interval_days FROM notes_fsrs_params WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if row:
            return dict(row)
        return {"request_retention": 0.9, "max_interval_days": 180}
    finally:
        conn.close()


def save_fsrs_params(user_id: str, request_retention: float = 0.9, max_interval_days: int = 180) -> Dict[str, Any]:
    ret = max(0.75, min(0.98, float(request_retention)))
    max_int = max(30, min(365, int(max_interval_days)))
    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO notes_fsrs_params (user_id, request_retention, max_interval_days, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                request_retention = excluded.request_retention,
                max_interval_days = excluded.max_interval_days,
                updated_at = excluded.updated_at
            """,
            (user_id, ret, max_int, _utc_now().isoformat()),
        )
        conn.commit()
    finally:
        conn.close()
    return {"request_retention": ret, "max_interval_days": max_int}


def extract_and_schedule_highlights(user_id: str, source_title: str, raw_notes: str) -> List[Dict[str, Any]]:
    lines = [
        line.lstrip("-*• ").strip()
        for line in raw_notes.splitlines()
        if len(line.strip()) >= 10
    ]
    if not lines and raw_notes.strip():
        lines = [raw_notes.strip()]

    now = _utc_now()
    today_iso = now.date().isoformat()
    created: List[Dict[str, Any]] = []

    conn = _get_conn()
    try:
        for text in lines[:15]:
            card_id = f"nsrs-{uuid.uuid4().hex[:10]}"
            conn.execute(
                """
                INSERT INTO notes_srs_cards (
                    card_id, user_id, source_title, highlight_text,
                    stability, difficulty, reps, next_review_date, created_at
                ) VALUES (?, ?, ?, ?, 2.0, 5.0, 0, ?, ?)
                """,
                (card_id, user_id, source_title[:120] or "Study Notes", text[:500], today_iso, now.isoformat()),
            )
            created.append({"card_id": card_id, "highlight_text": text})
        conn.commit()
    finally:
        conn.close()

    return created


def review_note_card(user_id: str, card_id: str, rating: str = "good") -> Dict[str, Any]:
    params = get_fsrs_params(user_id)
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM notes_srs_cards WHERE card_id = ? AND user_id = ?",
            (card_id, user_id),
        ).fetchone()
        if not row:
            return {"error": "Card not found."}

        stability = float(row["stability"])
        difficulty = float(row["difficulty"])
        reps = int(row["reps"]) + 1

        if rating == "again":
            stability = max(1.0, stability * 0.5)
            difficulty = min(10.0, difficulty + 1.0)
        elif rating == "hard":
            stability = stability * 1.2
            difficulty = min(10.0, difficulty + 0.3)
        elif rating == "easy":
            stability = stability * 2.2
            difficulty = max(1.0, difficulty - 0.5)
        else:  # good
            stability = stability * 1.6

        # FSRS interval approximation using request_retention
        factor = math.log(params["request_retention"]) / math.log(0.9)
        interval_days = max(1, min(params["max_interval_days"], round(stability * max(0.5, factor))))
        next_date = (_utc_now() + timedelta(days=interval_days)).date().isoformat()

        conn.execute(
            """
            UPDATE notes_srs_cards
            SET stability = ?, difficulty = ?, reps = ?, next_review_date = ?
            WHERE card_id = ?
            """,
            (round(stability, 2), round(difficulty, 2), reps, next_date, card_id),
        )
        conn.commit()
    finally:
        conn.close()

    return {"card_id": card_id, "interval_days": interval_days, "next_review_date": next_date}


def get_notes_srs_dashboard(user_id: str) -> Dict[str, Any]:
    params = get_fsrs_params(user_id)
    today_iso = _utc_now().date().isoformat()
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM notes_srs_cards WHERE user_id = ? ORDER BY next_review_date ASC",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    cards = [dict(r) for r in rows]
    due_queue = [c for c in cards if c["next_review_date"] <= today_iso]
    avg_stability = round(sum(c["stability"] for c in cards) / len(cards), 2) if cards else 0.0

    return {
        "params": params,
        "due_queue": due_queue,
        "all_cards": cards,
        "analytics": {
            "total_cards": len(cards),
            "due_today": len(due_queue),
            "avg_stability_days": avg_stability,
        },
    }
