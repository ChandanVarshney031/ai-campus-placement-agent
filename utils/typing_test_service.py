"""
Typing Test Assessment Service (#2715).

Loads curated passages from `data/typing_passages.json` (minimum 20 passages
across short, medium, and long lengths), scores speed (WPM, CPM) and
accuracy, identifies common typing mistakes, saves results per student, and
computes improvement metrics across attempts.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

from db.connection import get_db_connection
from utils.utc_datetime import utc_now_iso

DATA_FILE_PATH = Path(__file__).resolve().parent.parent / "data" / "typing_passages.json"
MIN_REQUIRED_PASSAGES = 20
VALID_LENGTH_CATEGORIES = {"short", "medium", "long"}


class TypingPassageDataError(ValueError):
    """Raised when `data/typing_passages.json` is missing or invalid."""


def ensure_typing_test_tables(conn: sqlite3.Connection) -> None:
    """Creates persisted typing test results table and student index."""
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS typing_test_results (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            passage_id TEXT NOT NULL,
            passage_title TEXT NOT NULL,
            length_category TEXT NOT NULL,
            duration_seconds REAL NOT NULL,
            wpm REAL NOT NULL,
            gross_wpm REAL NOT NULL,
            cpm INTEGER NOT NULL,
            accuracy REAL NOT NULL,
            error_count INTEGER NOT NULL,
            backspace_count INTEGER NOT NULL DEFAULT 0,
            paste_attempts_blocked INTEGER NOT NULL DEFAULT 0,
            common_errors_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL
        )
    """)
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_typing_res_student "
        "ON typing_test_results(student_id, created_at DESC)"
    )
    conn.commit()


