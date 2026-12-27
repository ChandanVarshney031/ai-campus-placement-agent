import os
import re
import sqlite3
import uuid
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from config import Config
from db.connection import open_sqlite_connection

PPT_STRUCTURED_BLOCKS: Dict[str, str] = {
    "team_product_focus": "Team & Product Focus",
    "compensation_bond_details": "Compensation, Stipend & Bond Details",
    "tech_stack_mentioned": "Tech Stack & Engineering Practices Mentioned",
    "smart_questions": "Smart Questions to Ask the Interviewer",
}


class PPTNotesStoreError(Exception):
    """Raised when PPT note validation or lookup fails."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def get_ppt_notes_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS company_ppt_notes (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            company_name TEXT NOT NULL,
            target_role TEXT NOT NULL,
            session_date TEXT NOT NULL,
            team_product_focus TEXT NOT NULL DEFAULT '',
            compensation_bond_details TEXT NOT NULL DEFAULT '',
            tech_stack_mentioned TEXT NOT NULL DEFAULT '',
            smart_questions TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_company_ppt_notes_user ON company_ppt_notes(user_id)"
    )
    return conn


def _validate_session_date(raw_date: str) -> str:
    cleaned = (raw_date or "").strip()
    if not cleaned:
        return datetime.now(timezone.utc).date().isoformat()
    try:
        return date.fromisoformat(cleaned[:10]).isoformat()
    except ValueError as exc:
        raise PPTNotesStoreError("Session date must be formatted as YYYY-MM-DD.") from exc


def _normalize_note_fields(payload: Dict[str, Any], require_company: bool = True) -> Dict[str, str]:
    if not isinstance(payload, dict):
        raise PPTNotesStoreError("Invalid PPT note payload.")

    company_name = str(payload.get("company_name") or "").strip()
    if require_company and not company_name:
        raise PPTNotesStoreError("Company name is required.")

    target_role = str(payload.get("target_role") or "Software Engineer").strip()
    session_date = _validate_session_date(str(payload.get("session_date") or ""))

    team_focus = str(payload.get("team_product_focus") or "").strip()[:3000]
    comp_bond = str(payload.get("compensation_bond_details") or "").strip()[:2000]
    tech_stack = str(payload.get("tech_stack_mentioned") or "").strip()[:2000]
    smart_qs = str(payload.get("smart_questions") or "").strip()[:3000]

    if not any((team_focus, comp_bond, tech_stack, smart_qs)):
        raise PPTNotesStoreError(
            "Please fill in at least one structured PPT note block "
            "(Team/Product Focus, Compensation/Bond Details, Tech Stack, or Smart Questions)."
        )

    return {
        "company_name": company_name[:120],
        "target_role": target_role[:120],
        "session_date": session_date,
        "team_product_focus": team_focus,
        "compensation_bond_details": comp_bond,
        "tech_stack_mentioned": tech_stack,
        "smart_questions": smart_qs,
    }


def _serialize_note_row(row: sqlite3.Row) -> Dict[str, Any]:
    item = dict(row)
    raw_tech = item.get("tech_stack_mentioned") or ""
    tech_tags = [
        t.strip()
        for t in re.split(r"[,;\n]+", raw_tech)
        if t.strip()
    ]
    item["tech_tags"] = tech_tags[:12]

    question_lines = [
        q.strip().lstrip("-•*0123456789.) ").strip()
        for q in (item.get("smart_questions") or "").splitlines()
        if q.strip()
    ]
    item["question_count"] = len(question_lines)
    return item


def create_ppt_note(
    user_id: str,
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    clean = _normalize_note_fields(payload, require_company=True)
    note_id = f"ppt-{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = get_ppt_notes_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO company_ppt_notes (
                id, user_id, company_name, target_role, session_date,
                team_product_focus, compensation_bond_details, tech_stack_mentioned,
                smart_questions, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                note_id,
                user_id,
                clean["company_name"],
                clean["target_role"],
                clean["session_date"],
                clean["team_product_focus"],
                clean["compensation_bond_details"],
                clean["tech_stack_mentioned"],
                clean["smart_questions"],
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM company_ppt_notes WHERE id = ? AND user_id = ?",
            (note_id, user_id),
        ).fetchone()
        return _serialize_note_row(row)
    finally:
        conn.close()


def list_ppt_notes(
    user_id: str,
    search_query: str = "",
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    conn = get_ppt_notes_db_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM company_ppt_notes
            WHERE user_id = ?
            ORDER BY session_date DESC, updated_at DESC
            """,
            (user_id,),
        ).fetchall()
        notes = [_serialize_note_row(r) for r in rows]
    finally:
        conn.close()

    q = (search_query or "").strip().lower()
    if not q:
        return notes

    filtered: List[Dict[str, Any]] = []
    for note in notes:
        haystack = " ".join(
            [
                note.get("company_name") or "",
                note.get("target_role") or "",
                note.get("team_product_focus") or "",
                note.get("compensation_bond_details") or "",
                note.get("tech_stack_mentioned") or "",
                note.get("smart_questions") or "",
            ]
        ).lower()
        if q in haystack:
            filtered.append(note)

    return filtered


