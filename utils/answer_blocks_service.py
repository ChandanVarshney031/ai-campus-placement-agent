"""
Personal Reusable Portal Answer Blocks Service (#2444)
=====================================================
Lets students maintain a private library of named, copy-ready answer blocks
(About Me, Key Strengths, Projects Summary, Notice Period & Availability, and
custom blocks), pre-fills and regenerates standard blocks from resume/profile
data, and tracks the last-reviewed date for every block.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from typing import Any, Dict, List, Optional, Tuple

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.resume_section_parser import parse_resume_sections
from utils.utc_datetime import utc_now_iso

MAX_TITLE_LEN = 120
MAX_CONTENT_LEN = 5000

VALID_BLOCK_CATEGORIES: Tuple[str, ...] = (
    "about_me",
    "strengths",
    "projects",
    "notice_period",
    "experience",
    "skills",
    "education",
    "links",
    "general",
)

CATEGORY_LABELS: Dict[str, str] = {
    "about_me": "About Me",
    "strengths": "Strengths & Skills",
    "projects": "Projects",
    "notice_period": "Notice Period & Availability",
    "experience": "Experience",
    "skills": "Technical Skills",
    "education": "Education",
    "links": "Profile Links",
    "general": "General",
}

STANDARD_TEMPLATE_KEYS: Tuple[str, ...] = (
    "about_me",
    "strengths",
    "projects",
    "notice_period",
)

_TEMPLATE_ORDER: Dict[str, int] = {
    key: idx for idx, key in enumerate(STANDARD_TEMPLATE_KEYS)
}


class AnswerBlockError(Exception):
    """Raised when answer block validation or ownership checks fail."""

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
    ensure_answer_blocks_table(conn)
    return conn


def ensure_answer_blocks_table(conn: sqlite3.Connection) -> None:
    """Create the `student_answer_blocks` table and indexes if absent."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS student_answer_blocks (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            title TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'general',
            content TEXT NOT NULL,
            template_key TEXT NOT NULL DEFAULT '',
            is_prefilled INTEGER NOT NULL DEFAULT 0,
            last_reviewed_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_student_answer_blocks_owner
        ON student_answer_blocks(student_id, template_key, updated_at DESC)
        """
    )
    conn.commit()


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _clean_title(raw_title: Any) -> str:
    cleaned = re.sub(r"\s+", " ", str(raw_title or "").strip())
    if len(cleaned) < 2:
        raise AnswerBlockError("Block name must be at least 2 characters.")
    if len(cleaned) > MAX_TITLE_LEN:
        raise AnswerBlockError(f"Block name must be {MAX_TITLE_LEN} characters or fewer.")
    return cleaned


def _clean_content(raw_content: Any) -> str:
    text = str(raw_content or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise AnswerBlockError("Answer block content cannot be empty.")
    if len(text) > MAX_CONTENT_LEN:
        raise AnswerBlockError(f"Answer block content must be {MAX_CONTENT_LEN} characters or fewer.")
    return text


def _normalize_category(raw_category: Any, default: str = "general") -> str:
    if raw_category is None or str(raw_category).strip() == "":
        return default
    cleaned = str(raw_category).strip().lower().replace("-", "_").replace(" ", "_")
    if cleaned not in VALID_BLOCK_CATEGORIES:
        raise AnswerBlockError(
            "Category must be one of: " + ", ".join(VALID_BLOCK_CATEGORIES) + "."
        )
    return cleaned


def _decrypt_if_needed(text: Any) -> str:
    if not isinstance(text, str) or not text.strip():
        return ""
    try:
        from utils.resume_crypto import resume_crypto

        return resume_crypto.decrypt_text(text) or text
    except Exception:
        return text


def _row_to_block(row: sqlite3.Row) -> Dict[str, Any]:
    last_reviewed_at = str(row["last_reviewed_at"] or row["updated_at"] or "")
    last_reviewed_date = last_reviewed_at[:10] if len(last_reviewed_at) >= 10 else last_reviewed_at
    category = str(row["category"] or "general")
    template_key = str(row["template_key"] or "")
    return {
        "id": row["id"],
        "student_id": row["student_id"],
        "title": row["title"],
        "category": category,
        "category_label": CATEGORY_LABELS.get(category, category.replace("_", " ").title()),
        "content": row["content"],
        "template_key": template_key,
        "is_prefilled": bool(row["is_prefilled"]),
        "can_regenerate": bool(row["is_prefilled"]) or template_key in STANDARD_TEMPLATE_KEYS,
        "last_reviewed_at": last_reviewed_at,
        "last_reviewed_date": last_reviewed_date,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def load_student_resume_context(
    student_id: str,
    conn: Optional[sqlite3.Connection] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Load the latest resume analysis and profile details owned by `student_id`."""
    owner = str(student_id or "").strip()
    context: Dict[str, Any] = {
        "has_resume_data": False,
        "full_name": "",
        "department": "",
        "college": "",
        "grad_year": None,
        "target_role": "",
        "target_company": "",
        "skills": [],
        "strengths": [],
        "summary": "",
        "projects_text": "",
        "experience_text": "",
        "skills_text": "",
        "education_text": "",
        "resume_text": "",
        "source_analysis_id": "",
    }
    if not owner:
        return context

    owns_conn = conn is None
    db_conn = conn or _get_connection(db_path=db_path)
    try:
        if _table_exists(db_conn, "users"):
            user_row = db_conn.execute(
                "SELECT name FROM users WHERE id = ?",
                (owner,),
            ).fetchone()
            if user_row and user_row["name"]:
                context["full_name"] = str(user_row["name"]).strip()

        if _table_exists(db_conn, "student_profiles"):
            prof_row = db_conn.execute(
                "SELECT * FROM student_profiles WHERE student_id = ?",
                (owner,),
            ).fetchone()
            if prof_row:
                prof = dict(prof_row)
                if prof.get("full_name"):
                    context["full_name"] = str(prof["full_name"]).strip()
                if prof.get("department"):
                    context["department"] = str(prof["department"]).strip()
                if prof.get("college"):
                    context["college"] = str(prof["college"]).strip()
                if prof.get("grad_year"):
                    context["grad_year"] = prof["grad_year"]
                if prof.get("target_role"):
                    context["target_role"] = str(prof["target_role"]).strip()
                if prof.get("target_company"):
                    context["target_company"] = str(prof["target_company"]).strip()
                raw_skills = prof.get("skills_json")
                if raw_skills:
                    try:
                        parsed_skills = json.loads(raw_skills)
                        if isinstance(parsed_skills, list):
                            context["skills"] = [str(s).strip() for s in parsed_skills if str(s).strip()]
                    except Exception:
                        pass

        if _table_exists(db_conn, "analyses"):
            analysis_row = db_conn.execute(
                """
                SELECT * FROM analyses
                WHERE student_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (owner,),
            ).fetchone()
            if analysis_row:
                rec = dict(analysis_row)
                context["source_analysis_id"] = str(rec.get("id") or "")
                if rec.get("target_role") and not context["target_role"]:
                    context["target_role"] = str(rec["target_role"]).strip()
                if rec.get("company_name") and not context["target_company"]:
                    context["target_company"] = str(rec["company_name"]).strip()

                results: Dict[str, Any] = {}
                raw_results = rec.get("results_json")
                if isinstance(raw_results, str) and raw_results.strip():
                    try:
                        parsed = json.loads(raw_results)
                        if isinstance(parsed, dict):
                            results = parsed
                    except Exception:
                        results = {}
                elif isinstance(raw_results, dict):
                    results = raw_results

                raw_resume = (
                    _decrypt_if_needed(rec.get("resume_text"))
                    or _decrypt_if_needed(results.get("extracted_resume_text"))
                    or _decrypt_if_needed(results.get("resume_text"))
                ).strip()

                if results:
                    summary_cand = str(
                        results.get("summary")
                        or results.get("overall_recommendation")
                        or ""
                    ).strip()
                    if summary_cand:
                        context["summary"] = summary_cand
                        context["has_resume_data"] = True

                    strengths_raw = (
                        results.get("strengths")
                        or (
                            results.get("suggestions", {}).get("strengths")
                            if isinstance(results.get("suggestions"), dict)
                            else None
                        )
                        or []
                    )
                    if isinstance(strengths_raw, list):
                        clean_strengths = [str(item).strip() for item in strengths_raw if str(item).strip()]
                        if clean_strengths:
                            context["strengths"] = clean_strengths
                            context["has_resume_data"] = True

                    matched_skills = results.get("matched_skills") or results.get("skills") or []
                    if isinstance(matched_skills, list) and matched_skills:
                        seen = {s.lower() for s in context["skills"]}
                        for skill in matched_skills:
                            text = str(skill).strip()
                            if text and text.lower() not in seen:
                                seen.add(text.lower())
                                context["skills"].append(text)
                        context["has_resume_data"] = True

                if raw_resume:
                    context["resume_text"] = raw_resume
                    context["has_resume_data"] = True
                    parsed_sections = parse_resume_sections(raw_resume).get("sections") or {}
                    if parsed_sections.get("summary"):
                        context["summary"] = parsed_sections["summary"].strip()
                    if parsed_sections.get("projects"):
                        context["projects_text"] = parsed_sections["projects"].strip()
                    if parsed_sections.get("experience"):
                        context["experience_text"] = parsed_sections["experience"].strip()
                    if parsed_sections.get("skills"):
                        context["skills_text"] = parsed_sections["skills"].strip()
                    if parsed_sections.get("education"):
                        context["education_text"] = parsed_sections["education"].strip()

        return context
    finally:
        if owns_conn:
            db_conn.close()


def build_prefill_blocks_from_context(context: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Build deterministic, portal-ready starter answer blocks from resume & profile context."""
    ctx = context if isinstance(context, dict) else {}
    full_name = str(ctx.get("full_name") or "").strip()
    department = str(ctx.get("department") or "").strip()
    college = str(ctx.get("college") or "").strip()
    grad_year = ctx.get("grad_year")
    target_role = str(ctx.get("target_role") or "").strip()
    skills = [str(s).strip() for s in (ctx.get("skills") or []) if str(s).strip()]
    strengths = [str(s).strip() for s in (ctx.get("strengths") or []) if str(s).strip()]
    summary = str(ctx.get("summary") or "").strip()
    projects_text = str(ctx.get("projects_text") or "").strip()
    experience_text = str(ctx.get("experience_text") or "").strip()
    skills_text = str(ctx.get("skills_text") or "").strip()
    education_text = str(ctx.get("education_text") or "").strip()
    resume_text = str(ctx.get("resume_text") or "").strip()

    # 1. About Me
    if summary:
        about_parts = [summary]
        if skills and not any(sk.lower() in summary.lower() for sk in skills[:3]):
            about_parts.append("Core skills: " + ", ".join(skills[:6]) + ".")
        about_me_content = "\n".join(about_parts).strip()
    else:
        intro_bits: List[str] = []
        if full_name:
            intro_bits.append(f"I am {full_name}")
        else:
            intro_bits.append("I am a final-year student")
        edu_bits = [part for part in (department, college) if part]
        if edu_bits:
            intro_bits.append("studying " + " at ".join(edu_bits) if college and department else "from " + edu_bits[0])
        elif grad_year:
            intro_bits.append(f"(Class of {grad_year})")
        sentence_one = " ".join(intro_bits).strip()
        if target_role:
            sentence_one += f", targeting {target_role} roles."
        else:
            sentence_one += ", seeking software and campus placement opportunities."
        extra_sentences = [sentence_one]
        if skills:
            extra_sentences.append("My core technical toolkit includes " + ", ".join(skills[:6]) + ".")
        elif education_text:
            first_edu_line = education_text.splitlines()[0].strip()
            if first_edu_line:
                extra_sentences.append(f"Academic background: {first_edu_line}.")
        about_me_content = " ".join(extra_sentences).strip()

    # 2. Key Strengths
    strength_lines: List[str] = []
    if strengths:
        for item in strengths[:4]:
            strength_lines.append(f"- {item}")
    if skills_text:
        strength_lines.append("Technical Stack: " + re.sub(r"\s+", " ", skills_text)[:400])
    elif skills:
        strength_lines.append("Technical Stack: " + ", ".join(skills[:10]))
    if not strength_lines:
        strength_lines.append(
            "Problem-solving mindset, fast ramp-up on new codebases, and clear technical communication. "
            "Upload or analyze your resume to auto-populate your verified strengths here."
        )
    strengths_content = "\n".join(strength_lines).strip()

    # 3. Projects Summary
    if projects_text:
        projects_content = projects_text[:1800]
    elif experience_text:
        projects_content = experience_text[:1800]
    elif resume_text:
        projects_content = (
            "Highlight your top 2 resume projects with stack + measurable outcome:\n"
            + "\n".join(line.strip() for line in resume_text.splitlines()[:8] if line.strip())
        )[:1500]
    else:
        projects_content = (
            "Project 1: [Project Title] — Built with [Tech Stack] to solve [Problem]; "
            "achieved [Measurable Result].\n"
            "Upload or analyze a resume to pre-fill extracted project descriptions automatically."
        )

    # 4. Notice Period & Availability
    notice_match = re.search(
        r"([^\n.]{0,80}\b(?:notice period|immediate joiner|available from|joining availability)\b[^\n.]{0,120})",
        resume_text,
        re.IGNORECASE,
    )
    if notice_match:
        notice_content = notice_match.group(1).strip().rstrip(".") + "."
    elif grad_year:
        notice_content = (
            f"Immediate joiner upon Class of {grad_year} graduation (0-day notice period; "
            "available for full-time onboarding and pre-joining internships)."
        )
    else:
        notice_content = (
            "Immediate joiner / 0-day notice period (campus fresher available as per placement drive schedule)."
        )

    return [
        {
            "template_key": "about_me",
            "title": "About Me",
            "category": "about_me",
            "content": about_me_content[:MAX_CONTENT_LEN],
        },
        {
            "template_key": "strengths",
            "title": "Key Strengths",
            "category": "strengths",
            "content": strengths_content[:MAX_CONTENT_LEN],
        },
        {
            "template_key": "projects",
            "title": "Projects Summary",
            "category": "projects",
            "content": projects_content[:MAX_CONTENT_LEN],
        },
        {
            "template_key": "notice_period",
            "title": "Notice Period & Availability",
            "category": "notice_period",
            "content": notice_content[:MAX_CONTENT_LEN],
        },
    ]


def ensure_prefilled_blocks(
    student_id: str,
    *,
    overwrite: bool = False,
    resume_context: Optional[Dict[str, Any]] = None,
    conn: Optional[sqlite3.Connection] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Create missing starter answer blocks from resume/profile data for `student_id`.
    When `overwrite=True`, updates existing pre-filled blocks while preserving
    custom user-added blocks untouched.
    """
    owner = str(student_id or "").strip()
    if not owner:
        raise AnswerBlockError("Student identifier is required.", status_code=400)

    owns_conn = conn is None
    db_conn = conn or _get_connection(db_path=db_path)
    try:
        ensure_answer_blocks_table(db_conn)
        ctx = resume_context if isinstance(resume_context, dict) else load_student_resume_context(owner, conn=db_conn)
        generated = build_prefill_blocks_from_context(ctx)
        now_iso = utc_now_iso()

        existing_rows = db_conn.execute(
            "SELECT * FROM student_answer_blocks WHERE student_id = ?",
            (owner,),
        ).fetchall()
        by_template = {
            str(r["template_key"]): r
            for r in existing_rows
            if str(r["template_key"] or "").strip()
        }

        created_count = 0
        updated_count = 0
        for item in generated:
            tkey = item["template_key"]
            if tkey in by_template:
                if overwrite:
                    db_conn.execute(
                        """
                        UPDATE student_answer_blocks
                        SET content = ?, is_prefilled = 1, last_reviewed_at = ?, updated_at = ?
                        WHERE id = ? AND student_id = ?
                        """,
                        (item["content"], now_iso, now_iso, by_template[tkey]["id"], owner),
                    )
                    updated_count += 1
                continue

            block_id = f"ab_{uuid.uuid4().hex[:12]}"
            db_conn.execute(
                """
                INSERT INTO student_answer_blocks (
                    id, student_id, title, category, content, template_key,
                    is_prefilled, last_reviewed_at, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (
                    block_id,
                    owner,
                    item["title"],
                    item["category"],
                    item["content"],
                    tkey,
                    now_iso,
                    now_iso,
                    now_iso,
                ),
            )
            created_count += 1

        db_conn.commit()
        return {
            "has_resume_data": bool(ctx.get("has_resume_data")),
            "source_analysis_id": str(ctx.get("source_analysis_id") or ""),
            "created_count": created_count,
            "updated_count": updated_count,
        }
    finally:
        if owns_conn:
            db_conn.close()


def regenerate_answer_block(
    student_id: str,
    block_id: Optional[str] = None,
    *,
    resume_context: Optional[Dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Regenerate either a single owned block or all standard pre-filled blocks
    from the student's latest resume and profile data.
    """
    owner = str(student_id or "").strip()
    if not owner:
        raise AnswerBlockError("Student identifier is required.", status_code=400)

    conn = _get_connection(db_path=db_path)
    try:
        ctx = resume_context if isinstance(resume_context, dict) else load_student_resume_context(owner, conn=conn)
        generated_map = {b["template_key"]: b for b in build_prefill_blocks_from_context(ctx)}

        if block_id is None:
            meta = ensure_prefilled_blocks(
                owner,
                overwrite=True,
                resume_context=ctx,
                conn=conn,
            )
            blocks = list_answer_blocks(owner, auto_prefill=False, conn=conn)
            return {
                **meta,
                "blocks": blocks,
            }

        clean_id = str(block_id or "").strip()
        row = conn.execute(
            "SELECT * FROM student_answer_blocks WHERE id = ? AND student_id = ?",
            (clean_id, owner),
        ).fetchone()
        if not row:
            raise AnswerBlockError("Answer block not found.", status_code=404)

        tkey = str(row["template_key"] or row["category"] or "").strip()
        if tkey not in generated_map:
            raise AnswerBlockError(
                "Only pre-filled resume template blocks (About Me, Strengths, Projects, Notice Period) can be regenerated.",
                status_code=400,
            )

        now_iso = utc_now_iso()
        fresh = generated_map[tkey]
        conn.execute(
            """
            UPDATE student_answer_blocks
            SET content = ?, template_key = ?, is_prefilled = 1, last_reviewed_at = ?, updated_at = ?
            WHERE id = ? AND student_id = ?
            """,
            (fresh["content"], tkey, now_iso, now_iso, clean_id, owner),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM student_answer_blocks WHERE id = ? AND student_id = ?",
            (clean_id, owner),
        ).fetchone()
        return {
            "has_resume_data": bool(ctx.get("has_resume_data")),
            "source_analysis_id": str(ctx.get("source_analysis_id") or ""),
            "block": _row_to_block(updated),
        }
    finally:
        conn.close()


def list_answer_blocks(
    student_id: str,
    *,
    auto_prefill: bool = True,
    category: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return private answer blocks belonging solely to `student_id`."""
    owner = str(student_id or "").strip()
    if not owner:
        return []

    owns_conn = conn is None
    db_conn = conn or _get_connection(db_path=db_path)
    try:
        ensure_answer_blocks_table(db_conn)
        if auto_prefill:
            existing_count = db_conn.execute(
                "SELECT COUNT(*) FROM student_answer_blocks WHERE student_id = ?",
                (owner,),
            ).fetchone()[0]
            if existing_count == 0:
                ensure_prefilled_blocks(owner, overwrite=False, conn=db_conn)

        if category and str(category).strip().lower() not in ("", "all"):
            clean_cat = _normalize_category(category)
            rows = db_conn.execute(
                """
                SELECT * FROM student_answer_blocks
                WHERE student_id = ? AND category = ?
                ORDER BY is_prefilled DESC, updated_at DESC
                """,
                (owner, clean_cat),
            ).fetchall()
        else:
            rows = db_conn.execute(
                """
                SELECT * FROM student_answer_blocks
                WHERE student_id = ?
                ORDER BY is_prefilled DESC, updated_at DESC
                """,
                (owner,),
            ).fetchall()

        items = [_row_to_block(r) for r in rows]
        items.sort(
            key=lambda b: (
                0 if b["template_key"] in _TEMPLATE_ORDER else 1,
                _TEMPLATE_ORDER.get(b["template_key"], 99),
            )
        )
        return items
    finally:
        if owns_conn:
            db_conn.close()


def create_answer_block(
    student_id: str,
    payload: Dict[str, Any],
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a new private named answer block owned by `student_id`."""
    owner = str(student_id or "").strip()
    if not owner:
        raise AnswerBlockError("Student identifier is required.", status_code=400)
    if not isinstance(payload, dict):
        raise AnswerBlockError("Invalid answer block payload.")

    title = _clean_title(payload.get("title"))
    content = _clean_content(payload.get("content"))
    category = _normalize_category(payload.get("category"), default="general")

    block_id = f"ab_{uuid.uuid4().hex[:12]}"
    now_iso = utc_now_iso()

    conn = _get_connection(db_path=db_path)
    try:
        conn.execute(
            """
            INSERT INTO student_answer_blocks (
                id, student_id, title, category, content, template_key,
                is_prefilled, last_reviewed_at, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, '', 0, ?, ?, ?)
            """,
            (block_id, owner, title, category, content, now_iso, now_iso, now_iso),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM student_answer_blocks WHERE id = ? AND student_id = ?",
            (block_id, owner),
        ).fetchone()
    finally:
        conn.close()

    return _row_to_block(row)


def update_answer_block(
    student_id: str,
    block_id: str,
    payload: Dict[str, Any],
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Update an owned answer block and refresh its last-reviewed date."""
    owner = str(student_id or "").strip()
    if not owner:
        raise AnswerBlockError("Student identifier is required.", status_code=400)
    if not isinstance(payload, dict):
        raise AnswerBlockError("Invalid update payload.")

    clean_id = str(block_id or "").strip()
    conn = _get_connection(db_path=db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM student_answer_blocks WHERE id = ? AND student_id = ?",
            (clean_id, owner),
        ).fetchone()
        if not existing:
            raise AnswerBlockError("Answer block not found.", status_code=404)

        title = _clean_title(payload["title"]) if "title" in payload else existing["title"]
        content = _clean_content(payload["content"]) if "content" in payload else existing["content"]
        category = (
            _normalize_category(payload["category"], default=existing["category"])
            if "category" in payload
            else existing["category"]
        )
        now_iso = utc_now_iso()

        conn.execute(
            """
            UPDATE student_answer_blocks
            SET title = ?, category = ?, content = ?, last_reviewed_at = ?, updated_at = ?
            WHERE id = ? AND student_id = ?
            """,
            (title, category, content, now_iso, now_iso, clean_id, owner),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM student_answer_blocks WHERE id = ? AND student_id = ?",
            (clean_id, owner),
        ).fetchone()
    finally:
        conn.close()

    return _row_to_block(updated)


def mark_answer_block_reviewed(
    student_id: str,
    block_id: str,
    *,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Update the last-reviewed timestamp on an owned answer block."""
    owner = str(student_id or "").strip()
    if not owner:
        raise AnswerBlockError("Student identifier is required.", status_code=400)

    clean_id = str(block_id or "").strip()
    now_iso = utc_now_iso()
    conn = _get_connection(db_path=db_path)
    try:
        existing = conn.execute(
            "SELECT id FROM student_answer_blocks WHERE id = ? AND student_id = ?",
            (clean_id, owner),
        ).fetchone()
        if not existing:
            raise AnswerBlockError("Answer block not found.", status_code=404)

        conn.execute(
            """
            UPDATE student_answer_blocks
            SET last_reviewed_at = ?, updated_at = ?
            WHERE id = ? AND student_id = ?
            """,
            (now_iso, now_iso, clean_id, owner),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM student_answer_blocks WHERE id = ? AND student_id = ?",
            (clean_id, owner),
        ).fetchone()
    finally:
        conn.close()

    return _row_to_block(updated)


def delete_answer_block(
    student_id: str,
    block_id: str,
    *,
    db_path: Optional[str] = None,
) -> bool:
    """Delete an owned answer block. Fails with 404 for unknown or unowned blocks."""
    owner = str(student_id or "").strip()
    if not owner:
        raise AnswerBlockError("Student identifier is required.", status_code=400)

    clean_id = str(block_id or "").strip()
    conn = _get_connection(db_path=db_path)
    try:
        cursor = conn.execute(
            "DELETE FROM student_answer_blocks WHERE id = ? AND student_id = ?",
            (clean_id, owner),
        )
        conn.commit()
        if cursor.rowcount == 0:
            raise AnswerBlockError("Answer block not found.", status_code=404)
    finally:
        conn.close()

    return True
