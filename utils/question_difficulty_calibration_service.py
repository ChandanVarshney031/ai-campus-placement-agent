from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, MutableMapping, Optional, Sequence, Tuple

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import utc_now_iso

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

VALID_RATINGS = ("too_easy", "about_right", "too_hard")
RATING_ALIASES: Dict[str, str] = {
    "too_easy": "too_easy",
    "easy": "too_easy",
    "about_right": "about_right",
    "appropriate": "about_right",
    "just_right": "about_right",
    "right": "about_right",
    "too_hard": "too_hard",
    "too_difficult": "too_hard",
    "hard": "too_hard",
}

DIFFICULTY_LEVELS: Tuple[str, str, str] = ("Easy", "Medium", "Hard")
DIFFICULTY_ALIASES: Dict[str, str] = {
    "easy": "Easy",
    "beginner": "Easy",
    "1": "Easy",
    "medium": "Medium",
    "intermediate": "Medium",
    "2": "Medium",
    "hard": "Hard",
    "advanced": "Hard",
    "expert": "Hard",
    "3": "Hard",
}

# Documented calibration constants (#2956)
MIN_RATINGS_FOR_ADJUSTMENT = 5
MIN_RATINGS_FOR_DISAGREEMENT = 4
MEAN_SHIFT_ADJUST_THRESHOLD = 0.35
DISAGREEMENT_ALERT_THRESHOLD = 0.45
DISAGREEMENT_BLOCK_ADJUST_THRESHOLD = 0.60

# Documented abuse limits (#2956)
MAX_SUBMISSIONS_PER_WINDOW = 25
RATE_LIMIT_WINDOW_SECONDS = 900
MAX_EDITS_PER_QUESTION = 3


