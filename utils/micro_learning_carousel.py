"""
Micro-Learning Snippet Carousel for Practice-Between-Classes.

Provides:
- Micro-content library (1-2 min bite-sized cards)
- Session-length configuration (3, 5, or 10 minutes)
- Progress persistence and short-session analytics in SQLite
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

MICRO_SNIPPETS: List[Dict[str, Any]] = [
    {
        "snippet_id": "mic-1",
        "topic": "DSA",
        "duration_minutes": 2,
        "title": "Two Pointers vs Sliding Window",
        "content": "Use Two Pointers on sorted arrays to find pairs; use Sliding Window for contiguous subarrays/substrings.",
    },
    {
        "snippet_id": "mic-2",
        "topic": "SQL",
        "duration_minutes": 2,
        "title": "WHERE vs HAVING",
        "content": "WHERE filters rows before GROUP BY aggregation; HAVING filters grouped results after aggregation.",
    },
    {
        "snippet_id": "mic-3",
        "topic": "OS",
        "duration_minutes": 2,
        "title": "Process vs Thread",
        "content": "Processes have isolated memory spaces; threads within a process share heap memory but have separate stacks.",
    },
    {
        "snippet_id": "mic-4",
        "topic": "Networking",
        "duration_minutes": 2,
        "title": "Idempotent HTTP Methods",
        "content": "GET, PUT, and DELETE are idempotent (repeating them yields the same state); POST is not.",
    },
    {
        "snippet_id": "mic-5",
        "topic": "Behavioral",
        "duration_minutes": 2,
        "title": "STAR Quantified Impact",
        "content": "Always end your STAR Result with a number: latency reduced by 35%, 200+ users served, or 0 regressions.",
    },
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS micro_learning_progress (
            entry_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            snippet_id TEXT NOT NULL,
            duration_minutes INTEGER NOT NULL DEFAULT 2,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def get_carousel_session(user_id: str, session_minutes: int = 5) -> Dict[str, Any]:
    max_cards = max(1, min(len(MICRO_SNIPPETS), session_minutes // 2))
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT snippet_id, duration_minutes FROM micro_learning_progress WHERE user_id = ?",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    completed_ids = {r["snippet_id"] for r in rows}
    total_minutes = sum(int(r["duration_minutes"]) for r in rows)

    return {
        "session_minutes": session_minutes,
        "snippets": MICRO_SNIPPETS[:max_cards],
        "completed_ids": list(completed_ids),
        "analytics": {
            "completed_count": len(rows),
            "total_minutes_practiced": total_minutes,
        },
    }


def complete_micro_snippet(user_id: str, snippet_id: str) -> Dict[str, Any]:
    snip = next((s for s in MICRO_SNIPPETS if s["snippet_id"] == snippet_id), None)
    dur = snip["duration_minutes"] if snip else 2
    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO micro_learning_progress (entry_id, user_id, snippet_id, duration_minutes, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (f"mlg-{uuid.uuid4().hex[:10]}", user_id, snippet_id, dur, _utc_now_iso()),
        )
        conn.commit()
    finally:
        conn.close()
    return get_carousel_session(user_id)
