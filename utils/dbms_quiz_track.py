"""
DBMS Concepts Quiz Track.

Provides:
- DBMS quiz bank organized by topic & difficulty tier
- Per-answer explanations
- Weak-topic analytics
- Mock-test mode scoring
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db.connection import open_sqlite_connection

DBMS_QUESTIONS: List[Dict[str, Any]] = [
    {
        "id": "dbms-1",
        "topic": "Normalization",
        "difficulty": "easy",
        "prompt": "Which normal form eliminates partial dependencies on a composite primary key?",
        "options": ["1NF", "2NF", "3NF", "BCNF"],
        "answer": "2NF",
        "explanation": "Second Normal Form (2NF) requires the table to be in 1NF and have no partial dependency of non-key attributes on a proper subset of a candidate key.",
    },
    {
        "id": "dbms-2",
        "topic": "Transactions & ACID",
        "difficulty": "medium",
        "prompt": "Which ACID property guarantees that committed transactions survive system crashes?",
        "options": ["Atomicity", "Consistency", "Isolation", "Durability"],
        "answer": "Durability",
        "explanation": "Durability ensures that once a transaction commits, its changes are persisted to non-volatile storage (e.g., via Write-Ahead Logging).",
    },
    {
        "id": "dbms-3",
        "topic": "Indexing & B-Trees",
        "difficulty": "medium",
        "prompt": "Why are B+ Trees preferred over Hash Indexes for range queries in relational databases?",
        "options": [
            "B+ Trees store keys in sorted order with linked leaf nodes",
            "Hash Indexes cannot handle equality lookups",
            "B+ Trees require zero disk I/O",
            "Hash Indexes do not support primary keys",
        ],
        "answer": "B+ Trees store keys in sorted order with linked leaf nodes",
        "explanation": "B+ Trees keep all data pointers in sorted, doubly-linked leaf nodes, making range scans (BETWEEN, >, <) fast.",
    },
    {
        "id": "dbms-4",
        "topic": "SQL & Joins",
        "difficulty": "hard",
        "prompt": "What does a LEFT OUTER JOIN return when there is no matching row in the right table?",
        "options": [
            "Excludes the left row",
            "Returns the left row with NULLs for right-table columns",
            "Throws a foreign key error",
            "Duplicates the left row",
        ],
        "answer": "Returns the left row with NULLs for right-table columns",
        "explanation": "LEFT OUTER JOIN preserves all rows from the left table and fills unmatched right-table columns with NULL.",
    },
]


class DBMSQuizError(Exception):
    """Domain error with HTTP status code for DBMS quiz track."""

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
        CREATE TABLE IF NOT EXISTS dbms_quiz_attempts (
            attempt_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            question_id TEXT NOT NULL,
            topic TEXT NOT NULL,
            difficulty TEXT NOT NULL,
            is_correct INTEGER NOT NULL,
            mode TEXT NOT NULL DEFAULT 'practice',
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def list_questions(topic: Optional[str] = None, difficulty: Optional[str] = None) -> List[Dict[str, Any]]:
    qs = DBMS_QUESTIONS
    if topic:
        qs = [q for q in qs if q["topic"].lower() == topic.strip().lower()]
    if difficulty:
        qs = [q for q in qs if q["difficulty"].lower() == difficulty.strip().lower()]
    return qs


def submit_quiz_answers(user_id: str, answers: Dict[str, str], mode: str = "practice") -> Dict[str, Any]:
    if not isinstance(answers, dict) or not answers:
        raise DBMSQuizError("answers object is required.", 400)

    q_map = {q["id"]: q for q in DBMS_QUESTIONS}
    results: List[Dict[str, Any]] = []
    correct_count = 0
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        for qid, selected in answers.items():
            q = q_map.get(qid)
            if not q:
                continue
            is_correct = str(selected).strip() == q["answer"]
            if is_correct:
                correct_count += 1
            conn.execute(
                """
                INSERT INTO dbms_quiz_attempts (
                    attempt_id, user_id, question_id, topic, difficulty, is_correct, mode, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"db-{uuid.uuid4().hex[:10]}",
                    user_id,
                    qid,
                    q["topic"],
                    q["difficulty"],
                    1 if is_correct else 0,
                    mode,
                    now_iso,
                ),
            )
            results.append(
                {
                    "question_id": qid,
                    "topic": q["topic"],
                    "is_correct": is_correct,
                    "correct_answer": q["answer"],
                    "explanation": q["explanation"],
                }
            )
        conn.commit()
    finally:
        conn.close()

    total = len(results)
    score_pct = round((correct_count / total) * 100.0, 1) if total else 0.0
    return {
        "mode": mode,
        "total_questions": total,
        "correct_count": correct_count,
        "score_pct": score_pct,
        "results": results,
    }


def get_weak_topic_analytics(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            """
            SELECT topic, COUNT(*) AS total, SUM(is_correct) AS correct
            FROM dbms_quiz_attempts
            WHERE user_id = ?
            GROUP BY topic
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    topics: List[Dict[str, Any]] = []
    weak_topics: List[str] = []
    for r in rows:
        total = int(r["total"])
        correct = int(r["correct"] or 0)
        acc = round((correct / total) * 100.0, 1) if total else 0.0
        topics.append({"topic": r["topic"], "attempts": total, "accuracy_pct": acc})
        if acc < 60.0:
            weak_topics.append(r["topic"])

    return {"topics": topics, "weak_topics": weak_topics}
