"""
Extempore / 1-Minute Speaking Practice Service (#2215).

Loads 40+ curated speaking topics across 4 categories, serves random topics by
category, configures sequential 30s thinking + 60s speaking timers, evaluates
spoken or typed responses across structure, filler words, and pace (WPM), and
stores attempts for longitudinal tracking.
"""

from __future__ import annotations

import json
import random
import re
import sqlite3
import uuid
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from db.connection import get_connection
from utils.input_validator import HTML_TAGS_REGEX, ValidationError
from utils.speech_analysis_service import analyze_speech_metrics

EXTEMPORE_TOPICS_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "extempore_topics.json"
)

THINKING_SECONDS = 30
SPEAKING_SECONDS = 60
MIN_TRANSCRIPT_CHARS = 15
MAX_TRANSCRIPT_CHARS = 4000

_SIGNPOST_RE = re.compile(
    r"\b(?:firstly|first|secondly|second|finally|moreover|however|for example|for instance|because|on one hand|in summary|in conclusion|to conclude|overall)\b",
    re.IGNORECASE,
)
_CLOSING_RE = re.compile(
    r"\b(?:in conclusion|to conclude|to summarize|in summary|overall|therefore|ultimately|thank you)\b",
    re.IGNORECASE,
)


class ExtemporeDataError(ValueError):
    """Raised when curated extempore topics JSON fails validation."""


@lru_cache(maxsize=4)
def _cached_load_topics(resolved_path: str) -> Dict[str, Any]:
    target = Path(resolved_path)
    if not target.exists():
        raise ExtemporeDataError(f"Extempore topics file not found: {target}")
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ExtemporeDataError(f"Invalid JSON in {target}: {exc}") from exc

    categories = payload.get("categories") if isinstance(payload, dict) else None
    topics = payload.get("topics") if isinstance(payload, dict) else None
    if not isinstance(categories, list) or len(categories) < 4:
        raise ExtemporeDataError("Extempore data file must define at least 4 categories.")
    if not isinstance(topics, list) or len(topics) < 40:
        raise ExtemporeDataError("Extempore data file must define at least 40 topics.")

    valid_cat_ids = {str(c.get("id") or "").strip() for c in categories if isinstance(c, dict)}
    seen_ids = set()
    for t in topics:
        if not isinstance(t, dict):
            raise ExtemporeDataError("Each topic entry must be a JSON object.")
        tid = str(t.get("id") or "").strip()
        if not tid or tid in seen_ids:
            raise ExtemporeDataError(f"Missing or duplicate topic id: {tid!r}")
        seen_ids.add(tid)
        for req in ("category", "category_label", "title"):
            if not str(t.get(req) or "").strip():
                raise ExtemporeDataError(f"Topic {tid!r} missing required field {req!r}")
        if t["category"] not in valid_cat_ids:
            raise ExtemporeDataError(f"Topic {tid!r} references unknown category {t['category']!r}")

    return payload


def load_extempore_topics(data_path: Optional[Path] = None) -> Dict[str, Any]:
    """Loads validated categories, timers, and 40+ extempore topics."""
    target = str((Path(data_path) if data_path else EXTEMPORE_TOPICS_PATH).resolve())
    return _cached_load_topics(target)


def get_topics_catalog_summary(
    category: Optional[str] = None, data_path: Optional[Path] = None
) -> Dict[str, Any]:
    """Returns category list with counts and optionally filtered topics."""
    payload = load_extempore_topics(data_path=data_path)
    all_topics = [dict(t) for t in payload["topics"]]
    counts = Counter(t["category"] for t in all_topics)
    clean_cat = (category or "").strip().lower()
    if clean_cat in ("", "all"):
        clean_cat = ""

    filtered = [
        t for t in all_topics if not clean_cat or t["category"].lower() == clean_cat
    ]
    return {
        "thinking_seconds": int(payload.get("thinking_seconds", THINKING_SECONDS)),
        "speaking_seconds": int(payload.get("speaking_seconds", SPEAKING_SECONDS)),
        "total_topics": len(all_topics),
        "categories": [
            {
                "id": c["id"],
                "label": c["label"],
                "count": counts.get(c["id"], 0),
            }
            for c in payload["categories"]
        ],
        "topics": filtered,
    }


