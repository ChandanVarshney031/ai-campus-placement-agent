"""
Practice Question Exposure History & Non-Repeating Selection Service (#2943)
============================================================================
Tracks per-student practice question exposure across consecutive sessions so:
1. Questions asked in the last N sessions are excluded when enough alternatives exist.
2. When the available pool is too small, the least recently asked questions are chosen first.
3. Students can adjust their exclusion window N or reset their question history from settings.
"""

from __future__ import annotations

import logging
import random
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from db.connection import get_connection

logger = logging.getLogger(__name__)

DEFAULT_EXCLUDE_RECENT_SESSIONS = 3
MAX_EXCLUDE_RECENT_SESSIONS = 50


def _normalize_student_id(student_id: Optional[str]) -> str:
    cleaned = str(student_id or "").strip()
    return cleaned or "default_student"


def _normalize_scope(practice_scope: Optional[str]) -> str:
    cleaned = str(practice_scope or "").strip().lower()
    return cleaned or "general"


def ensure_practice_history_tables(conn: sqlite3.Connection) -> None:
    """Ensures per-student practice question exposure & preferences tables exist."""
    cursor = conn.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS practice_question_exposure_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT NOT NULL,
            practice_scope TEXT NOT NULL,
            session_seq INTEGER NOT NULL,
            session_id TEXT NOT NULL DEFAULT '',
            question_id TEXT NOT NULL,
            asked_at TEXT NOT NULL
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_pqh_student_scope_seq "
        "ON practice_question_exposure_history(student_id, practice_scope, session_seq DESC)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_pqh_student_scope_q "
        "ON practice_question_exposure_history(student_id, practice_scope, question_id, session_seq DESC)"
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS student_practice_preferences (
            student_id TEXT PRIMARY KEY,
            exclude_recent_sessions INTEGER NOT NULL DEFAULT 3,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


def _with_conn(
    conn: Optional[sqlite3.Connection] = None,
    db_path: Optional[str] = None,
):
    """Context helper yielding (connection, should_close)."""
    if conn is not None:
        ensure_practice_history_tables(conn)
        return conn, False
    managed = get_connection(db_path)
    managed.__enter__()
    try:
        managed.row_factory = sqlite3.Row
        ensure_practice_history_tables(managed)
        return managed, True
    except Exception:
        managed.__exit__(None, None, None)
        raise


def get_student_practice_exclude_window(
    student_id: str,
    default: int = DEFAULT_EXCLUDE_RECENT_SESSIONS,
    db_path: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> int:
    """Returns the student's configured N-session exclusion window (defaulting to N=3)."""
    sid = _normalize_student_id(student_id)
    fallback = max(0, min(MAX_EXCLUDE_RECENT_SESSIONS, int(default)))
    if conn is not None:
        ensure_practice_history_tables(conn)
        row = conn.execute(
            "SELECT exclude_recent_sessions FROM student_practice_preferences WHERE student_id = ?",
            (sid,),
        ).fetchone()
        if row is None:
            return fallback
        val = row[0] if not isinstance(row, sqlite3.Row) else row["exclude_recent_sessions"]
        return max(0, min(MAX_EXCLUDE_RECENT_SESSIONS, int(val)))

    with get_connection(db_path) as managed_conn:
        ensure_practice_history_tables(managed_conn)
        row = managed_conn.execute(
            "SELECT exclude_recent_sessions FROM student_practice_preferences WHERE student_id = ?",
            (sid,),
        ).fetchone()
        if row is None:
            return fallback
        return max(0, min(MAX_EXCLUDE_RECENT_SESSIONS, int(row["exclude_recent_sessions"])))


def set_student_practice_exclude_window(
    student_id: str,
    sessions_count: int,
    db_path: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> int:
    """Persists the student's preferred N-session non-repeat window (0..50)."""
    sid = _normalize_student_id(student_id)
    try:
        clean_n = int(sessions_count)
    except (TypeError, ValueError) as exc:
        raise ValueError("exclude_recent_sessions must be an integer.") from exc
    if clean_n < 0 or clean_n > MAX_EXCLUDE_RECENT_SESSIONS:
        raise ValueError(
            f"exclude_recent_sessions must be between 0 and {MAX_EXCLUDE_RECENT_SESSIONS}."
        )

    now_iso = datetime.now(timezone.utc).isoformat()
    if conn is not None:
        ensure_practice_history_tables(conn)
        conn.execute(
            """
            INSERT INTO student_practice_preferences (student_id, exclude_recent_sessions, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(student_id) DO UPDATE SET
                exclude_recent_sessions = excluded.exclude_recent_sessions,
                updated_at = excluded.updated_at
            """,
            (sid, clean_n, now_iso),
        )
        conn.commit()
        return clean_n

    with get_connection(db_path) as managed_conn:
        ensure_practice_history_tables(managed_conn)
        managed_conn.execute(
            """
            INSERT INTO student_practice_preferences (student_id, exclude_recent_sessions, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(student_id) DO UPDATE SET
                exclude_recent_sessions = excluded.exclude_recent_sessions,
                updated_at = excluded.updated_at
            """,
            (sid, clean_n, now_iso),
        )
        managed_conn.commit()
    return clean_n


def record_question_exposures(
    student_id: str,
    practice_scope: str,
    question_ids: Sequence[str],
    session_id: Optional[str] = None,
    db_path: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> int:
    """Records a practice session's asked question IDs for a student and returns its session_seq."""
    sid = _normalize_student_id(student_id)
    scope = _normalize_scope(practice_scope)
    clean_qids = [str(qid).strip() for qid in question_ids if str(qid or "").strip()]
    if not clean_qids:
        return 0

    sess_ref = str(session_id or f"psess_{uuid.uuid4().hex[:12]}")
    now_iso = datetime.now(timezone.utc).isoformat()

    def _insert(target_conn: sqlite3.Connection) -> int:
        ensure_practice_history_tables(target_conn)
        row = target_conn.execute(
            """
            SELECT COALESCE(MAX(session_seq), 0)
            FROM practice_question_exposure_history
            WHERE student_id = ? AND practice_scope = ?
            """,
            (sid, scope),
        ).fetchone()
        next_seq = int((row[0] if row else 0) or 0) + 1
        target_conn.executemany(
            """
            INSERT INTO practice_question_exposure_history
            (student_id, practice_scope, session_seq, session_id, question_id, asked_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [(sid, scope, next_seq, sess_ref, qid, now_iso) for qid in clean_qids],
        )
        target_conn.commit()
        return next_seq

    if conn is not None:
        return _insert(conn)

    with get_connection(db_path) as managed_conn:
        return _insert(managed_conn)


def _rank_candidates_with_history(
    candidates: Sequence[Dict[str, Any]],
    last_seen_map: Dict[str, Tuple[int, str, int]],
    latest_seq: int,
    exclude_n: int,
    id_key: str,
    rng: random.Random,
) -> List[Dict[str, Any]]:
    """
    Orders candidates strictly so:
      1. Never-asked questions come first (randomized).
      2. Questions asked before the last N sessions come next (oldest session first).
      3. Questions asked inside the last N sessions come last, strictly ordered
         oldest session_seq -> asked_at -> row id (least recently asked first).
    """
    cutoff_seq = max(1, latest_seq - exclude_n + 1) if (exclude_n > 0 and latest_seq > 0) else (latest_seq + 1)

    unseen: List[Dict[str, Any]] = []
    older_by_seq: Dict[int, List[Dict[str, Any]]] = {}
    recent_buckets: Dict[Tuple[int, str, int], List[Dict[str, Any]]] = {}

    for item in candidates:
        qid = str(item.get(id_key) or "").strip()
        seen_info = last_seen_map.get(qid)
        if seen_info is None:
            unseen.append(item)
            continue

        last_seq, last_asked_at, last_row_id = seen_info
        if last_seq < cutoff_seq:
            older_by_seq.setdefault(last_seq, []).append(item)
        else:
            recent_buckets.setdefault((last_seq, last_asked_at, last_row_id), []).append(item)

    rng.shuffle(unseen)
    ordered: List[Dict[str, Any]] = list(unseen)

    for seq_key in sorted(older_by_seq.keys()):
        bucket = list(older_by_seq[seq_key])
        rng.shuffle(bucket)
        ordered.extend(bucket)

    for rec_key in sorted(recent_buckets.keys()):
        bucket = list(recent_buckets[rec_key])
        rng.shuffle(bucket)
        ordered.extend(bucket)

    return ordered


def select_non_repeating_questions(
    student_id: str,
    practice_scope: str,
    candidates: Sequence[Dict[str, Any]],
    count: int = 1,
    exclude_recent_sessions: Optional[int] = None,
    id_key: str = "id",
    session_id: Optional[str] = None,
    record_selection: bool = True,
    rng: Optional[random.Random] = None,
    db_path: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """
    Selects up to `count` questions for `student_id` in `practice_scope`:
    - Excludes questions asked in the last N sessions whenever enough alternatives exist.
    - When the remaining unseen/older pool is too small, fills remaining slots using
      the least recently asked questions first.
    - Optionally records the selected questions as the newest session for `student_id`.
    """
    if count <= 0 or not candidates:
        return []

    deduped: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in candidates:
        qid = str(item.get(id_key) or "").strip()
        if not qid or qid in seen_ids:
            continue
        seen_ids.add(qid)
        deduped.append(item)

    if not deduped:
        return []

    target_k = min(len(deduped), int(count))
    sid = _normalize_student_id(student_id)
    scope = _normalize_scope(practice_scope)
    prng = rng or random.Random()

    def _run(active_conn: sqlite3.Connection) -> List[Dict[str, Any]]:
        ensure_practice_history_tables(active_conn)
        resolved_n = (
            max(0, min(MAX_EXCLUDE_RECENT_SESSIONS, int(exclude_recent_sessions)))
            if exclude_recent_sessions is not None
            else get_student_practice_exclude_window(sid, conn=active_conn)
        )

        max_row = active_conn.execute(
            """
            SELECT COALESCE(MAX(session_seq), 0)
            FROM practice_question_exposure_history
            WHERE student_id = ? AND practice_scope = ?
            """,
            (sid, scope),
        ).fetchone()
        latest_seq = int((max_row[0] if max_row else 0) or 0)

        rows = active_conn.execute(
            """
            SELECT question_id, MAX(session_seq) AS last_seq, MAX(asked_at) AS last_asked, MAX(id) AS last_id
            FROM practice_question_exposure_history
            WHERE student_id = ? AND practice_scope = ?
            GROUP BY question_id
            """,
            (sid, scope),
        ).fetchall()

        last_seen_map: Dict[str, Tuple[int, str, int]] = {}
        for r in rows:
            if isinstance(r, sqlite3.Row):
                last_seen_map[str(r["question_id"])] = (
                    int(r["last_seq"]),
                    str(r["last_asked"] or ""),
                    int(r["last_id"] or 0),
                )
            else:
                last_seen_map[str(r[0])] = (int(r[1]), str(r[2] or ""), int(r[3] or 0))

        ranked = _rank_candidates_with_history(
            candidates=deduped,
            last_seen_map=last_seen_map,
            latest_seq=latest_seq,
            exclude_n=resolved_n,
            id_key=id_key,
            rng=prng,
        )
        chosen = ranked[:target_k]

        if record_selection and chosen:
            record_question_exposures(
                student_id=sid,
                practice_scope=scope,
                question_ids=[str(q.get(id_key)) for q in chosen],
                session_id=session_id,
                conn=active_conn,
            )
        return chosen

    if conn is not None:
        return _run(conn)

    with get_connection(db_path) as managed_conn:
        return _run(managed_conn)


def get_student_practice_question_history_summary(
    student_id: str,
    db_path: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Returns per-student practice question exposure counts and configured N-session window."""
    sid = _normalize_student_id(student_id)

    def _query(active_conn: sqlite3.Connection) -> Dict[str, Any]:
        ensure_practice_history_tables(active_conn)
        exclude_n = get_student_practice_exclude_window(sid, conn=active_conn)
        agg = active_conn.execute(
            """
            SELECT COUNT(*) AS total_exposures,
                   COUNT(DISTINCT question_id) AS unique_questions,
                   COUNT(DISTINCT practice_scope || ':' || session_seq) AS total_sessions
            FROM practice_question_exposure_history
            WHERE student_id = ?
            """,
            (sid,),
        ).fetchone()

        scope_rows = active_conn.execute(
            """
            SELECT practice_scope,
                   COUNT(*) AS exposures,
                   COUNT(DISTINCT question_id) AS unique_questions,
                   COALESCE(MAX(session_seq), 0) AS sessions_count
            FROM practice_question_exposure_history
            WHERE student_id = ?
            GROUP BY practice_scope
            ORDER BY practice_scope ASC
            """,
            (sid,),
        ).fetchall()

        total_exposures = int(agg[0] if agg else 0)
        unique_questions = int(agg[1] if agg else 0)
        total_sessions = int(agg[2] if agg else 0)
        scopes = []
        for row in scope_rows:
            if isinstance(row, sqlite3.Row):
                scopes.append(
                    {
                        "scope": row["practice_scope"],
                        "exposures": int(row["exposures"]),
                        "unique_questions": int(row["unique_questions"]),
                        "sessions_count": int(row["sessions_count"]),
                    }
                )
            else:
                scopes.append(
                    {
                        "scope": row[0],
                        "exposures": int(row[1]),
                        "unique_questions": int(row[2]),
                        "sessions_count": int(row[3]),
                    }
                )

        return {
            "student_id": sid,
            "exclude_recent_sessions": exclude_n,
            "total_exposures": total_exposures,
            "unique_questions": unique_questions,
            "total_sessions": total_sessions,
            "scopes": scopes,
        }

    if conn is not None:
        return _query(conn)

    with get_connection(db_path) as managed_conn:
        return _query(managed_conn)


def reset_student_practice_question_history(
    student_id: str,
    practice_scope: Optional[str] = None,
    db_path: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Clears stored practice question exposure history for `student_id` (optionally scoped)."""
    sid = _normalize_student_id(student_id)
    clean_scope = _normalize_scope(practice_scope) if practice_scope else None

    def _clear(active_conn: sqlite3.Connection) -> Dict[str, Any]:
        ensure_practice_history_tables(active_conn)
        if clean_scope:
            cur = active_conn.execute(
                "DELETE FROM practice_question_exposure_history WHERE student_id = ? AND practice_scope = ?",
                (sid, clean_scope),
            )
        else:
            cur = active_conn.execute(
                "DELETE FROM practice_question_exposure_history WHERE student_id = ?",
                (sid,),
            )
        cleared_count = int(cur.rowcount or 0)
        active_conn.commit()
        summary = get_student_practice_question_history_summary(sid, conn=active_conn)
        return {
            "success": True,
            "student_id": sid,
            "cleared_scope": clean_scope or "all",
            "cleared_count": cleared_count,
            "summary": summary,
        }

    if conn is not None:
        return _clear(conn)

    with get_connection(db_path) as managed_conn:
        return _clear(managed_conn)
