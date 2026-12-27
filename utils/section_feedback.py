import os
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from config import Config
from db.connection import open_sqlite_connection

ALLOWED_FEEDBACK_SECTIONS = frozenset(
    {
        "resume_analysis",
        "job_match",
        "skill_gaps",
        "roadmap",
        "interview_questions",
    }
)

ALLOWED_RATINGS = frozenset({"up", "down"})
MAX_REASON_LENGTH = 200

EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)?\d{3,5}[\s.-]?\d{4}")


class SectionFeedbackError(Exception):
    """Raised when anonymous section feedback validation fails."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def sanitize_short_reason(raw_reason: Any) -> str:
    """
    Trims and strips any accidental email addresses or phone numbers from the
    optional short feedback note so personal details are never persisted.
    """
    text = " ".join(str(raw_reason or "").strip().split())
    if not text:
        return ""
    text = EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = PHONE_RE.sub("[REDACTED_PHONE]", text)
    return text[:MAX_REASON_LENGTH]


def get_feedback_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    # Privacy-by-design schema: NO user_id, NO analysis_id, NO resume_text, NO IP/session columns
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS section_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            section_name TEXT NOT NULL,
            rating TEXT NOT NULL CHECK(rating IN ('up', 'down')),
            prompt_version TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_section_feedback_section_ver ON section_feedback(section_name, prompt_version)"
    )
    return conn


def record_anonymous_feedback(
    section_name: str,
    rating: str,
    reason: Any = "",
    prompt_version: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Stores anonymous section feedback containing ONLY:
      - section_name
      - rating ('up' or 'down')
      - prompt_version
      - optional sanitized short reason (max 200 chars, PII-redacted)
    Explicitly ignores and never stores resume text, analysis IDs, or user details.
    """
    clean_section = (section_name or "").strip().lower()
    if clean_section not in ALLOWED_FEEDBACK_SECTIONS:
        raise SectionFeedbackError(
            f"Invalid section '{section_name}'. Allowed sections: {', '.join(sorted(ALLOWED_FEEDBACK_SECTIONS))}."
        )

    clean_rating = (rating or "").strip().lower()
    if clean_rating not in ALLOWED_RATINGS:
        raise SectionFeedbackError("Rating must be either 'up' or 'down'.")

    active_prompt_version = str(
        prompt_version or getattr(Config, "PROMPT_VERSION", "2026.12.1")
    ).strip()[:64]

    clean_reason = sanitize_short_reason(reason)
    created_at = datetime.now(timezone.utc).isoformat()

    conn = get_feedback_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO section_feedback (section_name, rating, prompt_version, reason, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (clean_section, clean_rating, active_prompt_version, clean_reason, created_at),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "section_name": clean_section,
        "rating": clean_rating,
        "prompt_version": active_prompt_version,
        "reason": clean_reason,
        "created_at": created_at,
    }
