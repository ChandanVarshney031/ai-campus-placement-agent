"""
Coding-Interview Debrief Journal with Structured Reflection Prompts.

Provides:
- Debrief templates per interview type (dsa_coding, system_design, live_debugging, behavioral_technical)
- Structured entry persistence in SQLite
- Pattern analytics across debriefs (common bottlenecks, outcome breakdown)
- Follow-up reminder tracking for thank-you emails
- Chronological trend dashboard
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from db.connection import open_sqlite_connection

DEBRIEF_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "dsa_coding": {
        "label": "DSA & Algorithmic Coding",
        "prompts": [
            "What was the core pattern (e.g., Sliding Window, Graph BFS, DP)?",
            "Did you clarify constraints and edge cases before coding?",
            "Where did you get stuck or lose time (implementation, complexity, dry-run)?",
        ],
    },
    "system_design": {
        "label": "System Design",
        "prompts": [
            "Did you establish QPS, storage, and latency requirements upfront?",
            "Which trade-offs (SQL vs NoSQL, caching, async queues) were discussed?",
            "What follow-up bottleneck did the interviewer probe?",
        ],
    },
    "live_debugging": {
        "label": "Live Debugging / Pair Programming",
        "prompts": [
            "How systematically did you isolate the root cause?",
            "Did you narrate your hypotheses clearly while reading logs/code?",
            "What edge case or test did you miss?",
        ],
    },
    "behavioral_technical": {
        "label": "Technical Behavioral / Hiring Manager",
        "prompts": [
            "Which STAR story did you use, and was the impact quantified?",
            "How well did you answer deep-dive questions on your past project?",
            "What questions did you ask the interviewer?",
        ],
    },
}


class CodingDebriefError(Exception):
    """Domain error with HTTP status code for coding-interview debrief journal."""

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
        CREATE TABLE IF NOT EXISTS coding_interview_debriefs (
            debrief_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            company TEXT NOT NULL,
            interview_type TEXT NOT NULL,
            outcome TEXT NOT NULL DEFAULT 'pending',
            confidence_score INTEGER NOT NULL DEFAULT 3,
            performance_score INTEGER NOT NULL DEFAULT 3,
            bottleneck_tag TEXT NOT NULL DEFAULT '',
            responses_json TEXT NOT NULL,
            interviewer_email TEXT NOT NULL DEFAULT '',
            thank_you_due_iso TEXT NOT NULL,
            thank_you_sent INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def create_debrief_entry(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    company = str(payload.get("company") or "").strip()
    if not company:
        raise CodingDebriefError("company is required.", 400)

    interview_type = str(payload.get("interview_type") or "dsa_coding").strip().lower()
    if interview_type not in DEBRIEF_TEMPLATES:
        interview_type = "dsa_coding"

    outcome = str(payload.get("outcome") or "pending").strip().lower()
    if outcome not in ("pending", "passed", "rejected", "on_hold"):
        outcome = "pending"

    def _clamp(val: Any) -> int:
        try:
            return max(1, min(5, int(val)))
        except (TypeError, ValueError):
            return 3

    confidence = _clamp(payload.get("confidence_score", 3))
    performance = _clamp(payload.get("performance_score", 3))
    bottleneck_tag = str(payload.get("bottleneck_tag") or "").strip().lower()[:60]
    responses = payload.get("responses") or {}
    if not isinstance(responses, dict):
        responses = {"notes": str(responses)}
    interviewer_email = str(payload.get("interviewer_email") or "").strip()[:150]

    now = _utc_now()
    thank_you_due = (now + timedelta(hours=24)).isoformat()
    debrief_id = f"cdeb-{uuid.uuid4().hex[:10]}"

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO coding_interview_debriefs (
                debrief_id, user_id, company, interview_type, outcome,
                confidence_score, performance_score, bottleneck_tag,
                responses_json, interviewer_email, thank_you_due_iso,
                thank_you_sent, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                debrief_id,
                user_id,
                company[:120],
                interview_type,
                outcome,
                confidence,
                performance,
                bottleneck_tag,
                json.dumps(responses),
                interviewer_email,
                thank_you_due,
                now.isoformat(),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {"debrief_id": debrief_id, "company": company, "thank_you_due_iso": thank_you_due}


def mark_thank_you_sent(user_id: str, debrief_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT debrief_id FROM coding_interview_debriefs WHERE debrief_id = ? AND user_id = ?",
            (debrief_id, user_id),
        ).fetchone()
        if not row:
            raise CodingDebriefError("Debrief entry not found.", 404)
        conn.execute(
            "UPDATE coding_interview_debriefs SET thank_you_sent = 1 WHERE debrief_id = ?",
            (debrief_id,),
        )
        conn.commit()
        return {"debrief_id": debrief_id, "thank_you_sent": True}
    finally:
        conn.close()


def get_debrief_dashboard(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM coding_interview_debriefs WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    entries: List[Dict[str, Any]] = []
    bottlenecks: Dict[str, int] = {}
    outcomes: Dict[str, int] = {}
    pending_thank_yous: List[Dict[str, Any]] = []

    for r in rows:
        item = {
            "debrief_id": r["debrief_id"],
            "company": r["company"],
            "interview_type": r["interview_type"],
            "outcome": r["outcome"],
            "confidence_score": r["confidence_score"],
            "performance_score": r["performance_score"],
            "bottleneck_tag": r["bottleneck_tag"],
            "responses": json.loads(r["responses_json"]),
            "interviewer_email": r["interviewer_email"],
            "thank_you_due_iso": r["thank_you_due_iso"],
            "thank_you_sent": bool(r["thank_you_sent"]),
            "created_at": r["created_at"],
        }
        entries.append(item)

        if r["bottleneck_tag"]:
            bottlenecks[r["bottleneck_tag"]] = bottlenecks.get(r["bottleneck_tag"], 0) + 1
        outcomes[r["outcome"]] = outcomes.get(r["outcome"], 0) + 1
        if not r["thank_you_sent"]:
            pending_thank_yous.append(
                {
                    "debrief_id": r["debrief_id"],
                    "company": r["company"],
                    "thank_you_due_iso": r["thank_you_due_iso"],
                }
            )

    top_bottlenecks = sorted(
        [{"tag": k, "count": v} for k, v in bottlenecks.items()],
        key=lambda x: x["count"],
        reverse=True,
    )
    trend = [
        {
            "company": e["company"],
            "confidence": e["confidence_score"],
            "performance": e["performance_score"],
        }
        for e in reversed(entries)
    ]

    return {
        "entries": entries,
        "analytics": {
            "total_debriefs": len(entries),
            "top_bottlenecks": top_bottlenecks[:5],
            "outcomes": outcomes,
            "trend": trend,
        },
        "pending_thank_yous": pending_thank_yous,
    }
