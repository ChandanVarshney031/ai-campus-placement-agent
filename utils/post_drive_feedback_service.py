"""
Post-Drive Anonymous Student Feedback & Coordinator Summary Service (#2438)
===========================================================================
Collects anonymous post-drive student ratings (process, communication,
difficulty, timing) and free-text comments once per registered student per drive,
allows coordinators to disable the form per drive, and reveals only aggregated
averages and extracted free-text themes once a minimum response count is met.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sqlite3
import uuid
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional, Tuple

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))
        SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "post-drive-feedback-dev-salt")

from utils.utc_datetime import utc_now_iso

DEFAULT_MIN_RESPONSES = 3
MAX_COMMENT_LEN = 1000
MAX_COMPANY_LEN = 120
MAX_ROLE_LEN = 120

RATING_DIMENSIONS: Tuple[str, ...] = (
    "process_rating",
    "communication_rating",
    "difficulty_rating",
    "timing_rating",
)

DIMENSION_LABELS: Dict[str, str] = {
    "process_rating": "Process Smoothness",
    "communication_rating": "Communication Clarity",
    "difficulty_rating": "Assessment Difficulty Fit",
    "timing_rating": "Schedule & Timing",
}

_THEME_RULES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    (
        "Schedule Delays & Waiting Time",
        ("delay", "late", "wait", "waiting", "reschedule", "postpone", "clash", "overtime", "slot"),
    ),
    (
        "Communication & Instructions",
        ("communication", "unclear", "confusing", "email", "notice", "update", "syllabus", "pattern", "instruction"),
    ),
    (
        "Test / Interview Difficulty",
        ("hard", "tough", "difficult", "tricky", "dsa", "system design", "easy", "level", "cutoff"),
    ),
    (
        "Platform / Logistics Issues",
        ("portal", "link", "network", "glitch", "audio", "mic", "camera", "venue", "room", "seating"),
    ),
    (
        "Well-Organized & Helpful",
        ("smooth", "organized", "organised", "helpful", "clear", "fair", "timely", "friendly", "great"),
    ),
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class PostDriveFeedbackError(Exception):
    """Raised when post-drive feedback validation, permissions, or toggles fail."""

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
    ensure_post_drive_tables(conn)
    return conn


def ensure_post_drive_tables(conn: sqlite3.Connection) -> None:
    """Create placement drives, one-per-student receipts, and anonymous responses tables."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS placement_drives (
            id TEXT PRIMARY KEY,
            company_name TEXT NOT NULL,
            role_title TEXT NOT NULL,
            drive_date TEXT NOT NULL,
            feedback_enabled INTEGER NOT NULL DEFAULT 1,
            registered_students_json TEXT NOT NULL DEFAULT '[]',
            invites_sent_count INTEGER NOT NULL DEFAULT 0,
            last_invited_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS post_drive_feedback_receipts (
            drive_id TEXT NOT NULL REFERENCES placement_drives(id) ON DELETE CASCADE,
            responder_token TEXT NOT NULL,
            submitted_date TEXT NOT NULL,
            PRIMARY KEY (drive_id, responder_token)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS post_drive_feedback_responses (
            id TEXT PRIMARY KEY,
            drive_id TEXT NOT NULL REFERENCES placement_drives(id) ON DELETE CASCADE,
            process_rating INTEGER NOT NULL CHECK(process_rating BETWEEN 1 AND 5),
            communication_rating INTEGER NOT NULL CHECK(communication_rating BETWEEN 1 AND 5),
            difficulty_rating INTEGER NOT NULL CHECK(difficulty_rating BETWEEN 1 AND 5),
            timing_rating INTEGER NOT NULL CHECK(timing_rating BETWEEN 1 AND 5),
            comment TEXT NOT NULL DEFAULT '',
            themes_json TEXT NOT NULL DEFAULT '[]',
            submitted_date TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_post_drive_resp_drive
        ON post_drive_feedback_responses(drive_id)
        """
    )
    conn.commit()


def _responder_token(drive_id: str, student_id: str) -> str:
    """Compute a one-way keyed digest so receipts prevent repeats without storing student IDs."""
    key_raw = str(
        os.getenv("FLASK_SECRET_KEY")
        or getattr(Config, "SECRET_KEY", "post-drive-feedback-dev-salt")
    ).encode("utf-8")
    msg = f"{drive_id.strip()}::{student_id.strip()}".encode("utf-8")
    return hmac.new(key_raw, msg, hashlib.sha256).hexdigest()


def _clean_text(value: Any, label: str, max_len: int, *, required: bool = True) -> str:
    stripped = _HTML_TAG_RE.sub("", str(value or "")).strip()
    cleaned = re.sub(r"\s+", " ", stripped)
    if required and len(cleaned) < 2:
        raise PostDriveFeedbackError(f"{label} must be at least 2 characters.")
    if len(cleaned) > max_len:
        raise PostDriveFeedbackError(f"{label} must be {max_len} characters or fewer.")
    return cleaned


def _parse_rating(value: Any, label: str) -> int:
    try:
        rating = int(value)
    except (TypeError, ValueError) as exc:
        raise PostDriveFeedbackError(f"{label} must be an integer between 1 and 5.") from exc
    if rating < 1 or rating > 5:
        raise PostDriveFeedbackError(f"{label} must be between 1 and 5.")
    return rating


def extract_feedback_themes(comment: str) -> List[str]:
    """Deterministically tag a sanitized comment with high-level post-drive themes."""
    lowered = str(comment or "").strip().lower()
    if not lowered:
        return []
    matched: List[str] = []
    for theme_name, keywords in _THEME_RULES:
        if any(re.search(r"\b" + re.escape(kw) + r"\b", lowered) for kw in keywords):
            matched.append(theme_name)
    if not matched:
        matched.append("General Process Observation")
    return matched


def seed_default_drives_if_empty(*, db_path: Optional[str] = None) -> None:
    """Insert initial sample drives only when `placement_drives` is completely empty."""
    conn = _get_connection(db_path=db_path)
    try:
        count = conn.execute("SELECT COUNT(*) FROM placement_drives").fetchone()[0]
        if count > 0:
            return
        now_iso = utc_now_iso()
        samples = [
            (
                "drv_sample_tech",
                "Acme Cloud Systems",
                "Software Development Engineer I",
                now_iso[:10],
                1,
                "[]",
            ),
            (
                "drv_sample_data",
                "FinPulse Analytics",
                "Associate Data Analyst",
                now_iso[:10],
                1,
                "[]",
            ),
        ]
        for did, comp, role, ddate, enabled, reg_json in samples:
            conn.execute(
                """
                INSERT INTO placement_drives (
                    id, company_name, role_title, drive_date, feedback_enabled,
                    registered_students_json, invites_sent_count, last_invited_at,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 0, '', ?, ?)
                """,
                (did, comp, role, ddate, enabled, reg_json, now_iso, now_iso),
            )
        conn.commit()
    finally:
        conn.close()


def create_placement_drive(
    *,
    company_name: str,
    role_title: str,
    drive_date: Optional[str] = None,
    feedback_enabled: bool = True,
    registered_student_ids: Optional[Iterable[str]] = None,
    drive_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a campus placement drive record with per-drive feedback settings."""
    comp = _clean_text(company_name, "Company name", MAX_COMPANY_LEN)
    role = _clean_text(role_title, "Role title", MAX_ROLE_LEN)
    now_iso = utc_now_iso()
    clean_date = str(drive_date or now_iso[:10]).strip()
    if not _DATE_RE.match(clean_date):
        raise PostDriveFeedbackError("Drive date must use YYYY-MM-DD format.")

    clean_reg = sorted(
        {str(s).strip() for s in (registered_student_ids or []) if str(s).strip()}
    )
    did = str(drive_id or f"drv_{uuid.uuid4().hex[:10]}").strip()

    conn = _get_connection(db_path=db_path)
    try:
        conn.execute(
            """
            INSERT INTO placement_drives (
                id, company_name, role_title, drive_date, feedback_enabled,
                registered_students_json, invites_sent_count, last_invited_at,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 0, '', ?, ?)
            """,
            (
                did,
                comp,
                role,
                clean_date,
                1 if feedback_enabled else 0,
                json.dumps(clean_reg),
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM placement_drives WHERE id = ?", (did,)).fetchone()
    finally:
        conn.close()

    return _row_to_drive(row)


def _row_to_drive(row: sqlite3.Row) -> Dict[str, Any]:
    reg_list = json.loads(row["registered_students_json"] or "[]")
    return {
        "id": row["id"],
        "company_name": row["company_name"],
        "role_title": row["role_title"],
        "drive_date": row["drive_date"],
        "feedback_enabled": bool(row["feedback_enabled"]),
        "registered_count": len(reg_list),
        "invites_sent_count": int(row["invites_sent_count"] or 0),
        "last_invited_at": row["last_invited_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def set_drive_feedback_enabled(
    drive_id: str,
    enabled: bool,
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Enable or disable the anonymous post-drive feedback form for one drive."""
    clean_id = str(drive_id or "").strip()
    now_iso = utc_now_iso()
    conn = _get_connection(db_path=db_path)
    try:
        cur = conn.execute(
            """
            UPDATE placement_drives
            SET feedback_enabled = ?, updated_at = ?
            WHERE id = ?
            """,
            (1 if enabled else 0, now_iso, clean_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise PostDriveFeedbackError("Placement drive not found.", status_code=404)
        row = conn.execute("SELECT * FROM placement_drives WHERE id = ?", (clean_id,)).fetchone()
    finally:
        conn.close()

    return _row_to_drive(row)


def send_post_drive_feedback_invites(
    drive_id: str,
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Record dispatch of the short anonymous feedback form to registered students
    for an enabled drive. Respects per-drive disabled state.
    """
    clean_id = str(drive_id or "").strip()
    conn = _get_connection(db_path=db_path)
    try:
        row = conn.execute("SELECT * FROM placement_drives WHERE id = ?", (clean_id,)).fetchone()
        if not row:
            raise PostDriveFeedbackError("Placement drive not found.", status_code=404)
        if not bool(row["feedback_enabled"]):
            raise PostDriveFeedbackError(
                "Cannot send invites while feedback form is disabled for this drive.",
                status_code=400,
            )

        registered = json.loads(row["registered_students_json"] or "[]")
        invited_count = len(registered)
        now_iso = utc_now_iso()
        conn.execute(
            """
            UPDATE placement_drives
            SET invites_sent_count = ?, last_invited_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (invited_count, now_iso, now_iso, clean_id),
        )
        conn.commit()
        return {
            "drive_id": clean_id,
            "invites_sent": invited_count,
            "last_invited_at": now_iso,
        }
    finally:
        conn.close()


def list_drives_for_student(
    student_id: Optional[str] = None,
    *,
    auto_seed: bool = False,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List placement drives annotated with submission status for `student_id`."""
    if auto_seed:
        seed_default_drives_if_empty(db_path=db_path)

    clean_sid = str(student_id or "").strip()
    conn = _get_connection(db_path=db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM placement_drives ORDER BY drive_date DESC, created_at DESC"
        ).fetchall()
        drives: List[Dict[str, Any]] = []
        for row in rows:
            d = _row_to_drive(row)
            reg_list = json.loads(row["registered_students_json"] or "[]")
            is_registered = (not reg_list) or (bool(clean_sid) and clean_sid in reg_list)
            already_submitted = False
            if clean_sid:
                token = _responder_token(d["id"], clean_sid)
                hit = conn.execute(
                    "SELECT 1 FROM post_drive_feedback_receipts WHERE drive_id = ? AND responder_token = ?",
                    (d["id"], token),
                ).fetchone()
                already_submitted = hit is not None
            resp_count = conn.execute(
                "SELECT COUNT(*) FROM post_drive_feedback_responses WHERE drive_id = ?",
                (d["id"],),
            ).fetchone()[0]
            d["is_registered"] = is_registered
            d["already_submitted"] = already_submitted
            d["response_count"] = int(resp_count)
            drives.append(d)
        return drives
    finally:
        conn.close()


def submit_anonymous_drive_feedback(
    *,
    drive_id: str,
    student_id: str,
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Validate and store one anonymous response per student per drive.
    Prevents duplicate submissions via an unlinkable keyed receipt while
    storing zero student identifiers inside the feedback response table.
    """
    clean_sid = str(student_id or "").strip()
    if not clean_sid:
        raise PostDriveFeedbackError("Sign in is required to submit drive feedback.", status_code=401)
    if not isinstance(payload, dict):
        raise PostDriveFeedbackError("Invalid feedback payload.")

    clean_drive_id = str(drive_id or "").strip()
    process_rating = _parse_rating(payload.get("process_rating"), "Process rating")
    communication_rating = _parse_rating(payload.get("communication_rating"), "Communication rating")
    difficulty_rating = _parse_rating(payload.get("difficulty_rating"), "Difficulty rating")
    timing_rating = _parse_rating(payload.get("timing_rating"), "Timing rating")
    comment = _clean_text(payload.get("comment", ""), "Feedback comment", MAX_COMMENT_LEN, required=False)

    themes = extract_feedback_themes(comment) if comment else []
    token = _responder_token(clean_drive_id, clean_sid)
    today_date = utc_now_iso()[:10]
    response_id = f"pdfb_{uuid.uuid4().hex[:12]}"

    conn = _get_connection(db_path=db_path)
    try:
        drive = conn.execute(
            "SELECT * FROM placement_drives WHERE id = ?",
            (clean_drive_id,),
        ).fetchone()
        if not drive:
            raise PostDriveFeedbackError("Placement drive not found.", status_code=404)

        if not bool(drive["feedback_enabled"]):
            raise PostDriveFeedbackError(
                "Feedback form is disabled for this drive.",
                status_code=403,
            )

        registered = json.loads(drive["registered_students_json"] or "[]")
        if registered and clean_sid not in registered:
            raise PostDriveFeedbackError(
                "Only students registered for this drive can submit feedback.",
                status_code=403,
            )

        existing = conn.execute(
            "SELECT 1 FROM post_drive_feedback_receipts WHERE drive_id = ? AND responder_token = ?",
            (clean_drive_id, token),
        ).fetchone()
        if existing:
            raise PostDriveFeedbackError(
                "You have already submitted anonymous feedback for this drive.",
                status_code=409,
            )

        conn.execute(
            """
            INSERT INTO post_drive_feedback_receipts (drive_id, responder_token, submitted_date)
            VALUES (?, ?, ?)
            """,
            (clean_drive_id, token, today_date),
        )
        conn.execute(
            """
            INSERT INTO post_drive_feedback_responses (
                id, drive_id, process_rating, communication_rating,
                difficulty_rating, timing_rating, comment, themes_json, submitted_date
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                response_id,
                clean_drive_id,
                process_rating,
                communication_rating,
                difficulty_rating,
                timing_rating,
                comment,
                json.dumps(themes),
                today_date,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "submitted": True,
        "drive_id": clean_drive_id,
        "anonymous": True,
    }


def get_drive_feedback_summary(
    drive_id: str,
    *,
    min_responses: int = DEFAULT_MIN_RESPONSES,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Return aggregated coordinator summary (averages across the 4 ratings and
    free-text theme counts) only when at least `min_responses` responses exist.
    Never exposes responder identities or individual unaggregated rows below threshold.
    """
    clean_id = str(drive_id or "").strip()
    threshold = max(1, int(min_responses))

    conn = _get_connection(db_path=db_path)
    try:
        drive_row = conn.execute(
            "SELECT * FROM placement_drives WHERE id = ?",
            (clean_id,),
        ).fetchone()
        if not drive_row:
            raise PostDriveFeedbackError("Placement drive not found.", status_code=404)

        rows = conn.execute(
            """
            SELECT process_rating, communication_rating, difficulty_rating, timing_rating,
                   comment, themes_json
            FROM post_drive_feedback_responses
            WHERE drive_id = ?
            """,
            (clean_id,),
        ).fetchall()
    finally:
        conn.close()

    drive_info = _row_to_drive(drive_row)
    count = len(rows)

    if count < threshold:
        return {
            "drive": drive_info,
            "response_count": count,
            "min_responses": threshold,
            "threshold_met": False,
            "privacy_notice": (
                f"Aggregated results are hidden until at least {threshold} anonymous "
                f"responses are collected ({count}/{threshold} received)."
            ),
            "averages": None,
            "overall_average": None,
            "themes": [],
        }

    sums = {dim: 0 for dim in RATING_DIMENSIONS}
    theme_counter: Counter[str] = Counter()
    for r in rows:
        for dim in RATING_DIMENSIONS:
            sums[dim] += int(r[dim])
        row_themes = json.loads(r["themes_json"] or "[]")
        for theme in row_themes:
            theme_counter[str(theme)] += 1

    averages = {dim: round(sums[dim] / count, 2) for dim in RATING_DIMENSIONS}
    overall_avg = round(sum(averages.values()) / len(RATING_DIMENSIONS), 2)
    themes = [
        {"theme": theme, "mentions": mentions}
        for theme, mentions in theme_counter.most_common()
    ]

    return {
        "drive": drive_info,
        "response_count": count,
        "min_responses": threshold,
        "threshold_met": True,
        "privacy_notice": (
            f"Showing strictly anonymous aggregates across {count} responses."
        ),
        "averages": averages,
        "overall_average": overall_avg,
        "themes": themes,
    }
