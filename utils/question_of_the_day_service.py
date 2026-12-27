"""
Question of the Day Service (#918).
====================================
Selects one question per day from existing question banks (aptitude and interview questions),
rotating deterministically by date so all users see the exact same question on any given day.
Provides:
1. Deterministic date-based question selection with modulo repeat fallback for banks with few questions.
2. Supports Multiple Choice Questions (aptitude) and short-text / conceptual questions (interview).
3. Evaluates answers, provides immediate feedback, model answers, and explanations.
4. Tracks student submissions in `daily_question_submissions`.
5. Updates the candidate's daily preparation streak upon answering (once per day).
6. Provides an archive of past days' questions and previous answers.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from utils.database import get_db_connection
from db.streaks import record_preparation_activity

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
APTITUDE_QUESTIONS_FILE = DATA_DIR / "aptitude_questions.json"
INTERVIEW_QUESTIONS_FILE = DATA_DIR / "interview_questions.json"


def ensure_qotd_tables(conn: Optional[sqlite3.Connection] = None) -> None:
    """Creates tables for daily question responses and archive tracking."""
    def _create(c: sqlite3.Connection) -> None:
        cursor = c.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS daily_question_submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id TEXT NOT NULL,
                question_date TEXT NOT NULL,
                question_id TEXT NOT NULL,
                question_type TEXT NOT NULL, -- 'mcq' or 'text'
                student_answer TEXT NOT NULL,
                is_correct INTEGER DEFAULT 0,
                feedback TEXT,
                submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(student_id, question_date)
            )
        """)
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_qotd_student_date ON daily_question_submissions(student_id, question_date)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_qotd_date ON daily_question_submissions(question_date)")
        c.commit()

    if conn is not None:
        _create(conn)
    else:
        with get_db_connection() as connection:
            _create(connection)


