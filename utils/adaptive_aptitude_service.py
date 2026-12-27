"""
Adaptive Difficulty Aptitude Assessment Service (#2443)
=====================================================
Selects the next question difficulty dynamically based on recent consecutive
answers, keeps test length fixed, avoids repeating questions within a test, and
reports an estimated skill level alongside topic-wise accuracy at completion.

Existing fixed-difficulty aptitude tests remain completely unchanged.
"""

from __future__ import annotations

import json
import os
import random
import sqlite3
import uuid
from typing import Any, Dict, List, Optional, Tuple

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import utc_now_iso

DIFFICULTY_ORDER: Tuple[str, ...] = ("easy", "medium", "hard")
DIFFICULTY_WEIGHTS: Dict[str, float] = {"easy": 1.0, "medium": 2.0, "hard": 3.0}
DEFAULT_START_DIFFICULTY = "medium"
DEFAULT_ADAPTIVE_COUNT = 10
MIN_ADAPTIVE_COUNT = 4
MAX_ADAPTIVE_COUNT = 20

VALID_ADAPTIVE_CATEGORIES: Dict[str, str] = {
    "all": "All Categories (Adaptive Mix)",
    "quantitative": "Quantitative Aptitude",
    "logical_reasoning": "Logical Reasoning",
    "verbal_ability": "Verbal Ability",
    "data_structures": "Basic Data Structures",
}

BANK_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "adaptive_aptitude_questions.json",
)


class AdaptiveAptitudeError(Exception):
    """Raised on invalid adaptive test requests or session state mismatches."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or os.getenv("DATABASE_PATH") or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = sqlite3.connect(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    ensure_adaptive_tables(conn)
    return conn


def ensure_adaptive_tables(conn: sqlite3.Connection) -> None:
    """Ensure `adaptive_aptitude_sessions` table exists."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS adaptive_aptitude_sessions (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'all',
            total_questions INTEGER NOT NULL,
            current_difficulty TEXT NOT NULL DEFAULT 'medium',
            correct_streak INTEGER NOT NULL DEFAULT 0,
            miss_streak INTEGER NOT NULL DEFAULT 0,
            asked_ids_json TEXT NOT NULL,
            responses_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'in_progress',
            final_report_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_adaptive_apt_student
        ON adaptive_aptitude_sessions(student_id, updated_at DESC)
        """
    )
    conn.commit()


def load_adaptive_question_bank(bank_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Load the curated multi-difficulty adaptive aptitude question bank."""
    path = bank_path or BANK_PATH
    if not os.path.exists(path):
        raise AdaptiveAptitudeError(
            f"Adaptive aptitude question bank not found at '{path}'.",
            status_code=500,
        )
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list) or not data:
        raise AdaptiveAptitudeError("Adaptive aptitude question bank is empty.", status_code=500)
    return data


def sanitize_question_for_client(question: Dict[str, Any], question_number: int) -> Dict[str, Any]:
    """Strip canonical answer and explanation before sending to the test runner."""
    return {
        "question_number": question_number,
        "id": question["id"],
        "category": question["category"],
        "category_label": question.get(
            "category_label",
            VALID_ADAPTIVE_CATEGORIES.get(question["category"], question["category"].title()),
        ),
        "topic": question.get("topic", "General"),
        "difficulty": question.get("difficulty", "medium"),
        "question": question["question"],
        "options": list(question.get("options", [])),
    }


def compute_next_difficulty_state(
    current_difficulty: str,
    is_correct: bool,
    correct_streak: int,
    miss_streak: int,
    *,
    step_up_after: int = 2,
    step_down_after: int = 2,
) -> Tuple[str, int, int, str]:
    """
    Update difficulty after an answer using recent consecutive outcomes:
    - Step up one tier (`easy -> medium -> hard`) after `step_up_after` consecutive correct answers.
    - Step down one tier (`hard -> medium -> easy`) after `step_down_after` consecutive misses.
    - Reset streak counters whenever a tier shift happens or momentum flips.

    Returns `(next_difficulty, next_correct_streak, next_miss_streak, adjustment_reason)`.
    """
    curr = current_difficulty if current_difficulty in DIFFICULTY_ORDER else DEFAULT_START_DIFFICULTY
    curr_idx = DIFFICULTY_ORDER.index(curr)

    if is_correct:
        new_correct = correct_streak + 1
        new_miss = 0
        if new_correct >= step_up_after and curr_idx < len(DIFFICULTY_ORDER) - 1:
            next_diff = DIFFICULTY_ORDER[curr_idx + 1]
            return next_diff, 0, 0, f"Increased difficulty from {curr} to {next_diff} after {step_up_after} consecutive correct answers."
        return curr, new_correct, 0, f"Maintained {curr} difficulty."

    new_miss = miss_streak + 1
    new_correct = 0
    if new_miss >= step_down_after and curr_idx > 0:
        next_diff = DIFFICULTY_ORDER[curr_idx - 1]
        return next_diff, 0, 0, f"Decreased difficulty from {curr} to {next_diff} after {step_down_after} consecutive misses."
    return curr, 0, new_miss, f"Maintained {curr} difficulty."