def load_typing_passages(
    length_category: Optional[str] = None,
    data_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Loads and validates curated passages from `data/typing_passages.json`."""
    target = Path(data_path) if data_path else DATA_FILE_PATH
    if not target.exists():
        raise TypingPassageDataError(f"Typing passages data file not found at {target}")

    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except Exception as exc:
        raise TypingPassageDataError(f"Invalid JSON in {target}: {exc}") from exc

    passages = payload.get("passages") if isinstance(payload, dict) else None
    if not isinstance(passages, list) or len(passages) < MIN_REQUIRED_PASSAGES:
        raise TypingPassageDataError(
            f"Typing passages file must contain at least {MIN_REQUIRED_PASSAGES} passages."
        )

    out: List[Dict[str, Any]] = []
    norm_filter = (length_category or "").strip().lower()
    for p in passages:
        if not isinstance(p, dict):
            continue
        text = str(p.get("text") or "").strip()
        cat = str(p.get("length_category") or "medium").strip().lower()
        if cat not in VALID_LENGTH_CATEGORIES or not text:
            continue
        word_count = len(text.split())
        entry = {
            "id": str(p.get("id") or ""),
            "title": str(p.get("title") or "Typing Passage").strip(),
            "length_category": cat,
            "duration_seconds": int(p.get("duration_seconds") or 60),
            "word_count": word_count,
            "char_count": len(text),
            "text": text,
        }
        if not norm_filter or norm_filter == "all" or cat == norm_filter:
            out.append(entry)
    return out


def compute_typing_evaluation(
    target_text: str,
    typed_text: str,
    elapsed_seconds: float,
    backspace_count: int = 0,
    paste_attempts_blocked: int = 0,
) -> Dict[str, Any]:
    """
    Deterministically computes gross WPM, net WPM, CPM, accuracy percentage,
    and the most frequent character-level typing errors.
    """
    target = str(target_text or "")
    typed = str(typed_text or "")
    duration = max(1.0, float(elapsed_seconds or 1.0))
    minutes = duration / 60.0

    typed_len = len(typed)
    target_len = len(target)
    overlap = min(typed_len, target_len)

    correct_chars = 0
    error_counter: Counter[tuple[str, str]] = Counter()
    for idx in range(overlap):
        exp_ch = target[idx]
        act_ch = typed[idx]
        if act_ch == exp_ch:
            correct_chars += 1
        else:
            error_counter[(exp_ch, act_ch)] += 1

    extra_chars = max(0, typed_len - target_len)
    mismatch_count = sum(error_counter.values()) + extra_chars

    accuracy = round((correct_chars / typed_len) * 100.0, 1) if typed_len > 0 else 0.0
    gross_wpm = round((typed_len / 5.0) / minutes, 1) if typed_len > 0 else 0.0
    net_wpm = round(max(0.0, ((typed_len / 5.0) - extra_chars) / minutes) * (accuracy / 100.0 if accuracy else 0.0), 1)
    # Standard WPM over correctly typed characters
    correct_wpm = round((correct_chars / 5.0) / minutes, 1) if typed_len > 0 else 0.0
    cpm = int(round(typed_len / minutes)) if typed_len > 0 else 0

    def _fmt_char(ch: str) -> str:
        return "[space]" if ch == " " else ch

    top_errors = [
        {
            "expected": _fmt_char(exp),
            "typed": _fmt_char(act),
            "count": cnt,
            "label": f"Expected '{_fmt_char(exp)}' → typed '{_fmt_char(act)}' ({cnt}x)",
        }
        for (exp, act), cnt in error_counter.most_common(5)
    ]

    return {
        "typed_chars": typed_len,
        "correct_chars": correct_chars,
        "error_count": mismatch_count,
        "accuracy": accuracy,
        "wpm": correct_wpm,
        "net_wpm": net_wpm,
        "gross_wpm": gross_wpm,
        "cpm": cpm,
        "duration_seconds": round(duration, 1),
        "backspace_count": max(0, int(backspace_count or 0)),
        "paste_attempts_blocked": max(0, int(paste_attempts_blocked or 0)),
        "common_errors": top_errors,
    }


def record_typing_test_result(
    student_id: str,
    passage_id: str,
    typed_text: str,
    elapsed_seconds: float,
    backspace_count: int = 0,
    paste_attempts_blocked: int = 0,
    passage_override: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Evaluates and persists a student's typing test attempt."""
    clean_student = str(student_id or "default_student").strip() or "default_student"

    passage = passage_override
    if passage is None:
        all_passages = load_typing_passages()
        passage = next((p for p in all_passages if p["id"] == passage_id), None)
    if not passage:
        raise ValueError(f"Passage '{passage_id}' not found.")

    eval_res = compute_typing_evaluation(
        target_text=passage["text"],
        typed_text=typed_text,
        elapsed_seconds=elapsed_seconds,
        backspace_count=backspace_count,
        paste_attempts_blocked=paste_attempts_blocked,
    )

    rec_id = str(uuid.uuid4())
    now_iso = utc_now_iso()

    with get_db_connection() as conn:
        ensure_typing_test_tables(conn)
        conn.execute(
            """
            INSERT INTO typing_test_results (
                id, student_id, passage_id, passage_title, length_category,
                duration_seconds, wpm, gross_wpm, cpm, accuracy, error_count,
                backspace_count, paste_attempts_blocked, common_errors_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rec_id,
                clean_student,
                passage["id"],
                passage["title"],
                passage["length_category"],
                eval_res["duration_seconds"],
                eval_res["wpm"],
                eval_res["gross_wpm"],
                eval_res["cpm"],
                eval_res["accuracy"],
                eval_res["error_count"],
                eval_res["backspace_count"],
                eval_res["paste_attempts_blocked"],
                json.dumps(eval_res["common_errors"]),
                now_iso,
            ),
        )
        conn.commit()

    return {
        "id": rec_id,
        "student_id": clean_student,
        "passage_id": passage["id"],
        "passage_title": passage["title"],
        "length_category": passage["length_category"],
        "created_at": now_iso,
        **eval_res,
    }


def get_typing_progress(student_id: Optional[str], limit: int = 30) -> Dict[str, Any]:
    """Returns saved attempts and improvement summary for the student."""
    clean_student = str(student_id or "default_student").strip() or "default_student"
    with get_db_connection() as conn:
        ensure_typing_test_tables(conn)
        rows = conn.execute(
            """
            SELECT * FROM typing_test_results
            WHERE student_id = ?
            ORDER BY created_at ASC, rowid ASC
            """,
            (clean_student,),
        ).fetchall()

    attempts: List[Dict[str, Any]] = []
    agg_errors: Counter[tuple[str, str]] = Counter()
    for row in rows:
        try:
            common_errs = json.loads(row["common_errors_json"] or "[]")
        except Exception:
            common_errs = []
        for err in common_errs:
            if isinstance(err, dict) and err.get("expected") and err.get("typed"):
                agg_errors[(err["expected"], err["typed"])] += int(err.get("count") or 1)
        attempts.append({
            "id": row["id"],
            "passage_id": row["passage_id"],
            "passage_title": row["passage_title"],
            "length_category": row["length_category"],
            "duration_seconds": row["duration_seconds"],
            "wpm": row["wpm"],
            "gross_wpm": row["gross_wpm"],
            "cpm": row["cpm"],
            "accuracy": row["accuracy"],
            "error_count": row["error_count"],
            "backspace_count": row["backspace_count"],
            "paste_attempts_blocked": row["paste_attempts_blocked"],
            "common_errors": common_errs,
            "created_at": row["created_at"],
        })

    total = len(attempts)
    if total == 0:
        return {
            "total_attempts": 0,
            "best_wpm": 0.0,
            "best_accuracy": 0.0,
            "latest_wpm": 0.0,
            "latest_accuracy": 0.0,
            "wpm_improvement": 0.0,
            "accuracy_improvement": 0.0,
            "top_recurring_errors": [],
            "attempts": [],
        }

    first = attempts[0]
    latest = attempts[-1]
    wpm_delta = round(latest["wpm"] - first["wpm"], 1) if total >= 2 else 0.0
    acc_delta = round(latest["accuracy"] - first["accuracy"], 1) if total >= 2 else 0.0

    recent_newest_first = list(reversed(attempts[-int(limit):]))
    recurring = [
        {"expected": exp, "typed": act, "count": cnt, "label": f"'{exp}' → '{act}' ({cnt}x)"}
        for (exp, act), cnt in agg_errors.most_common(5)
    ]

    return {
        "total_attempts": total,
        "best_wpm": round(max(a["wpm"] for a in attempts), 1),
        "best_accuracy": round(max(a["accuracy"] for a in attempts), 1),
        "latest_wpm": latest["wpm"],
        "latest_accuracy": latest["accuracy"],
        "wpm_improvement": wpm_delta,
        "accuracy_improvement": acc_delta,
        "top_recurring_errors": recurring,
        "attempts": recent_newest_first,
    }
