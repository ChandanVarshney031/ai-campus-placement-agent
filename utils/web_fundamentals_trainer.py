"""
HTTP & Web-Fundamentals Quiz and Scenario Trainer.

Provides:
- Fundamentals & scenario quiz bank ("why CORS error?", 401 vs 403, idempotency)
- Flashcard mode for HTTP status codes & headers
- Per-topic mastery tracking in SQLite
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

WEB_QUESTIONS: List[Dict[str, Any]] = [
    {
        "id": "web-cors-1",
        "topic": "CORS & Preflight",
        "prompt": "A frontend on localhost:3000 calls POST /api/orders on api.example.com with Authorization header and gets a CORS error. Why?",
        "options": [
            "The server did not respond to the browser's preflight OPTIONS request with Access-Control-Allow-Origin/Headers",
            "HTTP POST requests are forbidden from localhost",
            "JSON payloads require HTTP/2",
            "Authorization headers only work on GET requests",
        ],
        "answer": "The server did not respond to the browser's preflight OPTIONS request with Access-Control-Allow-Origin/Headers",
        "explanation": "Custom headers like Authorization trigger a CORS preflight OPTIONS request; the server must explicitly allow the origin and header.",
    },
    {
        "id": "web-auth-1",
        "topic": "Status Codes",
        "prompt": "Which HTTP status code should be returned when a user is authenticated, but lacks permission to access an admin resource?",
        "options": ["401 Unauthorized", "403 Forbidden", "404 Not Found", "429 Too Many Requests"],
        "answer": "403 Forbidden",
        "explanation": "401 means unauthenticated (missing/invalid credentials); 403 means authenticated but unauthorized.",
    },
    {
        "id": "web-cache-1",
        "topic": "Caching & Headers",
        "prompt": "Which response header pairs with If-None-Match to return 304 Not Modified?",
        "options": ["ETag", "Set-Cookie", "Location", "Content-Disposition"],
        "answer": "ETag",
        "explanation": "The client sends If-None-Match with the cached ETag; if unchanged, the server responds with 304 Not Modified.",
    },
]

STATUS_HEADER_FLASHCARDS: List[Dict[str, str]] = [
    {"code": "201 Created", "meaning": "Resource successfully created (usually returned by POST with a Location header)."},
    {"code": "304 Not Modified", "meaning": "Cached resource is still valid; saves bandwidth by omitting the response body."},
    {"code": "429 Too Many Requests", "meaning": "Rate limit exceeded; often paired with a Retry-After header."},
    {"code": "Cache-Control: no-store", "meaning": "Prevents browsers and proxies from storing any part of the response."},
]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS web_fundamentals_attempts (
            attempt_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            question_id TEXT NOT NULL,
            topic TEXT NOT NULL,
            is_correct INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def submit_web_answer(user_id: str, question_id: str, selected: str) -> Dict[str, Any]:
    q = next((x for x in WEB_QUESTIONS if x["id"] == question_id), None)
    if not q:
        return {"is_correct": False, "explanation": "Question not found."}

    is_correct = selected.strip() == q["answer"]
    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO web_fundamentals_attempts (attempt_id, user_id, question_id, topic, is_correct, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (f"web-{uuid.uuid4().hex[:10]}", user_id, question_id, q["topic"], 1 if is_correct else 0, _utc_now_iso()),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "question_id": question_id,
        "is_correct": is_correct,
        "correct_answer": q["answer"],
        "explanation": q["explanation"],
    }


def get_topic_mastery(user_id: str) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            """
            SELECT topic, COUNT(*) AS total, SUM(is_correct) AS correct
            FROM web_fundamentals_attempts
            WHERE user_id = ?
            GROUP BY topic
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    return [
        {
            "topic": r["topic"],
            "attempts": int(r["total"]),
            "mastery_pct": round((int(r["correct"] or 0) / int(r["total"])) * 100.0, 1),
        }
        for r in rows
    ]