def _pick_next_question(
    pool: List[Dict[str, Any]],
    asked_ids: List[str],
    target_difficulty: str,
    responses: List[Dict[str, Any]],
    seed: Optional[int] = None,
) -> Dict[str, Any]:
    """Pick an unseen question matching target difficulty (with nearest-tier fallback)."""
    asked_set = set(asked_ids)
    unseen = [q for q in pool if q["id"] not in asked_set]
    if not unseen:
        raise AdaptiveAptitudeError("No remaining unseen questions available for this test.")

    target_idx = DIFFICULTY_ORDER.index(
        target_difficulty if target_difficulty in DIFFICULTY_ORDER else DEFAULT_START_DIFFICULTY
    )

    topic_counts: Dict[str, int] = {}
    for resp in responses:
        t = str(resp.get("topic") or "")
        topic_counts[t] = topic_counts.get(t, 0) + 1

    # Prefer target difficulty tier first, then nearest difficulty tier, then least-asked topic
    rng = random.Random(seed)
    unseen_shuffled = list(unseen)
    rng.shuffle(unseen_shuffled)

    unseen_shuffled.sort(
        key=lambda q: (
            abs(DIFFICULTY_ORDER.index(q.get("difficulty", "medium")) - target_idx),
            topic_counts.get(str(q.get("topic") or ""), 0),
        )
    )
    return unseen_shuffled[0]


def estimate_proficiency_level(responses: List[Dict[str, Any]], final_difficulty: str) -> Dict[str, Any]:
    """
    Estimate the candidate's overall aptitude level and topic-wise accuracy
    from difficulty-weighted performance and stabilized final tier.
    """
    total = len(responses)
    if total == 0:
        return {
            "estimated_level": "Foundational",
            "estimated_score_weighted": 0.0,
            "accuracy_percentage": 0.0,
            "highest_difficulty_reached": "easy",
            "final_difficulty": final_difficulty,
            "summary_note": "No questions answered.",
        }

    correct_count = sum(1 for r in responses if r.get("is_correct"))
    accuracy_pct = round((correct_count / total) * 100.0, 1)

    max_points = sum(DIFFICULTY_WEIGHTS.get(r.get("difficulty", "medium"), 2.0) for r in responses)
    earned_points = sum(
        DIFFICULTY_WEIGHTS.get(r.get("difficulty", "medium"), 2.0)
        for r in responses
        if r.get("is_correct")
    )
    weighted_pct = round((earned_points / max_points) * 100.0, 1) if max_points > 0 else 0.0

    # Track highest difficulty reached where student answered at least one question
    reached_indices = [
        DIFFICULTY_ORDER.index(r.get("difficulty", "medium"))
        for r in responses
        if r.get("difficulty") in DIFFICULTY_ORDER
    ]
    highest_diff = DIFFICULTY_ORDER[max(reached_indices)] if reached_indices else "medium"
    hard_correct = sum(
        1 for r in responses if r.get("difficulty") == "hard" and r.get("is_correct")
    )

    if weighted_pct >= 80.0 and (final_difficulty == "hard" or hard_correct >= 2):
        level_label = "Advanced (Strong Placement Readiness)"
    elif weighted_pct >= 65.0 and final_difficulty in ("medium", "hard"):
        level_label = "Upper-Intermediate (Campus Drive Ready)"
    elif weighted_pct >= 45.0:
        level_label = "Intermediate (Building Consistency)"
    else:
        level_label = "Foundational (Focus on Core Concepts)"

    return {
        "estimated_level": level_label,
        "estimated_score_weighted": weighted_pct,
        "accuracy_percentage": accuracy_pct,
        "highest_difficulty_reached": highest_diff,
        "final_difficulty": final_difficulty,
        "summary_note": (
            f"Estimated level: {level_label} ({weighted_pct}% difficulty-weighted score across "
            f"{correct_count}/{total} correct answers, finishing at {final_difficulty} difficulty)."
        ),
    }