def get_random_extempore_topic(
    *,
    category: Optional[str] = None,
    exclude_id: Optional[str] = None,
    student_id: Optional[str] = None,
    exclude_recent_sessions: Optional[int] = None,
    db_path: Optional[str] = None,
    data_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Picks an extempore topic optionally filtered by category and avoiding recent per-student repeats."""
    catalog = get_topics_catalog_summary(category=category, data_path=data_path)
    pool = catalog["topics"]
    if not pool:
        raise KeyError(f"No extempore topics found for category {category!r}.")
    if exclude_id and len(pool) > 1:
        narrowed = [t for t in pool if t["id"] != str(exclude_id).strip()]
        if narrowed:
            pool = narrowed
    if student_id:
        from utils.practice_question_history_service import select_non_repeating_questions

        return dict(
            select_non_repeating_questions(
                student_id=student_id,
                practice_scope="extempore",
                candidates=pool,
                count=1,
                exclude_recent_sessions=exclude_recent_sessions,
                db_path=db_path,
            )[0]
        )
    return dict(random.choice(pool))


def ensure_extempore_schema(conn: Optional[sqlite3.Connection] = None) -> None:
    """Ensures `extempore_attempts` table and index exist."""
    if conn is None:
        with get_connection() as managed_conn:
            ensure_extempore_schema(managed_conn)
        return

    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS extempore_attempts (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            topic_id TEXT NOT NULL,
            topic_title TEXT NOT NULL,
            category TEXT NOT NULL,
            input_mode TEXT NOT NULL DEFAULT 'typed',
            duration_seconds INTEGER NOT NULL DEFAULT 60,
            word_count INTEGER NOT NULL DEFAULT 0,
            words_per_minute REAL NOT NULL DEFAULT 0.0,
            filler_count INTEGER NOT NULL DEFAULT 0,
            structure_score INTEGER NOT NULL DEFAULT 0,
            overall_score INTEGER NOT NULL DEFAULT 0,
            transcript TEXT NOT NULL,
            feedback_json TEXT NOT NULL DEFAULT '{}',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_extempore_student_created "
        "ON extempore_attempts(student_id, created_at DESC)"
    )
    conn.commit()


def evaluate_extempore_attempt(
    *,
    student_id: str,
    topic_id: str,
    transcript: Any,
    duration_seconds: Any = SPEAKING_SECONDS,
    input_mode: str = "typed",
    data_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Evaluates a spoken or typed 1-minute extempore response on structure,
    filler words, and speaking pace (WPM), and records the attempt.
    """
    sid = str(student_id or "").strip() or "default_student"
    tid = str(topic_id or "").strip()
    if not tid:
        raise ValidationError("topic_id is required.")

    catalog = load_extempore_topics(data_path=data_path)
    topic = next((t for t in catalog["topics"] if t["id"] == tid), None)
    if not topic:
        raise KeyError(f"Extempore topic '{tid}' not found.")

    raw_text = "" if transcript is None else str(transcript).strip()
    if len(raw_text) > MAX_TRANSCRIPT_CHARS:
        raise ValidationError(
            f"Response exceeds maximum allowed length of {MAX_TRANSCRIPT_CHARS:,} characters.",
            {"transcript": f"Maximum {MAX_TRANSCRIPT_CHARS:,} characters."},
        )
    clean_text = HTML_TAGS_REGEX.sub("", raw_text).replace("<", "").replace(">", "")
    clean_text = re.sub(r"\s+", " ", clean_text).strip()
    if len(clean_text) < MIN_TRANSCRIPT_CHARS:
        raise ValidationError(
            f"Response must be at least {MIN_TRANSCRIPT_CHARS} characters to evaluate.",
            {"transcript": "Speak or type at least 2 sentences for useful feedback."},
        )

    try:
        dur = max(5, min(120, int(round(float(duration_seconds or SPEAKING_SECONDS)))))
    except (ValueError, TypeError):
        dur = SPEAKING_SECONDS

    mode = "speech" if str(input_mode or "").strip().lower() == "speech" else "typed"

    speech_metrics = analyze_speech_metrics(clean_text, duration_seconds=float(dur))
    word_count = int(speech_metrics.get("total_words") or len(clean_text.split()))
    wpm = float(speech_metrics.get("words_per_minute") or 0.0)
    filler_count = int(speech_metrics.get("filler_count") or 0)
    filler_words = dict(speech_metrics.get("filler_words") or {})

    # 1. Structure evaluation (Opening sentence + Signposted points + Closing summary)
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", clean_text) if s.strip()]
    signposts = _SIGNPOST_RE.findall(clean_text)
    has_closing = bool(_CLOSING_RE.search(clean_text))
    struct_score = 35
    if len(sentences) >= 2:
        struct_score += 20
    if len(sentences) >= 3:
        struct_score += 15
    if signposts:
        struct_score += min(20, len(signposts) * 10)
    if has_closing:
        struct_score += 10
    struct_score = max(25, min(98, struct_score))

    if struct_score >= 80:
        structure_fb = (
            f"Well-organized flow with clear signposting ({', '.join(dict.fromkeys(s.lower() for s in signposts)) or 'multi-step points'}) "
            "and a focused closing."
        )
    else:
        missing = []
        if not signposts:
            missing.append("transition signposts like 'Firstly', 'For example', or 'However'")
        if not has_closing:
            missing.append("a clear 1-sentence conclusion ('In conclusion...')")
        if len(sentences) < 3:
            missing.append("at least 3 distinct points supporting your stance")
        structure_fb = f"Strengthen 1-minute structure by adding {' and '.join(missing)}."

    # 2. Filler words evaluation
    if filler_count == 0:
        filler_score = 96
        filler_fb = "Zero filler words detected—concise and confident phrasing."
    else:
        filler_score = max(30, 94 - filler_count * 10)
        listed = ", ".join(f"'{k}' ({v}x)" for k, v in sorted(filler_words.items()))
        filler_fb = (
            f"Detected {filler_count} filler phrase(s): {listed}. Pause silently for half a second instead of filling gaps."
        )

    # 3. Pace evaluation (ideal spoken pace ~110-150 WPM over 60 seconds; adapt note for typed fallback)
    if mode == "speech":
        if 110 <= wpm <= 155:
            pace_score = 92
            pace_fb = f"Balanced speaking pace at {wpm:.0f} WPM (target 110-150 WPM for clear 1-minute delivery)."
        elif wpm < 110:
            pace_score = max(40, int(round((wpm / 110.0) * 85)))
            pace_fb = f"Pace was slightly slow at {wpm:.0f} WPM ({word_count} words in {dur}s). Aim for 110-150 words per minute."
        else:
            pace_score = max(45, 92 - int(round((wpm - 155) * 0.5)))
            pace_fb = f"Pace was slightly fast at {wpm:.0f} WPM ({word_count} words in {dur}s). Slow down slightly between key points."
    else:
        if 80 <= word_count <= 165:
            pace_score = 90
            pace_fb = f"Well-paced 1-minute script length ({word_count} words ≈ {wpm:.0f} WPM if spoken in {dur}s)."
        elif word_count < 80:
            pace_score = max(45, 45 + (word_count // 2))
            pace_fb = f"Short draft ({word_count} words ≈ {wpm:.0f} WPM over {dur}s). Expand slightly toward 100-140 words to fill 1 minute comfortably."
        else:
            pace_score = max(50, 90 - ((word_count - 165) // 4))
            pace_fb = f"Dense draft ({word_count} words ≈ {wpm:.0f} WPM over {dur}s). Trim to ~130 words so it fits cleanly within 60 seconds."

    overall_score = int(round((struct_score + filler_score + pace_score) / 3))
    feedback = {
        "structure": structure_fb,
        "filler_words": filler_fb,
        "pace": pace_fb,
        "filler_breakdown": filler_words,
        "pace_wpm": round(wpm, 1),
    }

    attempt_id = f"exta-{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        ensure_extempore_schema(conn)
        cursor = conn.cursor()
        cursor.execute(
            """
            INSERT INTO extempore_attempts (
                id, student_id, topic_id, topic_title, category, input_mode,
                duration_seconds, word_count, words_per_minute, filler_count,
                structure_score, overall_score, transcript, feedback_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                attempt_id,
                sid,
                topic["id"],
                topic["title"],
                topic["category_label"],
                mode,
                dur,
                word_count,
                round(wpm, 1),
                filler_count,
                struct_score,
                overall_score,
                clean_text,
                json.dumps(feedback),
                now,
            ),
        )
        conn.commit()

    return {
        "attempt_id": attempt_id,
        "topic_id": topic["id"],
        "topic_title": topic["title"],
        "category": topic["category_label"],
        "input_mode": mode,
        "duration_seconds": dur,
        "word_count": word_count,
        "words_per_minute": round(wpm, 1),
        "filler_count": filler_count,
        "filler_words": filler_words,
        "structure_score": struct_score,
        "filler_score": filler_score,
        "pace_score": pace_score,
        "overall_score": overall_score,
        "transcript": clean_text,
        "feedback": feedback,
        "created_at": now,
    }


def list_extempore_attempts(
    student_id: str,
    category: Optional[str] = None,
    limit: int = 30,
) -> List[Dict[str, Any]]:
    """Lists saved extempore practice attempts for the student, newest first."""
    sid = str(student_id or "").strip() or "default_student"
    safe_limit = max(1, min(100, int(limit or 30)))
    with get_connection() as conn:
        ensure_extempore_schema(conn)
        cursor = conn.cursor()
        if category and str(category).strip() and str(category).strip().lower() != "all":
            cursor.execute(
                """
                SELECT * FROM extempore_attempts
                WHERE student_id = ? AND LOWER(category) = LOWER(?)
                ORDER BY created_at DESC LIMIT ?
                """,
                (sid, str(category).strip(), safe_limit),
            )
        else:
            cursor.execute(
                """
                SELECT * FROM extempore_attempts
                WHERE student_id = ?
                ORDER BY created_at DESC LIMIT ?
                """,
                (sid, safe_limit),
            )
        results: List[Dict[str, Any]] = []
        for r in cursor.fetchall():
            rec = dict(r)
            try:
                fb = json.loads(rec.pop("feedback_json", "{}") or "{}")
            except Exception:
                fb = {}
            rec["attempt_id"] = rec.pop("id")
            rec["feedback"] = fb
            results.append(rec)
        return results
