"""
DSA Pattern Mastery Path with Curated Sequences & Spaced Repetition (SRS).

Provides:
- Pattern-path catalog with curated problem sequences
- Per-pattern mastery tracking
- SM-2 spaced repetition review queue
- "Problems you should solve next" recommender
- Completion certificates per pattern
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from db.connection import open_sqlite_connection

PATTERN_CATALOG: List[Dict[str, Any]] = [
    {
        "pattern_id": "sliding-window",
        "name": "Sliding Window & Two Pointers",
        "difficulty": "Easy-Medium",
        "problems": [
            {"id": "sw-1", "title": "Best Time to Buy and Sell Stock", "difficulty": "Easy"},
            {"id": "sw-2", "title": "Longest Substring Without Repeating Characters", "difficulty": "Medium"},
            {"id": "sw-3", "title": "Minimum Window Substring", "difficulty": "Hard"},
        ],
    },
    {
        "pattern_id": "binary-search",
        "name": "Binary Search on Answer",
        "difficulty": "Medium",
        "problems": [
            {"id": "bs-1", "title": "Binary Search", "difficulty": "Easy"},
            {"id": "bs-2", "title": "Koko Eating Bananas", "difficulty": "Medium"},
            {"id": "bs-3", "title": "Median of Two Sorted Arrays", "difficulty": "Hard"},
        ],
    },
    {
        "pattern_id": "graphs-dp",
        "name": "Graphs & Dynamic Programming",
        "difficulty": "Medium-Hard",
        "problems": [
            {"id": "gd-1", "title": "Number of Islands", "difficulty": "Medium"},
            {"id": "gd-2", "title": "Course Schedule (Topological Sort)", "difficulty": "Medium"},
            {"id": "gd-3", "title": "Longest Increasing Subsequence", "difficulty": "Medium"},
        ],
    },
]


class PatternMasteryError(Exception):
    """Domain error with HTTP status code for DSA pattern mastery."""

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
        CREATE TABLE IF NOT EXISTS dsa_pattern_progress (
            user_id TEXT NOT NULL,
            pattern_id TEXT NOT NULL,
            problem_id TEXT NOT NULL,
            solved INTEGER NOT NULL DEFAULT 1,
            interval_days INTEGER NOT NULL DEFAULT 1,
            ease_factor REAL NOT NULL DEFAULT 2.5,
            next_review_date TEXT NOT NULL,
            last_reviewed_at TEXT NOT NULL,
            PRIMARY KEY (user_id, problem_id)
        );
        """
    )
    conn.commit()
    return conn


def _find_problem(problem_id: str) -> Optional[Dict[str, Any]]:
    for pat in PATTERN_CATALOG:
        for prob in pat["problems"]:
            if prob["id"] == problem_id:
                return {"pattern_id": pat["pattern_id"], "pattern_name": pat["name"], **prob}
    return None


def record_problem_review(user_id: str, problem_id: str, quality: str = "good") -> Dict[str, Any]:
    """
    Records a solved/reviewed problem and updates its SM-2 spaced repetition schedule.
    quality: 'again' | 'hard' | 'good' | 'easy'
    """
    prob = _find_problem(problem_id)
    if not prob:
        raise PatternMasteryError("Problem not found in pattern catalog.", 404)

    q = str(quality or "good").strip().lower()
    if q not in ("again", "hard", "good", "easy"):
        q = "good"

    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM dsa_pattern_progress WHERE user_id = ? AND problem_id = ?",
            (user_id, problem_id),
        ).fetchone()
        prev_interval = int(row["interval_days"]) if row else 1
        ease = float(row["ease_factor"]) if row else 2.5

        if q == "again":
            new_interval = 1
            ease = max(1.3, ease - 0.2)
        elif q == "hard":
            new_interval = max(1, round(prev_interval * 1.2))
            ease = max(1.3, ease - 0.1)
        elif q == "easy":
            new_interval = max(3, round(prev_interval * ease * 1.3))
            ease = min(3.0, ease + 0.15)
        else:  # good
            new_interval = max(2, round(prev_interval * ease))

        now = _utc_now()
        next_review = (now + timedelta(days=new_interval)).date().isoformat()

        conn.execute(
            """
            INSERT INTO dsa_pattern_progress (
                user_id, pattern_id, problem_id, solved, interval_days,
                ease_factor, next_review_date, last_reviewed_at
            ) VALUES (?, ?, ?, 1, ?, ?, ?, ?)
            ON CONFLICT(user_id, problem_id) DO UPDATE SET
                solved = 1,
                interval_days = excluded.interval_days,
                ease_factor = excluded.ease_factor,
                next_review_date = excluded.next_review_date,
                last_reviewed_at = excluded.last_reviewed_at
            """,
            (
                user_id,
                prob["pattern_id"],
                problem_id,
                new_interval,
                round(ease, 2),
                next_review,
                now.isoformat(),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "problem_id": problem_id,
        "interval_days": new_interval,
        "next_review_date": next_review,
    }


def get_mastery_dashboard(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM dsa_pattern_progress WHERE user_id = ?",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    progress_map = {r["problem_id"]: dict(r) for r in rows}
    today_iso = _utc_now().date().isoformat()

    patterns_out: List[Dict[str, Any]] = []
    srs_queue: List[Dict[str, Any]] = []
    recommended_next: List[Dict[str, Any]] = []
    certificates: List[Dict[str, Any]] = []

    for pat in PATTERN_CATALOG:
        total = len(pat["problems"])
        solved_count = 0
        problems_with_state: List[Dict[str, Any]] = []

        for prob in pat["problems"]:
            state = progress_map.get(prob["id"])
            is_solved = bool(state and state["solved"])
            if is_solved:
                solved_count += 1
                if state["next_review_date"] <= today_iso:
                    srs_queue.append(
                        {
                            "problem_id": prob["id"],
                            "title": prob["title"],
                            "pattern_name": pat["name"],
                            "next_review_date": state["next_review_date"],
                            "reason": "Due for spaced repetition review",
                        }
                    )
            else:
                if len(recommended_next) < 3:
                    recommended_next.append(
                        {
                            "problem_id": prob["id"],
                            "title": prob["title"],
                            "pattern_name": pat["name"],
                            "difficulty": prob["difficulty"],
                            "reason": f"Next unsolved problem in {pat['name']}",
                        }
                    )

            problems_with_state.append(
                {
                    **prob,
                    "solved": is_solved,
                    "next_review_date": state["next_review_date"] if state else None,
                }
            )

        mastery_pct = round((solved_count / total) * 100.0, 1) if total else 0.0
        completed = solved_count == total and total > 0
        if completed:
            certificates.append(
                {
                    "certificate_id": f"cert-{pat['pattern_id']}-{uuid.uuid5(uuid.NAMESPACE_DNS, user_id).hex[:8]}",
                    "pattern_id": pat["pattern_id"],
                    "pattern_name": pat["name"],
                    "awarded_to": user_id,
                    "issued_date": today_iso,
                }
            )

        patterns_out.append(
            {
                "pattern_id": pat["pattern_id"],
                "name": pat["name"],
                "difficulty": pat["difficulty"],
                "solved_count": solved_count,
                "total_count": total,
                "mastery_pct": mastery_pct,
                "completed": completed,
                "problems": problems_with_state,
            }
        )

    return {
        "patterns": patterns_out,
        "srs_queue": srs_queue,
        "recommended_next": srs_queue[:2] + recommended_next[:3],
        "certificates": certificates,
    }