class DifficultyCalibrationError(Exception):
    """Raised when question difficulty rating input or abuse rules fail."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def normalize_rating(raw: Any) -> str:
    cleaned = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    canonical = RATING_ALIASES.get(cleaned)
    if not canonical:
        raise DifficultyCalibrationError(
            f"Invalid rating '{raw}'. Allowed values: too_easy, about_right, too_hard."
        )
    return canonical


def normalize_nominal_difficulty(raw: Any) -> str:
    cleaned = str(raw or "Medium").strip().lower()
    return DIFFICULTY_ALIASES.get(cleaned, "Medium")


def _parse_iso_utc(raw: Optional[str]) -> Optional[datetime]:
    cleaned = str(raw or "").strip()
    if not cleaned:
        return None
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    resolved = db_path or Config.DATABASE_PATH
    parent = os.path.dirname(resolved)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(resolved)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS question_difficulty_votes (
            student_id TEXT NOT NULL,
            question_id TEXT NOT NULL,
            rating TEXT NOT NULL,
            nominal_difficulty TEXT NOT NULL DEFAULT 'Medium',
            edit_count INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (student_id, question_id)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_qdv_question ON question_difficulty_votes(question_id)"
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS question_difficulty_abuse_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT NOT NULL,
            question_id TEXT NOT NULL,
            submitted_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_qdae_student_time "
        "ON question_difficulty_abuse_events(student_id, submitted_at)"
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS question_difficulty_moderation (
            question_id TEXT PRIMARY KEY,
            nominal_difficulty TEXT NOT NULL DEFAULT 'Medium',
            override_difficulty TEXT NOT NULL DEFAULT '',
            moderation_status TEXT NOT NULL DEFAULT 'open',
            moderator_note TEXT NOT NULL DEFAULT '',
            moderated_by TEXT NOT NULL DEFAULT '',
            moderated_at TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.commit()
    return conn


def compute_calibration_summary(
    *,
    question_id: str,
    nominal_difficulty: str,
    counts: Dict[str, int],
    override_difficulty: str = "",
    moderation_status: str = "open",
    min_ratings: int = MIN_RATINGS_FOR_ADJUSTMENT,
) -> Dict[str, Any]:
    """
    Documented pure calibration algorithm (#2956):
      - Adjusts displayed difficulty only once `total_votes >= min_ratings` (default 5).
      - Suppresses auto-adjustment if disagreement is extreme (`disagreement_index >= 0.60`).
      - Computes disagreement index (`2 * min(too_easy_share, too_hard_share)`) and confidence score/tier.
    """
    nominal = normalize_nominal_difficulty(nominal_difficulty)
    c_easy = max(0, int(counts.get("too_easy", 0) or 0))
    c_right = max(0, int(counts.get("about_right", 0) or 0))
    c_hard = max(0, int(counts.get("too_hard", 0) or 0))
    total_votes = c_easy + c_right + c_hard

    if total_votes == 0:
        confidence_score = 0.0
        confidence_pct = 0
        confidence_level = "low"
        disagreement_index = 0.0
        mean_shift = 0.0
        displayed = nominal
        is_adjusted = False
        large_disagreement = False
        explanation = f"Needs at least {min_ratings} ratings before automatic adjustment (0/{min_ratings})."
    elif total_votes < min_ratings:
        easy_share = c_easy / total_votes
        hard_share = c_hard / total_votes
        disagreement_index = round(2.0 * min(easy_share, hard_share), 3)
        mean_shift = round((c_hard - c_easy) / total_votes, 3)
        confidence_score = round(min(0.39, (total_votes / max(1, min_ratings)) * 0.39), 2)
        confidence_pct = int(round(confidence_score * 100))
        confidence_level = "low"
        displayed = nominal
        is_adjusted = False
        large_disagreement = (
            total_votes >= MIN_RATINGS_FOR_DISAGREEMENT
            and disagreement_index >= DISAGREEMENT_ALERT_THRESHOLD
            and moderation_status != "dismissed"
        )
        explanation = (
            f"Preliminary feedback only ({total_votes}/{min_ratings} minimum ratings reached); "
            f"keeping initial '{nominal}' label."
        )
    else:
        easy_share = c_easy / total_votes
        hard_share = c_hard / total_votes
        top_share = max(c_easy, c_right, c_hard) / total_votes
        disagreement_index = round(2.0 * min(easy_share, hard_share), 3)
        mean_shift = round((c_hard - c_easy) / total_votes, 3)

        sample_factor = min(1.0, total_votes / 15.0)
        raw_conf = (0.55 * top_share) + (0.45 * sample_factor) - (0.35 * disagreement_index)
        confidence_score = round(max(0.05, min(0.99, raw_conf)), 2)
        confidence_pct = int(round(confidence_score * 100))

        large_disagreement = (
            disagreement_index >= DISAGREEMENT_ALERT_THRESHOLD
            and moderation_status != "dismissed"
        )

        if disagreement_index >= DISAGREEMENT_BLOCK_ADJUST_THRESHOLD:
            displayed = nominal
            is_adjusted = False
            explanation = (
                f"Polarized feedback (disagreement {disagreement_index:.2f}); kept '{nominal}' "
                "and flagged for moderator review."
            )
        else:
            tier_idx = DIFFICULTY_LEVELS.index(nominal)
            if mean_shift >= MEAN_SHIFT_ADJUST_THRESHOLD and tier_idx < len(DIFFICULTY_LEVELS) - 1:
                displayed = DIFFICULTY_LEVELS[tier_idx + 1]
                is_adjusted = displayed != nominal
                explanation = (
                    f"Adjusted from '{nominal}' to '{displayed}' based on {total_votes} ratings "
                    f"(shift {mean_shift:+.2f})."
                )
            elif mean_shift <= -MEAN_SHIFT_ADJUST_THRESHOLD and tier_idx > 0:
                displayed = DIFFICULTY_LEVELS[tier_idx - 1]
                is_adjusted = displayed != nominal
                explanation = (
                    f"Adjusted from '{nominal}' to '{displayed}' based on {total_votes} ratings "
                    f"(shift {mean_shift:+.2f})."
                )
            else:
                displayed = nominal
                is_adjusted = False
                explanation = f"Community ratings align with '{nominal}' ({total_votes} ratings)."

        if disagreement_index >= 0.50 or confidence_score < 0.45:
            confidence_level = "low"
        elif total_votes >= 10 and confidence_score >= 0.70 and disagreement_index < 0.35:
            confidence_level = "high"
        else:
            confidence_level = "medium"

    if override_difficulty in DIFFICULTY_LEVELS:
        displayed = override_difficulty
        is_adjusted = displayed != nominal
        explanation = f"Moderator set displayed difficulty to '{displayed}' (nominal '{nominal}')."

    confidence_label = (
        f"{confidence_level.capitalize()} confidence ({confidence_pct}% · {total_votes} "
        f"rating{'s' if total_votes != 1 else ''})"
    )

    return {
        "question_id": question_id,
        "nominal_difficulty": nominal,
        "displayed_difficulty": displayed,
        "is_adjusted": is_adjusted,
        "min_ratings_required": min_ratings,
        "total_votes": total_votes,
        "counts": {
            "too_easy": c_easy,
            "about_right": c_right,
            "too_hard": c_hard,
        },
        "mean_shift": mean_shift,
        "disagreement_index": disagreement_index,
        "large_disagreement": large_disagreement,
        "moderation_status": moderation_status,
        "override_difficulty": override_difficulty,
        "confidence_score": confidence_score,
        "confidence_pct": confidence_pct,
        "confidence_level": confidence_level,
        "confidence_label": confidence_label,
        "explanation": explanation,
    }


def _check_abuse_limits(
    conn: sqlite3.Connection,
    student_id: str,
    question_id: str,
    *,
    now_utc: datetime,
    max_per_window: int,
    window_seconds: int,
    max_edits_per_question: int,
) -> Tuple[Optional[sqlite3.Row], int]:
    """Enforce burst rate limit and per-question edit limit."""
    cutoff_iso = (now_utc - timedelta(seconds=window_seconds)).isoformat().replace("+00:00", "Z")
    recent_row = conn.execute(
        """
        SELECT COUNT(*) AS cnt FROM question_difficulty_abuse_events
        WHERE student_id = ? AND submitted_at >= ?
        """,
        (student_id, cutoff_iso),
    ).fetchone()
    if recent_row and int(recent_row["cnt"]) >= max_per_window:
        raise DifficultyCalibrationError(
            f"Rate limit exceeded: at most {max_per_window} difficulty ratings allowed every "
            f"{window_seconds // 60} minutes.",
            status_code=429,
        )

    existing = conn.execute(
        "SELECT * FROM question_difficulty_votes WHERE student_id = ? AND question_id = ?",
        (student_id, question_id),
    ).fetchone()
    next_edit_count = 0
    if existing is not None:
        current_edits = int(existing["edit_count"] or 0)
        if current_edits >= max_edits_per_question:
            raise DifficultyCalibrationError(
                f"You have reached the maximum of {max_edits_per_question} rating revisions for this question.",
                status_code=429,
            )
        next_edit_count = current_edits + 1

    return existing, next_edit_count


def submit_question_difficulty_vote(
    *,
    question_id: str,
    student_id: str,
    rating: str,
    nominal_difficulty: str = "Medium",
    answered: bool = False,
    now_utc: Optional[datetime] = None,
    max_per_window: int = MAX_SUBMISSIONS_PER_WINDOW,
    window_seconds: int = RATE_LIMIT_WINDOW_SECONDS,
    max_edits_per_question: int = MAX_EDITS_PER_QUESTION,
    min_ratings: int = MIN_RATINGS_FOR_ADJUSTMENT,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Record a post-answer student difficulty vote with deduplication and abuse protection."""
    clean_qid = str(question_id or "").strip()
    if not clean_qid:
        raise DifficultyCalibrationError("question_id is required.")
    clean_student = str(student_id or "").strip()
    if not clean_student:
        raise DifficultyCalibrationError("student_id is required.")
    if not answered:
        raise DifficultyCalibrationError(
            "You can rate question difficulty only after answering the question."
        )

    canonical_rating = normalize_rating(rating)
    nominal = normalize_nominal_difficulty(nominal_difficulty)
    effective_now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = effective_now.isoformat().replace("+00:00", "Z")

    conn = _get_db_connection(db_path=db_path)
    try:
        existing, next_edit_count = _check_abuse_limits(
            conn,
            clean_student,
            clean_qid,
            now_utc=effective_now,
            max_per_window=max_per_window,
            window_seconds=window_seconds,
            max_edits_per_question=max_edits_per_question,
        )

        if existing is None:
            conn.execute(
                """
                INSERT INTO question_difficulty_votes (
                    student_id, question_id, rating, nominal_difficulty,
                    edit_count, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 0, ?, ?)
                """,
                (clean_student, clean_qid, canonical_rating, nominal, now_iso, now_iso),
            )
        else:
            conn.execute(
                """
                UPDATE question_difficulty_votes
                SET rating = ?, nominal_difficulty = ?, edit_count = ?, updated_at = ?
                WHERE student_id = ? AND question_id = ?
                """,
                (canonical_rating, nominal, next_edit_count, now_iso, clean_student, clean_qid),
            )

        conn.execute(
            """
            INSERT INTO question_difficulty_abuse_events (student_id, question_id, submitted_at)
            VALUES (?, ?, ?)
            """,
            (clean_student, clean_qid, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    calibration = get_question_calibration(
        clean_qid,
        nominal_difficulty=nominal,
        min_ratings=min_ratings,
        db_path=db_path,
    )
    return {
        "student_rating": canonical_rating,
        "updated_existing": existing is not None,
        "calibration": calibration,
    }


def _fetch_counts_map(
    conn: sqlite3.Connection,
    question_ids: Optional[Sequence[str]] = None,
) -> Tuple[Dict[str, Dict[str, int]], Dict[str, str], Dict[str, sqlite3.Row]]:
    counts_map: Dict[str, Dict[str, int]] = {}
    nominals_map: Dict[str, str] = {}
    mod_map: Dict[str, sqlite3.Row] = {}

    if question_ids is not None:
        clean_ids = [str(qid).strip() for qid in question_ids if str(qid).strip()]
        if not clean_ids:
            return counts_map, nominals_map, mod_map
        placeholders = ",".join("?" for _ in clean_ids)
        vote_rows = conn.execute(
            f"""
            SELECT question_id, rating, nominal_difficulty, COUNT(*) AS cnt
            FROM question_difficulty_votes
            WHERE question_id IN ({placeholders})
            GROUP BY question_id, rating, nominal_difficulty
            """,
            clean_ids,
        ).fetchall()
        mod_rows = conn.execute(
            f"SELECT * FROM question_difficulty_moderation WHERE question_id IN ({placeholders})",
            clean_ids,
        ).fetchall()
    else:
        vote_rows = conn.execute(
            """
            SELECT question_id, rating, nominal_difficulty, COUNT(*) AS cnt
            FROM question_difficulty_votes
            GROUP BY question_id, rating, nominal_difficulty
            """
        ).fetchall()
        mod_rows = conn.execute("SELECT * FROM question_difficulty_moderation").fetchall()

    for r in vote_rows:
        qid = str(r["question_id"])
        bucket = counts_map.setdefault(qid, {"too_easy": 0, "about_right": 0, "too_hard": 0})
        rating = str(r["rating"])
        if rating in bucket:
            bucket[rating] += int(r["cnt"] or 0)
        if r["nominal_difficulty"]:
            nominals_map[qid] = str(r["nominal_difficulty"])

    for mr in mod_rows:
        mod_map[str(mr["question_id"])] = mr

    return counts_map, nominals_map, mod_map


def get_question_calibration(
    question_id: str,
    *,
    nominal_difficulty: str = "Medium",
    min_ratings: int = MIN_RATINGS_FOR_ADJUSTMENT,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Return calibrated difficulty, vote distribution, and confidence for a single question."""
    clean_qid = str(question_id or "").strip()
    conn = _get_db_connection(db_path=db_path)
    try:
        counts_map, nominals_map, mod_map = _fetch_counts_map(conn, [clean_qid])
    finally:
        conn.close()

    mod_row = mod_map.get(clean_qid)
    eff_nominal = (
        str(mod_row["nominal_difficulty"])
        if mod_row and mod_row["nominal_difficulty"]
        else nominals_map.get(clean_qid, nominal_difficulty)
    )
    override_diff = str(mod_row["override_difficulty"] or "") if mod_row else ""
    mod_status = str(mod_row["moderation_status"] or "open") if mod_row else "open"

    return compute_calibration_summary(
        question_id=clean_qid,
        nominal_difficulty=eff_nominal,
        counts=counts_map.get(clean_qid, {}),
        override_difficulty=override_diff,
        moderation_status=mod_status,
        min_ratings=min_ratings,
    )


def get_batch_calibrations(
    question_nominals: Dict[str, str],
    *,
    min_ratings: int = MIN_RATINGS_FOR_ADJUSTMENT,
    db_path: Optional[str] = None,
) -> Dict[str, Dict[str, Any]]:
    """Compute calibrated summaries for multiple question IDs in one SQLite pass."""
    qids = [str(k).strip() for k in question_nominals.keys() if str(k).strip()]
    conn = _get_db_connection(db_path=db_path)
    try:
        counts_map, nominals_map, mod_map = _fetch_counts_map(conn, qids)
    finally:
        conn.close()

    out: Dict[str, Dict[str, Any]] = {}
    for qid in qids:
        mod_row = mod_map.get(qid)
        eff_nominal = question_nominals.get(qid) or nominals_map.get(qid, "Medium")
        override_diff = str(mod_row["override_difficulty"] or "") if mod_row else ""
        mod_status = str(mod_row["moderation_status"] or "open") if mod_row else "open"
        out[qid] = compute_calibration_summary(
            question_id=qid,
            nominal_difficulty=eff_nominal,
            counts=counts_map.get(qid, {}),
            override_difficulty=override_diff,
            moderation_status=mod_status,
            min_ratings=min_ratings,
        )
    return out


def enrich_questions_with_difficulty(
    questions: List[Dict[str, Any]],
    *,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Attach calibrated `displayed_difficulty`, `difficulty_confidence`, and `calibration`
    to question dictionaries returned to practice UIs without breaking existing difficulty filters.
    """
    if not questions:
        return questions

    q_nominals = {
        str(q.get("id")): str(q.get("difficulty") or "Medium")
        for q in questions
        if q.get("id")
    }
    calibrations = get_batch_calibrations(q_nominals, db_path=db_path)

    for q in questions:
        qid = str(q.get("id") or "")
        cal = calibrations.get(qid)
        if not cal:
            continue
        q["nominal_difficulty"] = cal["nominal_difficulty"]
        q["displayed_difficulty"] = cal["displayed_difficulty"]
        q["difficulty_confidence"] = cal["confidence_level"]
        q["difficulty_confidence_pct"] = cal["confidence_pct"]
        q["difficulty_confidence_label"] = cal["confidence_label"]
        q["calibration"] = cal
        if cal["is_adjusted"]:
            # Reflect calibrated difficulty cleanly when minimum ratings passed
            orig = str(q.get("difficulty") or "")
            if orig.islower():
                q["difficulty"] = cal["displayed_difficulty"].lower()
            else:
                q["difficulty"] = cal["displayed_difficulty"]
    return questions


def _load_question_lookup(data_dir: Optional[Path] = None) -> Dict[str, Dict[str, str]]:
    """Look up human-readable question text & source bank for moderator dashboards."""
    base = Path(data_dir) if data_dir else DATA_DIR
    lookup: Dict[str, Dict[str, str]] = {}

    for fname, bank_label in (
        ("web_fundamentals_questions.json", "Web Fundamentals"),
        ("cloud_fundamentals_questions.json", "Cloud Fundamentals"),
        ("roadmap_checkpoint_bank.json", "Roadmap Checkpoints"),
    ):
        p = base / fname
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                for q in data.get("questions") or []:
                    qid = str(q.get("id") or "")
                    if qid:
                        lookup[qid] = {
                            "question": str(q.get("question") or ""),
                            "source_bank": bank_label,
                            "nominal_difficulty": normalize_nominal_difficulty(q.get("difficulty")),
                        }
            except Exception:
                pass

    iq_path = base / "interview_questions.json"
    if iq_path.is_file():
        try:
            items = json.loads(iq_path.read_text(encoding="utf-8"))
            if isinstance(items, list):
                for q in items:
                    qid = str(q.get("id") or "")
                    if qid:
                        lookup[qid] = {
                            "question": str(q.get("question") or ""),
                            "source_bank": "Interview Question Bank",
                            "nominal_difficulty": normalize_nominal_difficulty(q.get("difficulty")),
                        }
        except Exception:
            pass

    svq_path = base / "skill_verification_quizzes.json"
    if svq_path.is_file():
        try:
            svq = json.loads(svq_path.read_text(encoding="utf-8"))
            for grp in svq.get("skills") or []:
                for q in grp.get("questions") or []:
                    qid = str(q.get("id") or "")
                    if qid:
                        lookup[qid] = {
                            "question": str(q.get("question") or ""),
                            "source_bank": f"Skill Quiz ({grp.get('skill_name', '')})",
                            "nominal_difficulty": normalize_nominal_difficulty(q.get("difficulty")),
                        }
        except Exception:
            pass

    return lookup


def list_disagreement_questions(
    *,
    min_disagreement: float = DISAGREEMENT_ALERT_THRESHOLD,
    min_votes: int = MIN_RATINGS_FOR_DISAGREEMENT,
    include_all_rated: bool = False,
    data_dir: Optional[Path] = None,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Return questions with high student difficulty disagreement for moderators,
    sorted by highest `disagreement_index` and vote count.
    """
    conn = _get_db_connection(db_path=db_path)
    try:
        counts_map, nominals_map, mod_map = _fetch_counts_map(conn, None)
    finally:
        conn.close()

    q_lookup = _load_question_lookup(data_dir=data_dir)
    flagged: List[Dict[str, Any]] = []

    all_qids = set(counts_map.keys()) | set(mod_map.keys())
    for qid in all_qids:
        mod_row = mod_map.get(qid)
        meta = q_lookup.get(qid, {})
        nominal = meta.get("nominal_difficulty") or nominals_map.get(qid, "Medium")
        override_diff = str(mod_row["override_difficulty"] or "") if mod_row else ""
        mod_status = str(mod_row["moderation_status"] or "open") if mod_row else "open"

        summary = compute_calibration_summary(
            question_id=qid,
            nominal_difficulty=nominal,
            counts=counts_map.get(qid, {}),
            override_difficulty=override_diff,
            moderation_status=mod_status,
        )
        qualifies = (
            summary["total_votes"] >= min_votes
            and summary["disagreement_index"] >= min_disagreement
        )
        if include_all_rated or qualifies or mod_status == "override":
            flagged.append(
                {
                    **summary,
                    "question_text": meta.get("question") or qid,
                    "source_bank": meta.get("source_bank") or "Practice Bank",
                    "moderator_note": str(mod_row["moderator_note"] or "") if mod_row else "",
                    "moderated_by": str(mod_row["moderated_by"] or "") if mod_row else "",
                    "moderated_at": str(mod_row["moderated_at"] or "") if mod_row else "",
                }
            )

    flagged.sort(
        key=lambda item: (-item["disagreement_index"], -item["total_votes"], item["question_id"])
    )
    return flagged


def moderate_disagreement_question(
    *,
    question_id: str,
    action: str,
    moderator_id: str,
    override_difficulty: str = "",
    note: str = "",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Allow a moderator to override difficulty, dismiss disagreement flag, or reset votes."""
    clean_qid = str(question_id or "").strip()
    if not clean_qid:
        raise DifficultyCalibrationError("question_id is required.")

    clean_action = str(action or "").strip().lower()
    if clean_action not in ("override", "dismiss", "reset_votes"):
        raise DifficultyCalibrationError("action must be 'override', 'dismiss', or 'reset_votes'.")

    now_iso = utc_now_iso()
    conn = _get_db_connection(db_path=db_path)
    try:
        current = get_question_calibration(clean_qid, db_path=db_path)
        nominal = current["nominal_difficulty"]

        if clean_action == "override":
            norm_override = normalize_nominal_difficulty(override_difficulty)
            conn.execute(
                """
                INSERT INTO question_difficulty_moderation (
                    question_id, nominal_difficulty, override_difficulty,
                    moderation_status, moderator_note, moderated_by, moderated_at
                ) VALUES (?, ?, ?, 'override', ?, ?, ?)
                ON CONFLICT(question_id) DO UPDATE SET
                    override_difficulty = excluded.override_difficulty,
                    moderation_status = 'override',
                    moderator_note = excluded.moderator_note,
                    moderated_by = excluded.moderated_by,
                    moderated_at = excluded.moderated_at
                """,
                (clean_qid, nominal, norm_override, note.strip(), moderator_id, now_iso),
            )
        elif clean_action == "dismiss":
            conn.execute(
                """
                INSERT INTO question_difficulty_moderation (
                    question_id, nominal_difficulty, override_difficulty,
                    moderation_status, moderator_note, moderated_by, moderated_at
                ) VALUES (?, ?, '', 'dismissed', ?, ?, ?)
                ON CONFLICT(question_id) DO UPDATE SET
                    moderation_status = 'dismissed',
                    moderator_note = excluded.moderator_note,
                    moderated_by = excluded.moderated_by,
                    moderated_at = excluded.moderated_at
                """,
                (clean_qid, nominal, note.strip(), moderator_id, now_iso),
            )
        else:
            conn.execute(
                "DELETE FROM question_difficulty_votes WHERE question_id = ?",
                (clean_qid,),
            )
            conn.execute(
                """
                INSERT INTO question_difficulty_moderation (
                    question_id, nominal_difficulty, override_difficulty,
                    moderation_status, moderator_note, moderated_by, moderated_at
                ) VALUES (?, ?, '', 'open', ?, ?, ?)
                ON CONFLICT(question_id) DO UPDATE SET
                    override_difficulty = '',
                    moderation_status = 'open',
                    moderator_note = excluded.moderator_note,
                    moderated_by = excluded.moderated_by,
                    moderated_at = excluded.moderated_at
                """,
                (clean_qid, nominal, note.strip(), moderator_id, now_iso),
            )
        conn.commit()
    finally:
        conn.close()

    return get_question_calibration(clean_qid, db_path=db_path)
