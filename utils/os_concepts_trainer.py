"""
OS Concepts Trainer.

Provides:
- Concept lessons with ASCII/state diagrams
- Scenario quiz bank with explanations
- Paging simulator (FIFO & LRU) and Deadlock condition checker
- Spaced-repetition (SRS) tracking for OS topics
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

OS_LESSONS: List[Dict[str, Any]] = [
    {
        "topic_id": "process-lifecycle",
        "title": "Process States & Context Switching",
        "diagram": "[New] -> [Ready] <-> [Running] -> [Terminated]\n                  \\-> [Waiting/Blocked] -/",
        "summary": "The OS scheduler dispatches Ready processes to Running; I/O moves them to Waiting.",
    },
    {
        "topic_id": "deadlocks",
        "title": "Deadlocks & Coffman Conditions",
        "diagram": "P1 --(holds R1, wants R2)--> R2\nR1 <--(holds R2, wants R1)-- P2  [Circular Wait]",
        "summary": "Deadlock requires Mutual Exclusion, Hold & Wait, No Preemption, and Circular Wait.",
    },
    {
        "topic_id": "paging",
        "title": "Virtual Memory & Paging",
        "diagram": "Virtual Addr [Page # | Offset] -> Page Table -> Physical Frame [Frame # | Offset]",
        "summary": "TLB caches recent page-table translations; page faults trigger replacement (FIFO/LRU).",
    },
]

OS_QUIZ: List[Dict[str, Any]] = [
    {
        "id": "os-1",
        "prompt": "Which scheduling algorithm can cause starvation for long CPU-bound processes?",
        "options": ["Round Robin", "Shortest Job First (SJF)", "FIFO", "Multilevel Feedback Queue"],
        "answer": "Shortest Job First (SJF)",
        "explanation": "SJF always picks the shortest next CPU burst, potentially starving long jobs if short jobs keep arriving.",
    },
    {
        "id": "os-2",
        "prompt": "Breaking which Coffman condition prevents deadlock by requiring processes to request all resources at once?",
        "options": ["Mutual Exclusion", "Hold and Wait", "No Preemption", "Circular Wait"],
        "answer": "Hold and Wait",
        "explanation": "Requiring all resources upfront ensures a process never holds one resource while waiting for another.",
    },
]


class OSTrainerError(Exception):
    """Domain error with HTTP status code for OS concepts trainer."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS os_srs_progress (
            user_id TEXT NOT NULL,
            topic_id TEXT NOT NULL,
            interval_days INTEGER NOT NULL DEFAULT 1,
            next_review_date TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, topic_id)
        );
        """
    )
    conn.commit()
    return conn


def simulate_paging(reference_string: str, frames: int = 3, policy: str = "lru") -> Dict[str, Any]:
    pages = [p.strip() for p in reference_string.replace(",", " ").split() if p.strip()]
    if not pages:
        raise OSTrainerError("reference_string is required (e.g. '7 0 1 2 0 3 0 4').", 400)
    frames = max(1, min(8, int(frames)))
    policy = policy.strip().lower()
    if policy not in ("fifo", "lru"):
        policy = "lru"

    mem: List[str] = []
    faults = 0
    steps: List[Dict[str, Any]] = []

    for page in pages[:30]:
        hit = page in mem
        if not hit:
            faults += 1
            if len(mem) >= frames:
                mem.pop(0)
            mem.append(page)
        elif policy == "lru":
            mem.remove(page)
            mem.append(page)
        steps.append({"page": page, "hit": hit, "frames": list(mem)})

    total = len(steps)
    hits = total - faults
    return {
        "policy": policy.upper(),
        "frames_count": frames,
        "total_references": total,
        "page_faults": faults,
        "hit_rate_pct": round((hits / total) * 100.0, 1) if total else 0.0,
        "steps": steps,
    }


def record_os_srs_review(user_id: str, topic_id: str, quality: str = "good") -> Dict[str, Any]:
    now = _utc_now()
    interval = 1 if quality == "again" else (3 if quality == "good" else 6)
    next_date = (now + timedelta(days=interval)).date().isoformat()
    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO os_srs_progress (user_id, topic_id, interval_days, next_review_date, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id, topic_id) DO UPDATE SET
                interval_days = excluded.interval_days,
                next_review_date = excluded.next_review_date,
                updated_at = excluded.updated_at
            """,
            (user_id, topic_id, interval, next_date, now.isoformat()),
        )
        conn.commit()
    finally:
        conn.close()
    return {"topic_id": topic_id, "interval_days": interval, "next_review_date": next_date}
