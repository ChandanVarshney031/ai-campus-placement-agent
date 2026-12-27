"""
Vocabulary Practice & Spaced-Repetition Service (#2374)
=======================================================
Loads curated vocabulary words (including business and interview vocabulary)
from data/vocabulary_words.json, serves daily quizzes adapted via spaced
repetition, and tracks progress and daily streaks per student in SQLite.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional

from config import Config
from utils.user_timezone_service import get_user_reference_date
from utils.utc_datetime import parse_utc_datetime, utc_now
from db.connection import open_sqlite_connection

_DATA_PATH = Path(__file__).resolve().parents[1] / "data" / "vocabulary_words.json"
INTERVAL_LADDER_DAYS = (1, 3, 7, 14, 30)


def load_vocab_bank(data_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load the curated vocabulary word list JSON for contributors and learners."""
    path = Path(data_path) if data_path else _DATA_PATH
    with path.open("r", encoding="utf-8") as fh:
        payload = json.load(fh)
    return {
        "schema_version": str(payload.get("schema_version", "1.0")),
        "last_reviewed": str(payload.get("last_reviewed", "")),
        "categories": list(payload.get("categories", [])),
        "words": list(payload.get("words", [])),
    }


def _open_vocab_db(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    ensure_vocab_tables(conn)
    return conn


def ensure_vocab_tables(conn: sqlite3.Connection) -> None:
    """Create spaced-repetition progress and per-student streak tables cleanly."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS vocab_word_progress (
            student_id TEXT NOT NULL,
            word_id TEXT NOT NULL,
            interval_days INTEGER NOT NULL DEFAULT 0,
            streak INTEGER NOT NULL DEFAULT 0,
            review_count INTEGER NOT NULL DEFAULT 0,
            correct_count INTEGER NOT NULL DEFAULT 0,
            mastery_status TEXT NOT NULL DEFAULT 'new',
            last_reviewed_at TEXT NOT NULL,
            next_review_at TEXT NOT NULL,
            PRIMARY KEY (student_id, word_id)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS vocab_student_stats (
            student_id TEXT PRIMARY KEY,
            current_streak INTEGER NOT NULL DEFAULT 0,
            longest_streak INTEGER NOT NULL DEFAULT 0,
            last_practice_date TEXT,
            total_answered INTEGER NOT NULL DEFAULT 0,
            total_correct INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


def _load_student_progress_and_stats(
    conn: sqlite3.Connection,
    student_id: str,
) -> tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM vocab_word_progress WHERE student_id = ?",
        (student_id,),
    ).fetchall()
    progress_by_id = {row["word_id"]: dict(row) for row in rows}

    stats_row = conn.execute(
        "SELECT * FROM vocab_student_stats WHERE student_id = ?",
        (student_id,),
    ).fetchone()
    if stats_row:
        stats = dict(stats_row)
    else:
        stats = {
            "student_id": student_id,
            "current_streak": 0,
            "longest_streak": 0,
            "last_practice_date": None,
            "total_answered": 0,
            "total_correct": 0,
        }
    return progress_by_id, stats


def get_vocab_catalog(
    student_id: str = "default_student",
    *,
    category: Optional[str] = None,
    search: Optional[str] = None,
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
    data_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Return curated vocabulary words, category summaries, and per-student stats."""
    bank = load_vocab_bank(data_path)
    all_words = bank["words"]
    categories = bank["categories"]
    valid_categories = {str(c.get("key", "")) for c in categories}

    clean_cat = (category or "all").strip().lower()
    if clean_cat and clean_cat != "all" and clean_cat not in valid_categories:
        raise ValueError(
            f"Unsupported vocabulary category '{category}'. "
            f"Choose from: {', '.join(sorted(valid_categories))}."
        )

    current_time = now or utc_now()
    conn = _open_vocab_db(db_path)
    try:
        progress_by_id, stats = _load_student_progress_and_stats(conn, student_id)
    finally:
        conn.close()

    category_counts: Dict[str, int] = {}
    mastered_count = 0
    learning_count = 0
    needs_review_count = 0
    due_count = 0

    enriched_all: List[Dict[str, Any]] = []
    for w in all_words:
        cat = str(w.get("category", ""))
        category_counts[cat] = category_counts.get(cat, 0) + 1
        state = progress_by_id.get(w["id"])
        status = state["mastery_status"] if state else "new"
        next_review_at = state["next_review_at"] if state else None

        is_due = False
        if state and next_review_at:
            parsed_due, _ = parse_utc_datetime(next_review_at)
            if parsed_due and parsed_due <= current_time:
                is_due = True
        if status == "mastered":
            mastered_count += 1
        elif status == "learning":
            learning_count += 1
        elif status == "needs_review":
            needs_review_count += 1
            is_due = True

        if is_due:
            due_count += 1

        enriched_all.append(
            {
                **w,
                "mastery_status": status,
                "interval_days": int(state["interval_days"]) if state else 0,
                "word_streak": int(state["streak"]) if state else 0,
                "review_count": int(state["review_count"]) if state else 0,
                "next_review_at": next_review_at,
                "is_due": is_due,
            }
        )

    query = (search or "").strip().lower()
    filtered: List[Dict[str, Any]] = []
    for item in enriched_all:
        if clean_cat != "all" and str(item.get("category", "")).lower() != clean_cat:
            continue
        if query:
            haystack = " ".join(
                [
                    str(item.get("word", "")),
                    str(item.get("meaning", "")),
                    str(item.get("example", "")),
                    str(item.get("common_confusions", "")),
                ]
            ).lower()
            if query not in haystack:
                continue
        filtered.append(item)

    enriched_categories = [
        {**c, "word_count": category_counts.get(str(c.get("key", "")), 0)}
        for c in categories
    ]

    return {
        "schema_version": bank["schema_version"],
        "last_reviewed": bank["last_reviewed"],
        "categories": enriched_categories,
        "words": filtered,
        "total_words": len(all_words),
        "filtered_count": len(filtered),
        "student_stats": {
            "student_id": student_id,
            "current_streak": int(stats["current_streak"]),
            "longest_streak": int(stats["longest_streak"]),
            "last_practice_date": stats["last_practice_date"],
            "total_answered": int(stats["total_answered"]),
            "total_correct": int(stats["total_correct"]),
            "mastered_count": mastered_count,
            "learning_count": learning_count,
            "needs_review_count": needs_review_count,
            "due_count": due_count,
        },
    }


def _build_meaning_choices(word_entry: Dict[str, Any], pool: List[Dict[str, Any]]) -> tuple[List[str], int]:
    """Deterministically build 4 distinct meaning choices for Quiz mode."""
    target_meaning = word_entry["meaning"]
    distractors = [
        other["meaning"]
        for other in pool
        if other["id"] != word_entry["id"] and other["meaning"] != target_meaning
    ]
    # Order distractors deterministically using a hash digest so no randomness is stored
    seed_bytes = hashlib.sha256(str(word_entry["id"]).encode("utf-8")).digest()
    stride = (seed_bytes[0] % max(1, min(17, len(distractors)))) or 1
    start = int.from_bytes(seed_bytes[1:3], "big") % len(distractors)

    picked: List[str] = []
    idx = start
    attempts = 0
    while len(picked) < 3 and attempts < len(distractors) * 2:
        cand = distractors[idx % len(distractors)]
        if cand not in picked:
            picked.append(cand)
        idx += stride
        attempts += 1

    options = [target_meaning] + picked
    # Deterministic rotation based on word_id hash byte so correct answer position varies cleanly
    slot = seed_bytes[3] % len(options)
    rotated = options[slot:] + options[:slot]
    correct_idx = rotated.index(target_meaning)
    return rotated, correct_idx


def get_daily_vocab_quiz(
    student_id: str = "default_student",
    *,
    category: str = "all",
    count: int = 8,
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
    data_path: Optional[Path] = None,
    timezone_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Assemble an adaptive daily quiz prioritizing overdue SRS reviews before unseen words."""
    current_time = now or utc_now()
    local_quiz_date, resolved_tz = get_user_reference_date(
        student_id,
        now_utc=current_time,
        timezone_override=timezone_name,
        db_path=db_path,
    )
    catalog = get_vocab_catalog(
        student_id=student_id,
        category=category,
        now=current_time,
        db_path=db_path,
        data_path=data_path,
    )
    all_bank = load_vocab_bank(data_path)["words"]
    candidates = list(catalog["words"])

    def _priority_key(w: Dict[str, Any]) -> tuple[int, str, str]:
        status = w["mastery_status"]
        if status == "needs_review":
            return (0, str(w.get("next_review_at") or ""), w["id"])
        if w["is_due"]:
            return (1, str(w.get("next_review_at") or ""), w["id"])
        if status == "new":
            return (2, "", w["id"])
        return (3, str(w.get("next_review_at") or ""), w["id"])

    candidates.sort(key=_priority_key)
    safe_count = max(1, min(int(count), len(candidates))) if candidates else 0
    selected = candidates[:safe_count]

    quiz_items = []
    for entry in selected:
        choices, correct_idx = _build_meaning_choices(entry, all_bank)
        quiz_items.append(
            {
                "word_id": entry["id"],
                "word": entry["word"],
                "category": entry["category"],
                "part_of_speech": entry["part_of_speech"],
                "choices": choices,
                "correct_index": correct_idx,
                "meaning": entry["meaning"],
                "example": entry["example"],
                "common_confusions": entry["common_confusions"],
                "mastery_status": entry["mastery_status"],
                "interval_days": entry["interval_days"],
                "is_due": entry["is_due"],
            }
        )

    return {
        "scored_without_ai": True,
        "quiz_date": local_quiz_date.isoformat(),
        "timezone": resolved_tz,
        "category": (category or "all").strip().lower(),
        "quiz_items": quiz_items,
        "student_stats": catalog["student_stats"],
    }


def _next_interval_for_correct(prev_interval: int) -> int:
    for days in INTERVAL_LADDER_DAYS:
        if days > prev_interval:
            return days
    return INTERVAL_LADDER_DAYS[-1]


def _update_daily_streak(
    prev_streak: int,
    longest_streak: int,
    last_practice_date: Optional[str],
    today_date: date,
) -> tuple[int, int]:
    today_iso = today_date.isoformat()
    if last_practice_date == today_iso:
        current = max(1, prev_streak)
    elif last_practice_date:
        try:
            prev_day = date.fromisoformat(last_practice_date)
        except ValueError:
            prev_day = None
        if prev_day and (today_date - prev_day).days == 1:
            current = prev_streak + 1
        else:
            current = 1
    else:
        current = 1
    return current, max(longest_streak, current)


def record_vocab_quiz_answer(
    student_id: str,
    word_id: str,
    *,
    selected_meaning: Optional[str] = None,
    selected_index: Optional[int] = None,
    choices: Optional[List[str]] = None,
    now: Optional[datetime] = None,
    db_path: Optional[str] = None,
    data_path: Optional[Path] = None,
    timezone_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Score one quiz answer offline and update SRS intervals + per-student streak."""
    bank = load_vocab_bank(data_path)
    by_id = {w["id"]: w for w in bank["words"]}
    clean_id = (word_id or "").strip()
    if clean_id not in by_id:
        raise ValueError(f"Unknown word_id '{word_id}'.")

    word_entry = by_id[clean_id]
    true_meaning = word_entry["meaning"]

    chosen_text = (selected_meaning or "").strip()
    if not chosen_text and selected_index is not None:
        pool_choices = choices
        if not pool_choices:
            pool_choices, _ = _build_meaning_choices(word_entry, bank["words"])
        if 0 <= int(selected_index) < len(pool_choices):
            chosen_text = str(pool_choices[int(selected_index)]).strip()

    is_correct = bool(chosen_text and chosen_text == true_meaning)
    current_time = now or utc_now()
    now_iso = current_time.isoformat()

    conn = _open_vocab_db(db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM vocab_word_progress WHERE student_id = ? AND word_id = ?",
            (student_id, clean_id),
        ).fetchone()

        prev_streak = int(existing["streak"]) if existing else 0
        prev_interval = int(existing["interval_days"]) if existing else 0
        prev_reviews = int(existing["review_count"]) if existing else 0
        prev_correct = int(existing["correct_count"]) if existing else 0

        if is_correct:
            new_word_streak = prev_streak + 1
            new_interval = _next_interval_for_correct(prev_interval)
            new_status = "mastered" if new_word_streak >= 2 else "learning"
            next_due = (current_time + timedelta(days=new_interval)).isoformat()
        else:
            new_word_streak = 0
            new_interval = 0
            new_status = "needs_review"
            next_due = now_iso

        conn.execute(
            """
            INSERT INTO vocab_word_progress (
                student_id, word_id, interval_days, streak, review_count,
                correct_count, mastery_status, last_reviewed_at, next_review_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(student_id, word_id) DO UPDATE SET
                interval_days = excluded.interval_days,
                streak = excluded.streak,
                review_count = excluded.review_count,
                correct_count = excluded.correct_count,
                mastery_status = excluded.mastery_status,
                last_reviewed_at = excluded.last_reviewed_at,
                next_review_at = excluded.next_review_at
            """,
            (
                student_id,
                clean_id,
                new_interval,
                new_word_streak,
                prev_reviews + 1,
                prev_correct + (1 if is_correct else 0),
                new_status,
                now_iso,
                next_due,
            ),
        )

        stats_row = conn.execute(
            "SELECT * FROM vocab_student_stats WHERE student_id = ?",
            (student_id,),
        ).fetchone()
        old_daily = int(stats_row["current_streak"]) if stats_row else 0
        old_longest = int(stats_row["longest_streak"]) if stats_row else 0
        old_date = stats_row["last_practice_date"] if stats_row else None
        old_answered = int(stats_row["total_answered"]) if stats_row else 0
        old_right = int(stats_row["total_correct"]) if stats_row else 0

        local_today, resolved_tz = get_user_reference_date(
            student_id,
            now_utc=current_time,
            timezone_override=timezone_name,
            db_path=db_path,
        )
        new_daily, new_longest = _update_daily_streak(
            old_daily,
            old_longest,
            old_date,
            local_today,
        )
        today_iso = local_today.isoformat()
        conn.execute(
            """
            INSERT INTO vocab_student_stats (
                student_id, current_streak, longest_streak, last_practice_date,
                total_answered, total_correct, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(student_id) DO UPDATE SET
                current_streak = excluded.current_streak,
                longest_streak = excluded.longest_streak,
                last_practice_date = excluded.last_practice_date,
                total_answered = excluded.total_answered,
                total_correct = excluded.total_correct,
                updated_at = excluded.updated_at
            """,
            (
                student_id,
                new_daily,
                new_longest,
                today_iso,
                old_answered + 1,
                old_right + (1 if is_correct else 0),
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "scored_without_ai": True,
        "word_id": clean_id,
        "word": word_entry["word"],
        "is_correct": is_correct,
        "meaning": true_meaning,
        "example": word_entry["example"],
        "common_confusions": word_entry["common_confusions"],
        "word_progress": {
            "mastery_status": new_status,
            "interval_days": new_interval,
            "word_streak": new_word_streak,
            "next_review_at": next_due,
        },
        "student_stats": {
            "student_id": student_id,
            "current_streak": new_daily,
            "longest_streak": new_longest,
            "last_practice_date": today_iso,
            "timezone": resolved_tz,
            "total_answered": old_answered + 1,
            "total_correct": old_right + (1 if is_correct else 0),
        },
    }