def _build_final_report(session_row: sqlite3.Row) -> Dict[str, Any]:
    responses: List[Dict[str, Any]] = json.loads(session_row["responses_json"] or "[]")
    total_questions = len(responses)
    correct_count = sum(1 for r in responses if r.get("is_correct"))
    accuracy_pct = round((correct_count / total_questions) * 100.0, 1) if total_questions > 0 else 0.0
    final_diff = str(session_row["current_difficulty"] or "medium")

    level_info = estimate_proficiency_level(responses, final_diff)

    topic_map: Dict[str, Dict[str, Any]] = {}
    difficulty_map: Dict[str, Dict[str, Any]] = {
        d: {"difficulty": d, "total": 0, "correct": 0, "accuracy_percentage": 0.0}
        for d in DIFFICULTY_ORDER
    }

    for r in responses:
        topic = str(r.get("topic") or "General")
        cat_label = str(r.get("category_label") or r.get("category") or "")
        diff = str(r.get("difficulty") or "medium")
        ok = bool(r.get("is_correct"))

        if topic not in topic_map:
            topic_map[topic] = {
                "topic": topic,
                "category": r.get("category", "all"),
                "category_label": cat_label,
                "total": 0,
                "correct": 0,
                "accuracy_percentage": 0.0,
                "is_weak": False,
            }
        topic_map[topic]["total"] += 1
        if ok:
            topic_map[topic]["correct"] += 1

        if diff in difficulty_map:
            difficulty_map[diff]["total"] += 1
            if ok:
                difficulty_map[diff]["correct"] += 1

    topic_accuracy: List[Dict[str, Any]] = []
    for item in topic_map.values():
        acc = round((item["correct"] / item["total"]) * 100.0, 1) if item["total"] > 0 else 0.0
        item["accuracy_percentage"] = acc
        item["is_weak"] = acc < 60.0
        topic_accuracy.append(item)
    topic_accuracy.sort(key=lambda t: (t["accuracy_percentage"], -t["total"], t["topic"]))

    weak_topics = [t for t in topic_accuracy if t["is_weak"]]

    for d_info in difficulty_map.values():
        tot = d_info["total"]
        d_info["accuracy_percentage"] = round((d_info["correct"] / tot) * 100.0, 1) if tot > 0 else 0.0

    trajectory = [
        {
            "question_number": idx + 1,
            "question_id": r["question_id"],
            "topic": r["topic"],
            "difficulty": r["difficulty"],
            "is_correct": r["is_correct"],
            "next_difficulty": r.get("next_difficulty", r["difficulty"]),
        }
        for idx, r in enumerate(responses)
    ]

    return {
        "session_id": session_row["id"],
        "category": session_row["category"],
        "total_questions": total_questions,
        "correct_count": correct_count,
        "accuracy_percentage": accuracy_pct,
        **level_info,
        "topic_accuracy": topic_accuracy,
        "weak_topics": weak_topics,
        "difficulty_breakdown": list(difficulty_map.values()),
        "difficulty_trajectory": trajectory,
        "reviews": responses,
    }


