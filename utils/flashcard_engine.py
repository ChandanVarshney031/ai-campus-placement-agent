import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from config import Config
from db.connection import open_sqlite_connection

VALID_MASTERY_STATUSES = frozenset({"new", "needs_review", "mastered"})


class FlashcardEngineError(Exception):
    """Raised when flashcard review inputs or subject filters are invalid."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def load_flashcard_bank(bank_path: Optional[str] = None) -> Dict[str, Any]:
    path = bank_path or os.path.join("data", "core_cs_flashcards.json")
    if not os.path.exists(path):
        raise FlashcardEngineError(f"Flashcard bank not found at '{path}'.", status_code=500)
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def get_flashcard_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cs_flashcard_progress (
            user_id TEXT NOT NULL,
            card_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'new',
            streak INTEGER NOT NULL DEFAULT 0,
            review_count INTEGER NOT NULL DEFAULT 0,
            interval_days INTEGER NOT NULL DEFAULT 0,
            next_review_at TEXT,
            last_reviewed_at TEXT NOT NULL,
            PRIMARY KEY (user_id, card_id)
        )
        """
    )
    return conn


def get_flashcard_deck(
    user_id: str,
    subject_filter: str = "ALL",
    only_needs_review: bool = False,
    db_path: Optional[str] = None,
    bank_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Loads the curated Core CS flashcard deck merged with the student's
    spaced-repetition mastery states (`new`, `needs_review`, `mastered`)
    and computes overall and per-subject mastery summaries.
    """
    bank = load_flashcard_bank(bank_path)
    subjects_map: Dict[str, str] = bank.get("subjects", {})
    all_cards: List[Dict[str, Any]] = bank.get("cards", [])

    clean_subject = (subject_filter or "ALL").strip().upper()
    if clean_subject != "ALL" and clean_subject not in subjects_map:
        raise FlashcardEngineError(
            f"Unsupported subject '{subject_filter}'. Valid options: ALL, {', '.join(subjects_map.keys())}."
        )

    conn = get_flashcard_db_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM cs_flashcard_progress WHERE user_id = ?",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    progress_by_id: Dict[str, Dict[str, Any]] = {
        r["card_id"]: dict(r) for r in rows
    }

    enriched_cards: List[Dict[str, Any]] = []
    for card in all_cards:
        cid = card["id"]
        subj = str(card["subject"]).upper()
        state = progress_by_id.get(cid)
        status = state["status"] if state else "new"
        streak = int(state["streak"]) if state else 0
        review_count = int(state["review_count"]) if state else 0
        interval_days = int(state["interval_days"]) if state else 0
        next_review_at = state["next_review_at"] if state else None

        enriched_cards.append(
            {
                "id": cid,
                "subject": subj,
                "subject_label": subjects_map.get(subj, subj),
                "difficulty": card.get("difficulty", "Medium"),
                "question": card["question"],
                "answer": card["answer"],
                "interview_tip": card.get("interview_tip", ""),
                "status": status,
                "streak": streak,
                "review_count": review_count,
                "interval_days": interval_days,
                "next_review_at": next_review_at,
            }
        )

    # Filter cards for the active deck view
    filtered_cards = enriched_cards
    if clean_subject != "ALL":
        filtered_cards = [c for c in filtered_cards if c["subject"] == clean_subject]
    if only_needs_review:
        filtered_cards = [c for c in filtered_cards if c["status"] == "needs_review"]

    # Sort so `needs_review` and `new` cards surface before `mastered` cards
    priority_order = {"needs_review": 0, "new": 1, "mastered": 2}
    filtered_cards.sort(key=lambda c: (priority_order.get(c["status"], 1), c["id"]))

    # Summary statistics across the active subject scope
    scope_cards = (
        enriched_cards
        if clean_subject == "ALL"
        else [c for c in enriched_cards if c["subject"] == clean_subject]
    )
    total_count = len(scope_cards)
    mastered_count = sum(1 for c in scope_cards if c["status"] == "mastered")
    needs_review_count = sum(1 for c in scope_cards if c["status"] == "needs_review")
    new_count = sum(1 for c in scope_cards if c["status"] == "new")
    mastery_pct = round((mastered_count / total_count) * 100.0, 1) if total_count > 0 else 0.0

    return {
        "subject_filter": clean_subject,
        "subjects": subjects_map,
        "cards": filtered_cards,
        "summary": {
            "total_cards": total_count,
            "mastered": mastered_count,
            "needs_review": needs_review_count,
            "unseen": new_count,
            "mastery_pct": mastery_pct,
        },
    }


def record_flashcard_review(
    user_id: str,
    card_id: str,
    rating: str,
    db_path: Optional[str] = None,
    bank_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Updates spaced-repetition state for a flashcard:
      - `needs_review`: resets streak to 0, sets interval_days = 0 (re-queue immediately).
      - `mastered`: increments streak and schedules exponential spaced interval
                    (1 day -> 3 days -> 7 days -> 14 days).
    """
    bank = load_flashcard_bank(bank_path)
    valid_ids = {c["id"] for c in bank.get("cards", [])}
    clean_card_id = (card_id or "").strip()
    if clean_card_id not in valid_ids:
        raise FlashcardEngineError(f"Unknown flashcard ID '{card_id}'.")

    clean_rating = (rating or "").strip().lower().replace(" ", "_")
    if clean_rating not in ("needs_review", "mastered"):
        raise FlashcardEngineError("Rating must be either 'needs_review' or 'mastered'.")

    now = datetime.now(timezone.utc)
    conn = get_flashcard_db_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM cs_flashcard_progress WHERE user_id = ? AND card_id = ?",
            (user_id, clean_card_id),
        ).fetchone()

        prev_streak = int(existing["streak"]) if existing else 0
        prev_reviews = int(existing["review_count"]) if existing else 0
        prev_interval = int(existing["interval_days"]) if existing else 0

        if clean_rating == "needs_review":
            new_streak = 0
            new_interval = 0
            next_review = now.isoformat()
        else:
            new_streak = prev_streak + 1
            if new_streak == 1:
                new_interval = 1
            elif new_streak == 2:
                new_interval = 3
            else:
                new_interval = min(30, max(7, prev_interval * 2))
            next_review = (now + timedelta(days=new_interval)).isoformat()

        new_review_count = prev_reviews + 1
        conn.execute(
            """
            INSERT INTO cs_flashcard_progress (
                user_id, card_id, status, streak, review_count, interval_days, next_review_at, last_reviewed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, card_id) DO UPDATE SET
                status = excluded.status,
                streak = excluded.streak,
                review_count = excluded.review_count,
                interval_days = excluded.interval_days,
                next_review_at = excluded.next_review_at,
                last_reviewed_at = excluded.last_reviewed_at
            """,
            (
                user_id,
                clean_card_id,
                clean_rating,
                new_streak,
                new_review_count,
                new_interval,
                next_review,
                now.isoformat(),
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "card_id": clean_card_id,
        "status": clean_rating,
        "streak": new_streak,
        "review_count": new_review_count,
        "interval_days": new_interval,
        "next_review_at": next_review,
    }


def reset_flashcard_progress(
    user_id: str,
    subject_filter: str = "ALL",
    db_path: Optional[str] = None,
    bank_path: Optional[str] = None,
) -> int:
    bank = load_flashcard_bank(bank_path)
    clean_subj = (subject_filter or "ALL").strip().upper()
    conn = get_flashcard_db_connection(db_path)
    try:
        if clean_subj == "ALL":
            cursor = conn.execute(
                "DELETE FROM cs_flashcard_progress WHERE user_id = ?",
                (user_id,),
            )
            conn.commit()
            return cursor.rowcount

        target_ids = [
            c["id"] for c in bank.get("cards", []) if str(c["subject"]).upper() == clean_subj
        ]
        if not target_ids:
            return 0
        from utils.sql_safety import placeholder_list

        placeholders = placeholder_list(len(target_ids))
        cursor = conn.execute(
            "DELETE FROM cs_flashcard_progress WHERE user_id = ? AND card_id IN (" + placeholders + ")",
            [user_id, *target_ids],
        )
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()
