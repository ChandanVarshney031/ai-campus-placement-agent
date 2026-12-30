"""
Clean-Code Checklist Evaluator for Submitted Solutions.

Provides:
- Rule-based clean-code rubric engine with line-referenced findings
- Score breakdown (Naming, Modularity, Readability, Error Handling)
- Before/after resubmission comparison
"""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db.connection import open_sqlite_connection


class CleanCodeError(Exception):
    """Domain error with HTTP status code for clean-code evaluator."""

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
        CREATE TABLE IF NOT EXISTS clean_code_submissions (
            submission_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            problem_title TEXT NOT NULL,
            language TEXT NOT NULL DEFAULT 'python',
            code_text TEXT NOT NULL,
            overall_score INTEGER NOT NULL,
            breakdown_json TEXT NOT NULL,
            findings_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def _run_rule_checks(code_text: str) -> Dict[str, Any]:
    lines = code_text.splitlines()
    findings: List[Dict[str, Any]] = []

    naming_score = 25
    modularity_score = 25
    readability_score = 25
    error_handling_score = 25

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()

        # Rule 1: Single-letter non-loop variable names
        if re.match(r"^(?:let|var|const)?\s*[a-z]\s*=\s*", stripped) and not stripped.startswith(("i =", "j =", "k =")):
            findings.append({
                "rule": "descriptive-naming",
                "category": "Naming",
                "line": idx,
                "severity": "medium",
                "message": "Avoid single-letter variable names; use descriptive identifiers.",
            })
            naming_score = max(0, naming_score - 5)

        # Rule 2: Deep nesting (> 12 spaces / 3+ indent levels)
        indent = len(line) - len(line.lstrip(" "))
        if stripped and indent >= 16:
            findings.append({
                "rule": "shallow-nesting",
                "category": "Modularity",
                "line": idx,
                "severity": "medium",
                "message": "Deeply nested block detected; consider early returns or helper extraction.",
            })
            modularity_score = max(0, modularity_score - 5)

        # Rule 3: Long lines (> 100 chars)
        if len(line) > 100:
            findings.append({
                "rule": "line-length",
                "category": "Readability",
                "line": idx,
                "severity": "low",
                "message": f"Line exceeds 100 characters ({len(line)} chars).",
            })
            readability_score = max(0, readability_score - 3)

        # Rule 4: Bare except / empty catch
        if re.match(r"^except\s*:", stripped) or "catch ()" in stripped or "catch(e) {}" in stripped:
            findings.append({
                "rule": "explicit-error-handling",
                "category": "Error Handling",
                "line": idx,
                "severity": "high",
                "message": "Avoid bare except or empty catch blocks; handle specific exceptions.",
            })
            error_handling_score = max(0, error_handling_score - 10)

    if len(lines) > 45 and "def " not in code_text and "function " not in code_text:
        findings.append({
            "rule": "function-decomposition",
            "category": "Modularity",
            "line": 1,
            "severity": "medium",
            "message": "Long monolithic script without helper functions; decompose into single-purpose functions.",
        })
        modularity_score = max(0, modularity_score - 8)

    breakdown = {
        "naming": naming_score,
        "modularity": modularity_score,
        "readability": readability_score,
        "error_handling": error_handling_score,
    }
    overall_score = sum(breakdown.values())
    return {"overall_score": overall_score, "breakdown": breakdown, "findings": findings}


def evaluate_submission(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    problem_title = str(payload.get("problem_title") or "Untitled Solution").strip()
    language = str(payload.get("language") or "python").strip().lower()
    code_text = str(payload.get("code_text") or "").rstrip()
    if not code_text:
        raise CleanCodeError("code_text is required.", 400)

    eval_result = _run_rule_checks(code_text)
    submission_id = f"cc-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now_iso()

    conn = _get_conn()
    try:
        prev_row = conn.execute(
            """
            SELECT overall_score, findings_json FROM clean_code_submissions
            WHERE user_id = ? AND problem_title = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (user_id, problem_title),
        ).fetchone()

        conn.execute(
            """
            INSERT INTO clean_code_submissions (
                submission_id, user_id, problem_title, language, code_text,
                overall_score, breakdown_json, findings_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                submission_id,
                user_id,
                problem_title[:150],
                language,
                code_text[:10000],
                eval_result["overall_score"],
                json.dumps(eval_result["breakdown"]),
                json.dumps(eval_result["findings"]),
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    comparison: Optional[Dict[str, Any]] = None
    if prev_row:
        prev_score = int(prev_row["overall_score"])
        prev_findings = len(json.loads(prev_row["findings_json"]))
        comparison = {
            "previous_score": prev_score,
            "current_score": eval_result["overall_score"],
            "score_delta": eval_result["overall_score"] - prev_score,
            "previous_findings_count": prev_findings,
            "current_findings_count": len(eval_result["findings"]),
        }

    return {
        "submission_id": submission_id,
        "problem_title": problem_title,
        "overall_score": eval_result["overall_score"],
        "breakdown": eval_result["breakdown"],
        "findings": eval_result["findings"],
        "comparison": comparison,
        "created_at": now_iso,
    }


def list_submissions(user_id: str) -> List[Dict[str, Any]]:
    conn = _get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM clean_code_submissions WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
        return [
            {
                "submission_id": r["submission_id"],
                "problem_title": r["problem_title"],
                "language": r["language"],
                "overall_score": r["overall_score"],
                "breakdown": json.loads(r["breakdown_json"]),
                "findings": json.loads(r["findings_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
    finally:
        conn.close()