def start_adaptive_aptitude_session(
    student_id: str,
    *,
    category: str = "all",
    num_questions: int = DEFAULT_ADAPTIVE_COUNT,
    initial_difficulty: str = DEFAULT_START_DIFFICULTY,
    seed: Optional[int] = None,
    bank_path: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Create a new adaptive aptitude test session with a fixed question count,
    returning the session metadata and the first sanitized question.
    """
    owner = str(student_id or "").strip()
    if not owner:
        raise AdaptiveAptitudeError("Student identifier is required.", status_code=400)

    clean_cat = str(category or "all").strip().lower()
    if clean_cat not in VALID_ADAPTIVE_CATEGORIES:
        clean_cat = "all"

    start_diff = str(initial_difficulty or DEFAULT_START_DIFFICULTY).strip().lower()
    if start_diff not in DIFFICULTY_ORDER:
        start_diff = DEFAULT_START_DIFFICULTY

    bank = load_adaptive_question_bank(bank_path=bank_path)
    pool = [q for q in bank if clean_cat == "all" or q.get("category") == clean_cat]
    if not pool:
        pool = bank

    try:
        requested_count = int(num_questions)
    except (TypeError, ValueError) as exc:
        raise AdaptiveAptitudeError("num_questions must be an integer.") from exc

    fixed_total = max(MIN_ADAPTIVE_COUNT, min(requested_count, min(MAX_ADAPTIVE_COUNT, len(pool))))

    first_q = _pick_next_question(pool, [], start_diff, [], seed=seed)
    session_id = f"adapt_{uuid.uuid4().hex[:12]}"
    now_iso = utc_now_iso()

    conn = _get_connection(db_path=db_path)
    try:
        conn.execute(
            """
            INSERT INTO adaptive_aptitude_sessions (
                id, student_id, category, total_questions, current_difficulty,
                correct_streak, miss_streak, asked_ids_json, responses_json,
                status, final_report_json, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, 0, 0, ?, '[]', 'in_progress', NULL, ?, ?)
            """,
            (
                session_id,
                owner,
                clean_cat,
                fixed_total,
                start_diff,
                json.dumps([first_q["id"]]),
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "session_id": session_id,
        "category": clean_cat,
        "category_label": VALID_ADAPTIVE_CATEGORIES[clean_cat],
        "total_questions": fixed_total,
        "answered_count": 0,
        "remaining_questions": fixed_total,
        "current_difficulty": start_diff,
        "completed": False,
        "current_question": sanitize_question_for_client(first_q, 1),
    }


def submit_adaptive_answer(
    student_id: str,
    session_id: str,
    *,
    question_id: str,
    selected_answer: Any,
    seed: Optional[int] = None,
    bank_path: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Evaluate the current answer in an adaptive session, update difficulty from
    recent consecutive outcomes, and either serve the next unseen question or
    complete the test with the final estimated level and topic-wise accuracy report.
    """
    owner = str(student_id or "").strip()
    if not owner:
        raise AdaptiveAptitudeError("Student identifier is required.", status_code=400)

    conn = _get_connection(db_path=db_path)
    try:
        row = conn.execute(
            "SELECT * FROM adaptive_aptitude_sessions WHERE id = ? AND student_id = ?",
            (str(session_id or "").strip(), owner),
        ).fetchone()
        if not row:
            raise AdaptiveAptitudeError("Adaptive aptitude session not found.", status_code=404)

        if row["status"] == "completed":
            report = json.loads(row["final_report_json"] or "{}")
            return {
                "completed": True,
                "report": report,
                "session_id": row["id"],
            }

        asked_ids: List[str] = json.loads(row["asked_ids_json"] or "[]")
        responses: List[Dict[str, Any]] = json.loads(row["responses_json"] or "[]")
        if not asked_ids:
            raise AdaptiveAptitudeError("Adaptive session has no active question.", status_code=400)

        expected_q_id = asked_ids[-1]
        clean_qid = str(question_id or "").strip()
        if clean_qid != expected_q_id:
            raise AdaptiveAptitudeError(
                f"Expected answer for active question '{expected_q_id}', received '{clean_qid}'.",
                status_code=400,
            )

        bank = load_adaptive_question_bank(bank_path=bank_path)
        by_id = {q["id"]: q for q in bank}
        master_q = by_id.get(expected_q_id)
        if not master_q:
            raise AdaptiveAptitudeError(f"Question '{expected_q_id}' not found in bank.", status_code=500)

        user_choice = str(selected_answer or "").strip()
        correct_answer = str(master_q["answer"]).strip()
        is_correct = bool(user_choice and user_choice.lower() == correct_answer.lower())

        curr_diff = str(row["current_difficulty"] or DEFAULT_START_DIFFICULTY)
        next_diff, next_correct_streak, next_miss_streak, reason = compute_next_difficulty_state(
            curr_diff,
            is_correct,
            int(row["correct_streak"] or 0),
            int(row["miss_streak"] or 0),
        )

        response_entry = {
            "question_number": len(responses) + 1,
            "question_id": expected_q_id,
            "category": master_q["category"],
            "category_label": master_q.get("category_label", ""),
            "topic": master_q.get("topic", "General"),
            "difficulty": master_q.get("difficulty", curr_diff),
            "question": master_q["question"],
            "user_answer": user_choice or None,
            "correct_answer": correct_answer,
            "is_correct": is_correct,
            "explanation": master_q.get("explanation", ""),
            "next_difficulty": next_diff,
            "difficulty_note": reason,
        }
        responses.append(response_entry)

        total_questions = int(row["total_questions"])
        now_iso = utc_now_iso()

        if len(responses) >= total_questions:
            conn.execute(
                """
                UPDATE adaptive_aptitude_sessions
                SET current_difficulty = ?, correct_streak = ?, miss_streak = ?,
                    responses_json = ?, status = 'completed', updated_at = ?
                WHERE id = ? AND student_id = ?
                """,
                (
                    next_diff,
                    next_correct_streak,
                    next_miss_streak,
                    json.dumps(responses),
                    now_iso,
                    row["id"],
                    owner,
                ),
            )
            updated_row = conn.execute(
                "SELECT * FROM adaptive_aptitude_sessions WHERE id = ?",
                (row["id"],),
            ).fetchone()
            report = _build_final_report(updated_row)
            conn.execute(
                "UPDATE adaptive_aptitude_sessions SET final_report_json = ? WHERE id = ?",
                (json.dumps(report), row["id"]),
            )
            conn.commit()
            return {
                "session_id": row["id"],
                "completed": True,
                "total_questions": total_questions,
                "answered_count": len(responses),
                "remaining_questions": 0,
                "current_difficulty": next_diff,
                "last_feedback": response_entry,
                "report": report,
            }

        cat = str(row["category"] or "all")
        pool = [q for q in bank if cat == "all" or q.get("category") == cat]
        if not pool:
            pool = bank

        next_q = _pick_next_question(pool, asked_ids, next_diff, responses, seed=seed)
        asked_ids.append(next_q["id"])

        conn.execute(
            """
            UPDATE adaptive_aptitude_sessions
            SET current_difficulty = ?, correct_streak = ?, miss_streak = ?,
                asked_ids_json = ?, responses_json = ?, updated_at = ?
            WHERE id = ? AND student_id = ?
            """,
            (
                next_diff,
                next_correct_streak,
                next_miss_streak,
                json.dumps(asked_ids),
                json.dumps(responses),
                now_iso,
                row["id"],
                owner,
            ),
        )
        conn.commit()

        return {
            "session_id": row["id"],
            "completed": False,
            "total_questions": total_questions,
            "answered_count": len(responses),
            "remaining_questions": total_questions - len(responses),
            "current_difficulty": next_diff,
            "difficulty_note": reason,
            "last_feedback": response_entry,
            "current_question": sanitize_question_for_client(next_q, len(asked_ids)),
        }
    finally:
        conn.close()


def get_adaptive_session_state(
    student_id: str,
    session_id: str,
    *,
    bank_path: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Retrieve the active question or completed report for an owned adaptive session."""
    owner = str(student_id or "").strip()
    if not owner:
        raise AdaptiveAptitudeError("Student identifier is required.", status_code=400)

    conn = _get_connection(db_path=db_path)
    try:
        row = conn.execute(
            "SELECT * FROM adaptive_aptitude_sessions WHERE id = ? AND student_id = ?",
            (str(session_id or "").strip(), owner),
        ).fetchone()
        if not row:
            raise AdaptiveAptitudeError("Adaptive aptitude session not found.", status_code=404)

        if row["status"] == "completed":
            report = json.loads(row["final_report_json"] or "{}")
            return {
                "session_id": row["id"],
                "completed": True,
                "report": report,
            }

        asked_ids: List[str] = json.loads(row["asked_ids_json"] or "[]")
        responses: List[Dict[str, Any]] = json.loads(row["responses_json"] or "[]")
        bank = load_adaptive_question_bank(bank_path=bank_path)
        by_id = {q["id"]: q for q in bank}
        active_q = by_id.get(asked_ids[-1]) if asked_ids else None
        return {
            "session_id": row["id"],
            "completed": False,
            "total_questions": int(row["total_questions"]),
            "answered_count": len(responses),
            "remaining_questions": int(row["total_questions"]) - len(responses),
            "current_difficulty": row["current_difficulty"],
            "current_question": (
                sanitize_question_for_client(active_q, len(asked_ids)) if active_q else None
            ),
        }
    finally:
        conn.close()
