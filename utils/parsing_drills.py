"""
JSON/XML/CSV Parsing Drill Exercises.

Provides:
- Parsing exercise library (JSON, XML, CSV) with input -> expected output
- Incremental difficulty (easy, medium, hard)
- Language-agnostic and Python-specific tracks
- Timed mode verification
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db.connection import open_sqlite_connection

PARSING_EXERCISES: List[Dict[str, Any]] = [
    {
        "id": "json-easy-1",
        "format": "JSON",
        "difficulty": "easy",
        "track": "agnostic",
        "title": "Extract Nested User Emails",
        "input_sample": '{"users": [{"name": "Ada", "email": "ada@uni.edu"}, {"name": "Bob", "email": "bob@uni.edu"}]}',
        "prompt": "Extract a comma-separated list of emails in order.",
        "expected_output": "ada@uni.edu, bob@uni.edu",
        "python_hint": "Use `json.loads(raw)` and `', '.join(u['email'] for u in data['users'])`.",
    },
    {
        "id": "xml-med-1",
        "format": "XML",
        "difficulty": "medium",
        "track": "python",
        "title": "Parse XML Drive Elements",
        "input_sample": "<drives><drive id='101'><company>Acme</company></drive><drive id='102'><company>Globex</company></drive></drives>",
        "prompt": "Return the company names as a comma-separated string.",
        "expected_output": "Acme, Globex",
        "python_hint": "Use `xml.etree.ElementTree.fromstring(raw)` and `root.findall('.//company')`.",
    },
    {
        "id": "csv-hard-1",
        "format": "CSV",
        "difficulty": "hard",
        "track": "python",
        "title": "Filter Quoted CSV Rows",
        "input_sample": 'name,role,ctc\n"Alice, A.",SDE,18\n"Bob",Analyst,12',
        "prompt": "Return the name of the candidate with CTC >= 15.",
        "expected_output": "Alice, A.",
        "python_hint": "Use `csv.DictReader(io.StringIO(raw))` to handle quoted commas safely.",
    },
]


class ParsingDrillError(Exception):
    """Domain error with HTTP status code for parsing drills."""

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
        CREATE TABLE IF NOT EXISTS parsing_drill_attempts (
            attempt_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            exercise_id TEXT NOT NULL,
            is_correct INTEGER NOT NULL,
            elapsed_seconds INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def list_parsing_exercises(fmt: Optional[str] = None, track: Optional[str] = None) -> List[Dict[str, Any]]:
    exs = PARSING_EXERCISES
    if fmt:
        exs = [e for e in exs if e["format"].lower() == fmt.strip().lower()]
    if track:
        exs = [e for e in exs if e["track"].lower() == track.strip().lower()]
    return exs


def verify_parsing_output(user_id: str, exercise_id: str, user_output: str, elapsed_seconds: int = 0) -> Dict[str, Any]:
    ex = next((e for e in PARSING_EXERCISES if e["id"] == exercise_id), None)
    if not ex:
        raise ParsingDrillError("Parsing exercise not found.", 404)

    is_correct = user_output.strip() == ex["expected_output"].strip()
    attempt_id = f"prs-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO parsing_drill_attempts (attempt_id, user_id, exercise_id, is_correct, elapsed_seconds, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (attempt_id, user_id, exercise_id, 1 if is_correct else 0, max(0, int(elapsed_seconds)), now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "attempt_id": attempt_id,
        "exercise_id": exercise_id,
        "is_correct": is_correct,
        "expected_output": ex["expected_output"],
        "python_hint": ex["python_hint"],
        "elapsed_seconds": elapsed_seconds,
    }
