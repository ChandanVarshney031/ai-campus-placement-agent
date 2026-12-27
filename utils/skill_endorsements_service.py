"""
Peer & Teacher Skill Endorsements Service (#2372)
=================================================
Enables students to generate revocable invite links so teachers, mentors, or
classmates (without requiring an account) can endorse specific skills observed
in real projects, strictly separate from quiz-based skill verification.

Rules enforced:
- Endorsers need no account, but must provide a non-empty name & relationship.
- Invite links work at most once per endorser per skill and can be revoked anytime.
- Submitted endorsements remain pending and invisible until student approval.
- Students can approve, hide/unhide, or permanently remove endorsements.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
from typing import Any, Dict, List, Optional
import uuid

from config import Config
from utils.utc_datetime import utc_now_iso
from db.connection import open_sqlite_connection

ALLOWED_RELATIONSHIPS = (
    "Teacher / Professor",
    "Project Mentor",
    "Classmate / Peer",
    "Hackathon / Project Teammate",
    "Internship Supervisor",
)

VERIFICATION_SOURCE = "peer_teacher_endorsement"


class SkillEndorsementError(Exception):
    """Domain error for skill endorsement links and moderation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _open_conn(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    ensure_endorsement_tables(conn)
    return conn


def ensure_endorsement_tables(conn: sqlite3.Connection) -> None:
    """Create invite link and endorsement storage tables with cascading FKs."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS skill_endorsement_links (
            id TEXT PRIMARY KEY,
            token TEXT NOT NULL UNIQUE,
            student_id TEXT NOT NULL,
            student_display_name TEXT NOT NULL DEFAULT '',
            target_skills_json TEXT NOT NULL,
            relationship_hint TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            revoked_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS skill_endorsements (
            id TEXT PRIMARY KEY,
            link_id TEXT NOT NULL REFERENCES skill_endorsement_links(id) ON DELETE CASCADE,
            student_id TEXT NOT NULL,
            skill_name TEXT NOT NULL,
            skill_norm TEXT NOT NULL,
            endorser_name TEXT NOT NULL,
            endorser_key TEXT NOT NULL,
            relationship TEXT NOT NULL,
            comment TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            verification_source TEXT NOT NULL DEFAULT 'peer_teacher_endorsement',
            created_at TEXT NOT NULL,
            approved_at TEXT,
            updated_at TEXT NOT NULL,
            UNIQUE(link_id, endorser_key, skill_norm)
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_endorsement_links_student "
        "ON skill_endorsement_links(student_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_endorsements_student_status "
        "ON skill_endorsements(student_id, status)"
    )
    conn.commit()


def _normalize_skills_list(raw_skills: Any) -> List[str]:
    if isinstance(raw_skills, str):
        parts = [part.strip() for part in raw_skills.split(",")]
    elif isinstance(raw_skills, list):
        parts = [str(part).strip() for part in raw_skills]
    else:
        parts = []

    seen = set()
    cleaned: List[str] = []
    for item in parts:
        compact = " ".join(item.split())[:60]
        if compact and compact.lower() not in seen:
            seen.add(compact.lower())
            cleaned.append(compact)
    return cleaned[:15]


def _normalize_key(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def create_endorsement_invite_link(
    student_id: str,
    target_skills: Any,
    *,
    student_display_name: str = "",
    relationship_hint: str = "",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a revocable invite link for teachers or peers to endorse specific skills."""
    skills = _normalize_skills_list(target_skills)
    if not skills:
        raise SkillEndorsementError(
            "Select or enter at least one skill to request endorsements for.",
            status_code=400,
        )

    link_id = f"endlink-{uuid.uuid4().hex[:12]}"
    token = secrets.token_urlsafe(24)
    now_iso = utc_now_iso()
    clean_student = " ".join(str(student_display_name or "").split())[:100]
    clean_hint = " ".join(str(relationship_hint or "").split())[:80]

    conn = _open_conn(db_path)
    try:
        conn.execute(
            """
            INSERT INTO skill_endorsement_links (
                id, token, student_id, student_display_name, target_skills_json,
                relationship_hint, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'active', ?)
            """,
            (
                link_id,
                token,
                student_id,
                clean_student,
                json.dumps(skills),
                clean_hint,
                now_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "id": link_id,
        "token": token,
        "student_id": student_id,
        "student_display_name": clean_student,
        "target_skills": skills,
        "relationship_hint": clean_hint,
        "endorse_path": f"/endorse/{token}",
        "status": "active",
        "created_at": now_iso,
        "revoked_at": None,
    }


def get_endorsement_link_by_token(
    token: str,
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Resolve an invite link token cleanly; raises 404/410 when missing or revoked."""
    clean_token = (token or "").strip()
    if not clean_token:
        raise SkillEndorsementError("Invalid endorsement link.", status_code=404)

    conn = _open_conn(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM skill_endorsement_links WHERE token = ?",
            (clean_token,),
        ).fetchone()
    finally:
        conn.close()

    if not row:
        raise SkillEndorsementError("Endorsement invite link not found.", status_code=404)
    if row["status"] != "active":
        raise SkillEndorsementError(
            "This endorsement invite link has been revoked by the student.",
            status_code=410,
        )

    return {
        "id": row["id"],
        "token": row["token"],
        "student_id": row["student_id"],
        "student_display_name": row["student_display_name"] or "Student",
        "target_skills": json.loads(row["target_skills_json"] or "[]"),
        "relationship_hint": row["relationship_hint"],
        "status": row["status"],
        "created_at": row["created_at"],
        "allowed_relationships": list(ALLOWED_RELATIONSHIPS),
    }


def revoke_endorsement_link(
    student_id: str,
    link_id: str,
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Immediately revoke an endorsement invite link so no further submissions succeed."""
    clean_id = (link_id or "").strip()
    now_iso = utc_now_iso()
    conn = _open_conn(db_path)
    try:
        cur = conn.execute(
            """
            UPDATE skill_endorsement_links
            SET status = 'revoked', revoked_at = ?
            WHERE id = ? AND student_id = ?
            """,
            (now_iso, clean_id, student_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise SkillEndorsementError("Endorsement invite link not found.", status_code=404)
    finally:
        conn.close()

    return {"id": clean_id, "status": "revoked", "revoked_at": now_iso}


def submit_endorsement_by_token(
    token: str,
    *,
    skill_name: str,
    endorser_name: str,
    relationship: str,
    comment: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Record a pending endorsement from a guest teacher or classmate (no login needed)."""
    link = get_endorsement_link_by_token(token, db_path=db_path)

    clean_name = " ".join(str(endorser_name or "").split())[:100]
    if len(clean_name) < 2:
        raise SkillEndorsementError(
            "Your name is required to submit an endorsement.",
            status_code=400,
        )

    clean_rel = " ".join(str(relationship or "").split())[:80]
    if clean_rel not in ALLOWED_RELATIONSHIPS:
        clean_rel = clean_rel or "Classmate / Peer"

    clean_skill_raw = " ".join(str(skill_name or "").split())[:60]
    allowed_map = {s.lower(): s for s in link["target_skills"]}
    if not clean_skill_raw or clean_skill_raw.lower() not in allowed_map:
        raise SkillEndorsementError(
            "Please select one of the skills listed in this invite link.",
            status_code=400,
        )
    canonical_skill = allowed_map[clean_skill_raw.lower()]
    skill_norm = canonical_skill.lower()

    clean_comment = " ".join(str(comment or "").split())[:400]
    if len(clean_comment) < 5:
        raise SkillEndorsementError(
            "Please include a short comment describing where you saw this skill in action.",
            status_code=400,
        )

    endorser_key = _normalize_key(clean_name)
    now_iso = utc_now_iso()
    endorsement_id = f"end-{uuid.uuid4().hex[:12]}"

    conn = _open_conn(db_path)
    try:
        dup = conn.execute(
            """
            SELECT id FROM skill_endorsements
            WHERE link_id = ? AND endorser_key = ? AND skill_norm = ?
            """,
            (link["id"], endorser_key, skill_norm),
        ).fetchone()
        if dup:
            raise SkillEndorsementError(
                f"{clean_name} has already endorsed '{canonical_skill}' using this link.",
                status_code=409,
            )

        conn.execute(
            """
            INSERT INTO skill_endorsements (
                id, link_id, student_id, skill_name, skill_norm,
                endorser_name, endorser_key, relationship, comment,
                status, verification_source, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)
            """,
            (
                endorsement_id,
                link["id"],
                link["student_id"],
                canonical_skill,
                skill_norm,
                clean_name,
                endorser_key,
                clean_rel,
                clean_comment,
                VERIFICATION_SOURCE,
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise SkillEndorsementError(
            f"{clean_name} has already endorsed '{canonical_skill}' using this link.",
            status_code=409,
        ) from exc
    finally:
        conn.close()

    return {
        "id": endorsement_id,
        "student_id": link["student_id"],
        "skill_name": canonical_skill,
        "endorser_name": clean_name,
        "relationship": clean_rel,
        "comment": clean_comment,
        "status": "pending",
        "visible_publicly": False,
        "verification_source": VERIFICATION_SOURCE,
        "separate_from_quiz": True,
        "created_at": now_iso,
    }


def _row_to_endorsement(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "link_id": row["link_id"],
        "student_id": row["student_id"],
        "skill_name": row["skill_name"],
        "endorser_name": row["endorser_name"],
        "relationship": row["relationship"],
        "comment": row["comment"],
        "status": row["status"],
        "verification_source": row["verification_source"],
        "is_quiz_verified": False,
        "separate_from_quiz": True,
        "created_at": row["created_at"],
        "approved_at": row["approved_at"],
    }


def approve_endorsement(
    student_id: str,
    endorsement_id: str,
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Approve a pending (or re-show a hidden) endorsement so it displays on profile/analysis."""
    clean_id = (endorsement_id or "").strip()
    now_iso = utc_now_iso()
    conn = _open_conn(db_path)
    try:
        cur = conn.execute(
            """
            UPDATE skill_endorsements
            SET status = 'approved',
                approved_at = COALESCE(approved_at, ?),
                updated_at = ?
            WHERE id = ? AND student_id = ?
            """,
            (now_iso, now_iso, clean_id, student_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise SkillEndorsementError("Endorsement not found.", status_code=404)
        row = conn.execute(
            "SELECT * FROM skill_endorsements WHERE id = ? AND student_id = ?",
            (clean_id, student_id),
        ).fetchone()
        return _row_to_endorsement(row)
    finally:
        conn.close()


def hide_endorsement(
    student_id: str,
    endorsement_id: str,
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Hide an approved endorsement from profile and resume analysis without deleting it."""
    clean_id = (endorsement_id or "").strip()
    now_iso = utc_now_iso()
    conn = _open_conn(db_path)
    try:
        cur = conn.execute(
            """
            UPDATE skill_endorsements
            SET status = 'hidden', updated_at = ?
            WHERE id = ? AND student_id = ?
            """,
            (now_iso, clean_id, student_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise SkillEndorsementError("Endorsement not found.", status_code=404)
        row = conn.execute(
            "SELECT * FROM skill_endorsements WHERE id = ? AND student_id = ?",
            (clean_id, student_id),
        ).fetchone()
        return _row_to_endorsement(row)
    finally:
        conn.close()


def remove_endorsement(
    student_id: str,
    endorsement_id: str,
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Permanently delete an endorsement owned by the student."""
    clean_id = (endorsement_id or "").strip()
    conn = _open_conn(db_path)
    try:
        cur = conn.execute(
            "DELETE FROM skill_endorsements WHERE id = ? AND student_id = ?",
            (clean_id, student_id),
        )
        conn.commit()
        if cur.rowcount == 0:
            raise SkillEndorsementError("Endorsement not found.", status_code=404)
    finally:
        conn.close()

    return {"id": clean_id, "removed": True}


def get_visible_endorsements(
    student_id: str,
    *,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return ONLY student-approved, unhidden endorsements (never pending or hidden)."""
    if not student_id:
        return []
    conn = _open_conn(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM skill_endorsements
            WHERE student_id = ? AND status = 'approved'
            ORDER BY approved_at DESC, created_at DESC
            """,
            (student_id,),
        ).fetchall()
        return [_row_to_endorsement(r) for r in rows]
    finally:
        conn.close()


def get_student_endorsement_dashboard(
    student_id: str,
    *,
    base_url: str = "",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Return invite links and moderated endorsement lists (pending, approved, hidden)."""
    conn = _open_conn(db_path)
    try:
        link_rows = conn.execute(
            """
            SELECT * FROM skill_endorsement_links
            WHERE student_id = ?
            ORDER BY created_at DESC
            """,
            (student_id,),
        ).fetchall()
        end_rows = conn.execute(
            """
            SELECT * FROM skill_endorsements
            WHERE student_id = ?
            ORDER BY created_at DESC
            """,
            (student_id,),
        ).fetchall()
    finally:
        conn.close()

    prefix = base_url.rstrip("/")
    links = []
    for lr in link_rows:
        path = f"/endorse/{lr['token']}"
        links.append(
            {
                "id": lr["id"],
                "token": lr["token"],
                "target_skills": json.loads(lr["target_skills_json"] or "[]"),
                "relationship_hint": lr["relationship_hint"],
                "status": lr["status"],
                "endorse_path": path,
                "endorse_url": f"{prefix}{path}" if prefix else path,
                "created_at": lr["created_at"],
                "revoked_at": lr["revoked_at"],
            }
        )

    pending: List[Dict[str, Any]] = []
    approved: List[Dict[str, Any]] = []
    hidden: List[Dict[str, Any]] = []
    for er in end_rows:
        item = _row_to_endorsement(er)
        if item["status"] == "approved":
            approved.append(item)
        elif item["status"] == "hidden":
            hidden.append(item)
        else:
            pending.append(item)

    return {
        "links": links,
        "approved": approved,
        "pending": pending,
        "hidden": hidden,
        "visible_count": len(approved),
        "allowed_relationships": list(ALLOWED_RELATIONSHIPS),
        "verification_source": VERIFICATION_SOURCE,
        "separate_from_quiz": True,
    }