def get_ppt_note_by_id(
    user_id: str,
    note_id: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    conn = get_ppt_notes_db_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM company_ppt_notes WHERE id = ? AND user_id = ?",
            (note_id, user_id),
        ).fetchone()
        if not row:
            raise PPTNotesStoreError("PPT note not found.", status_code=404)
        return _serialize_note_row(row)
    finally:
        conn.close()


def update_ppt_note(
    user_id: str,
    note_id: str,
    updates: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    if not isinstance(updates, dict):
        raise PPTNotesStoreError("Invalid update payload.")

    conn = get_ppt_notes_db_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM company_ppt_notes WHERE id = ? AND user_id = ?",
            (note_id, user_id),
        ).fetchone()
        if not existing:
            raise PPTNotesStoreError("PPT note not found.", status_code=404)

        merged_payload = {
            "company_name": updates.get("company_name", existing["company_name"]),
            "target_role": updates.get("target_role", existing["target_role"]),
            "session_date": updates.get("session_date", existing["session_date"]),
            "team_product_focus": updates.get(
                "team_product_focus", existing["team_product_focus"]
            ),
            "compensation_bond_details": updates.get(
                "compensation_bond_details", existing["compensation_bond_details"]
            ),
            "tech_stack_mentioned": updates.get(
                "tech_stack_mentioned", existing["tech_stack_mentioned"]
            ),
            "smart_questions": updates.get("smart_questions", existing["smart_questions"]),
        }
        clean = _normalize_note_fields(merged_payload, require_company=True)
        now_iso = datetime.now(timezone.utc).isoformat()

        conn.execute(
            """
            UPDATE company_ppt_notes
            SET company_name = ?, target_role = ?, session_date = ?,
                team_product_focus = ?, compensation_bond_details = ?,
                tech_stack_mentioned = ?, smart_questions = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                clean["company_name"],
                clean["target_role"],
                clean["session_date"],
                clean["team_product_focus"],
                clean["compensation_bond_details"],
                clean["tech_stack_mentioned"],
                clean["smart_questions"],
                now_iso,
                note_id,
                user_id,
            ),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM company_ppt_notes WHERE id = ? AND user_id = ?",
            (note_id, user_id),
        ).fetchone()
        return _serialize_note_row(updated)
    finally:
        conn.close()


def delete_ppt_note(
    user_id: str,
    note_id: str,
    db_path: Optional[str] = None,
) -> bool:
    conn = get_ppt_notes_db_connection(db_path)
    try:
        cursor = conn.execute(
            "DELETE FROM company_ppt_notes WHERE id = ? AND user_id = ?",
            (note_id, user_id),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def render_ppt_notes_markdown(
    notes: List[Dict[str, Any]],
    single_company_title: Optional[str] = None,
) -> str:
    """
    Exports one or more structured Pre-Placement Talk notes into clean
    GitHub Flavored Markdown (`.md`) ready for interview-day revision.
    """
    heading = (
        f"# Pre-Placement Talk (PPT) Notes — {single_company_title}"
        if single_company_title
        else "# Pre-Placement Talk (PPT) & Recruiter Q&A Notebook"
    )
    lines: List[str] = [
        heading,
        "",
        f"- **Exported At:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- **Total Companies:** {len(notes)}",
        "",
    ]

    if not notes:
        lines.append("_No Pre-Placement Talk notes recorded yet._")
        lines.append("")
        return "\n".join(lines)

    for note in notes:
        lines.extend(
            [
                "---",
                "",
                f"## {note['company_name']} — {note['target_role']}",
                f"- **PPT Session Date:** {note['session_date']}",
                "",
            ]
        )

        for field_key, block_label in PPT_STRUCTURED_BLOCKS.items():
            content = (note.get(field_key) or "").strip()
            lines.append(f"### {block_label}")
            lines.append(content if content else "_Not recorded._")
            lines.append("")

    return "\n".join(lines)