class QuestionOfTheDayService:
    """Service to load, rotate, evaluate, and archive questions of the day."""

    def __init__(self, data_dir: Optional[Path] = None):
        self.data_dir = data_dir or DATA_DIR
        ensure_qotd_tables()
        self._aptitude_bank = self._load_json(self.data_dir / "aptitude_questions.json")
        self._interview_bank = self._load_json(self.data_dir / "interview_questions.json")

    def _load_json(self, path: Path) -> List[Dict[str, Any]]:
        if not path.exists():
            return []
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, list) else []
        except Exception as e:
            logger.warning(f"Error loading questions from {path}: {e}")
            return []

    def get_unified_bank(self) -> List[Dict[str, Any]]:
        """
        Combines and normalizes aptitude and interview questions into a deterministic pool.
        Even if the bank has very few items or only one, modulo indexing handles repeats without error.
        """
        pool: List[Dict[str, Any]] = []

        # 1. Add aptitude (MCQ) questions
        for item in self._aptitude_bank:
            q_id = str(item.get("id", f"apt_{len(pool)}"))
            pool.append({
                "id": q_id,
                "type": "mcq",
                "category": item.get("category_label") or item.get("category", "Aptitude"),
                "topic": item.get("topic", "General Aptitude"),
                "difficulty": item.get("difficulty", "medium"),
                "question": item.get("question", ""),
                "options": item.get("options", []),
                "correct_answer": str(item.get("answer", "")).strip(),
                "explanation": item.get("explanation", ""),
            })

        # 2. Add interview questions (short text / conceptual), excluding disabled items (#2722)
        try:
            from utils.question_edit_history_service import get_all_question_state_overrides
            q_overrides = get_all_question_state_overrides()
        except Exception:
            q_overrides = {}

        for item in self._interview_bank:
            q_id = str(item.get("id", f"int_{len(pool)}"))
            effective_item = dict(item)
            if q_id in q_overrides:
                effective_item.update(q_overrides[q_id])
                if not effective_item.get("is_enabled", True):
                    continue
            # Outline points become the explanation / model points
            outlines = effective_item.get("short_answer_outline", [])
            takeaway = effective_item.get("key_takeaway", "")
            explanation = " ".join(outlines) if outlines else takeaway
            if takeaway and takeaway not in explanation:
                explanation += f" Key Tip: {takeaway}"

            pool.append({
                "id": q_id,
                "type": "text",
                "category": f"Interview ({str(effective_item.get('category', 'HR')).upper()})",
                "topic": ", ".join(effective_item.get("tags", ["Interview Prep"])),
                "difficulty": effective_item.get("difficulty", "Medium"),
                "question": effective_item.get("question", ""),
                "options": [],
                "correct_answer": takeaway or "Demonstrate structured thinking using STAR format.",
                "explanation": explanation or "Provide a structured, authentic answer addressing key competencies.",
            })

        # Fallback if both banks are empty
        if not pool:
            pool.append({
                "id": "fallback_01",
                "type": "mcq",
                "category": "Problem Solving",
                "topic": "Logic",
                "difficulty": "Easy",
                "question": "What is the time complexity of searching in a balanced Binary Search Tree (BST)?",
                "options": ["O(1)", "O(log n)", "O(n)", "O(n log n)"],
                "correct_answer": "O(log n)",
                "explanation": "In a balanced BST, the height is logarithmic (log2 n), making search O(log n)."
            })

        return pool

    def get_question_for_date(self, target_date: Optional[date] = None) -> Dict[str, Any]:
        """
        Determines the question for a given date.
        Uses epoch days modulo pool length so all users see the exact same question on the same calendar day.
        Changes deterministically the next day.
        """
        d = target_date or date.today()
        pool = self.get_unified_bank()
        pool_size = len(pool)

        # Number of days since a fixed epoch
        days_ordinal = d.toordinal()
        selected_index = days_ordinal % pool_size

        q = dict(pool[selected_index])
        q["date"] = d.isoformat()
        q["date_display"] = d.strftime("%A, %B %d, %Y")
        return q

    def get_daily_status(self, student_id: str, target_date: Optional[date] = None) -> Dict[str, Any]:
        """
        Returns the question of the day along with whether the student has already answered it today.
        """
        d = target_date or date.today()
        date_str = d.isoformat()
        clean_student = str(student_id or "default_student").strip()

        question = self.get_question_for_date(d)

        with get_db_connection() as conn:
            ensure_qotd_tables(conn)
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM daily_question_submissions
                WHERE student_id = ? AND question_date = ?
            """, (clean_student, date_str))
            sub = cursor.fetchone()

        answered = sub is not None
        result = {
            "question": {
                "id": question["id"],
                "date": question["date"],
                "date_display": question["date_display"],
                "type": question["type"],
                "category": question["category"],
                "topic": question["topic"],
                "difficulty": question["difficulty"],
                "question": question["question"],
                "options": question["options"],
            },
            "has_answered": answered,
        }

        # Include explanation and feedback only if already answered
        if answered:
            result["submission"] = {
                "student_answer": sub["student_answer"],
                "is_correct": bool(sub["is_correct"]),
                "feedback": sub["feedback"],
                "correct_answer": question["correct_answer"],
                "explanation": question["explanation"],
            }
        return result

    def submit_answer(
        self,
        student_id: str,
        answer: str,
        target_date: Optional[date] = None
    ) -> Dict[str, Any]:
        """
        Submits student answer for the given date's question.
        Evaluates correctness, saves submission, updates streak once per day,
        and returns feedback + explanation.
        """
        d = target_date or date.today()
        date_str = d.isoformat()
        clean_student = str(student_id or "default_student").strip()
        clean_answer = str(answer or "").strip()

        if not clean_answer:
            raise ValueError("Answer cannot be empty.")

        question = self.get_question_for_date(d)
        q_type = question["type"]
        is_correct = False
        feedback = ""

        if q_type == "mcq":
            correct_ans = question["correct_answer"].strip().lower()
            student_ans = clean_answer.lower()
            if student_ans == correct_ans:
                is_correct = True
                feedback = "Correct! Well done."
            else:
                is_correct = False
                feedback = f"Incorrect. The correct answer is: {question['correct_answer']}."
        else:
            # Text / conceptual question: evaluate effort / keywords (at least 15 characters of thought)
            is_correct = len(clean_answer) >= 15
            feedback = (
                "Great effort! Compare your answer against the model outline and key takeaways below."
                if is_correct
                else "Your response was very brief. Try articulating a fuller explanation using STAR format."
            )

        now_iso = datetime.now(timezone.utc).isoformat()

        with get_db_connection() as conn:
            ensure_qotd_tables(conn)
            cursor = conn.cursor()
            cursor.execute("""
                INSERT OR REPLACE INTO daily_question_submissions (
                    student_id, question_date, question_id, question_type, student_answer, is_correct, feedback, submitted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                clean_student, date_str, question["id"], q_type, clean_answer,
                1 if is_correct else 0, feedback, now_iso
            ))
            conn.commit()

        # Update candidate preparation streak once per day
        streak_result = record_preparation_activity(
            student_id=clean_student,
            activity_type="question_of_the_day",
            metadata={"question_id": question["id"], "question_date": date_str, "type": q_type},
            activity_date=date_str
        )

        return {
            "status": "success",
            "question_id": question["id"],
            "date": date_str,
            "is_correct": is_correct,
            "feedback": feedback,
            "correct_answer": question["correct_answer"],
            "explanation": question["explanation"],
            "streak": streak_result,
        }

    def get_archive(
        self,
        student_id: str,
        limit_days: int = 7,
        current_date: Optional[date] = None
    ) -> List[Dict[str, Any]]:
        """
        Returns a small archive of previous days' questions (e.g. past 7 days)
        along with the student's submission status for each.
        """
        today_d = current_date or date.today()
        clean_student = str(student_id or "default_student").strip()
        archive: List[Dict[str, Any]] = []

        with get_db_connection() as conn:
            ensure_qotd_tables(conn)
            cursor = conn.cursor()
            cursor.execute("""
                SELECT question_date, student_answer, is_correct, feedback
                FROM daily_question_submissions
                WHERE student_id = ?
            """, (clean_student,))
            submissions_by_date = {row["question_date"]: dict(row) for row in cursor.fetchall()}

        # Days 1 to limit_days back
        for i in range(1, limit_days + 1):
            past_d = today_d - timedelta(days=i)
            past_date_str = past_d.isoformat()
            q = self.get_question_for_date(past_d)
            sub = submissions_by_date.get(past_date_str)

            archive.append({
                "id": q["id"],
                "date": past_date_str,
                "date_display": past_d.strftime("%a, %b %d"),
                "question": q["question"],
                "type": q["type"],
                "category": q["category"],
                "options": q["options"],
                "correct_answer": q["correct_answer"],
                "explanation": q["explanation"],
                "has_answered": sub is not None,
                "student_answer": sub.get("student_answer") if sub else None,
                "is_correct": bool(sub.get("is_correct")) if sub else None,
            })

        return archive
