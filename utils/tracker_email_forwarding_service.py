"""
Private Email Forwarding & Confirmed Application Drafts Service (#2379)
=====================================================================
Generates a private per-student forwarding email address, validates inbound
senders, safely ignores attachments, parses forwarded application/interview
emails into `(company, role, date, suggested_status)` drafts, immediately
discards the original email body without storing it, and requires explicit
student confirmation before writing to `job_applications`.
"""

from __future__ import annotations

import os
import re
import secrets
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import utc_now, utc_now_iso
from db.connection import open_sqlite_connection

DEFAULT_FORWARDING_DOMAIN = "inbound.campus-agent.local"
_EMAIL_EXTRACT_RE = re.compile(r"([A-Za-z0-9_.+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]+)")
_ISO_DATE_RE = re.compile(r"\b(20\d{2}-\d{2}-\d{2})\b")
_DMY_SLASH_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(20\d{2})\b")
_MONTH_NAME_RE = re.compile(
    r"\b(?:(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*,?\s+(20\d{2})|"
    r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\s+(\d{1,2}),?\s+(20\d{2}))\b",
    re.IGNORECASE,
)

_MONTH_MAP = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}


class EmailForwardingError(Exception):
    """Raised when forwarding configuration or confirmation payload fails validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _get_forwarding_domain() -> str:
    domain = (os.getenv("TRACKER_FORWARDING_DOMAIN", "") or "").strip().lower()
    return domain or DEFAULT_FORWARDING_DOMAIN


def _normalize_email(raw_email: Any) -> str:
    text = str(raw_email or "").strip()
    match = _EMAIL_EXTRACT_RE.search(text)
    if not match:
        return ""
    return match.group(1).lower()


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tracker_forwarding_profiles (
            student_id TEXT PRIMARY KEY,
            token TEXT NOT NULL UNIQUE,
            forwarding_address TEXT NOT NULL UNIQUE,
            allowed_senders_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    # Note: Schema intentionally contains NO email_body, raw_email, or attachments columns.
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tracker_email_drafts (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            detected_company TEXT NOT NULL,
            detected_role TEXT NOT NULL,
            detected_date TEXT NOT NULL,
            suggested_status TEXT NOT NULL DEFAULT 'Applied',
            sender_domain TEXT NOT NULL DEFAULT '',
            attachments_ignored_count INTEGER NOT NULL DEFAULT 0,
            draft_status TEXT NOT NULL DEFAULT 'pending',
            confirmed_app_id TEXT DEFAULT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_tracker_drafts_student ON tracker_email_drafts(student_id, draft_status, created_at DESC)"
    )
    return conn


def _loads_json_list(raw: Any) -> List[str]:
    import json

    try:
        parsed = json.loads(raw or "[]")
        return [str(x).lower() for x in parsed if str(x).strip()] if isinstance(parsed, list) else []
    except Exception:
        return []


def get_or_create_forwarding_profile(
    student_id: str,
    *,
    allowed_sender_email: Optional[str] = None,
    rotate: bool = False,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Returns (or generates) a student's private forwarding email address and
    registered sender allowlist.
    """
    import json

    owner = str(student_id or "").strip()
    if not owner:
        raise EmailForwardingError("Student identifier is required.", status_code=400)

    clean_sender = _normalize_email(allowed_sender_email) if allowed_sender_email else ""
    now_iso = utc_now_iso()
    domain = _get_forwarding_domain()

    conn = _get_db_connection(db_path=db_path)
    try:
        row = conn.execute(
            "SELECT * FROM tracker_forwarding_profiles WHERE student_id = ?",
            (owner,),
        ).fetchone()

        if not row or rotate:
            token = f"trk_{secrets.token_urlsafe(10).replace('-', '').replace('_', '').lower()}"
            address = f"{token}@{domain}"
            existing_senders = _loads_json_list(row["allowed_senders_json"]) if row else []
            if clean_sender and clean_sender not in existing_senders:
                existing_senders.append(clean_sender)
            created_at = row["created_at"] if row else now_iso

            conn.execute(
                """
                INSERT INTO tracker_forwarding_profiles (
                    student_id, token, forwarding_address, allowed_senders_json, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(student_id) DO UPDATE SET
                    token = excluded.token,
                    forwarding_address = excluded.forwarding_address,
                    allowed_senders_json = excluded.allowed_senders_json,
                    updated_at = excluded.updated_at
                """,
                (owner, token, address, json.dumps(existing_senders), created_at, now_iso),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM tracker_forwarding_profiles WHERE student_id = ?",
                (owner,),
            ).fetchone()
        elif clean_sender:
            senders = _loads_json_list(row["allowed_senders_json"])
            if clean_sender not in senders:
                senders.append(clean_sender)
                conn.execute(
                    "UPDATE tracker_forwarding_profiles SET allowed_senders_json = ?, updated_at = ? WHERE student_id = ?",
                    (json.dumps(senders), now_iso, owner),
                )
                conn.commit()
                row = conn.execute(
                    "SELECT * FROM tracker_forwarding_profiles WHERE student_id = ?",
                    (owner,),
                ).fetchone()
    finally:
        conn.close()

    return {
        "student_id": row["student_id"],
        "forwarding_address": row["forwarding_address"],
        "allowed_senders": _loads_json_list(row["allowed_senders_json"]),
        "created_at": row["created_at"],
    }


def add_allowed_forwarding_sender(
    *,
    student_id: str,
    sender_email: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Registers an authorized student email address permitted to forward emails."""
    clean = _normalize_email(sender_email)
    if not clean:
        raise EmailForwardingError("Enter a valid sender email address.")
    return get_or_create_forwarding_profile(
        student_id=student_id,
        allowed_sender_email=clean,
        db_path=db_path,
    )


def _extract_date_from_text(text: str) -> str:
    m_iso = _ISO_DATE_RE.search(text)
    if m_iso:
        try:
            return datetime.strptime(m_iso.group(1), "%Y-%m-%d").date().isoformat()
        except ValueError:
            pass

    m_name = _MONTH_NAME_RE.search(text)
    if m_name:
        if m_name.group(1):
            day, mon_str, year = int(m_name.group(1)), m_name.group(2).lower(), int(m_name.group(3))
        else:
            mon_str, day, year = m_name.group(4).lower(), int(m_name.group(5)), int(m_name.group(6))
        month = _MONTH_MAP.get(mon_str[:4], _MONTH_MAP.get(mon_str[:3], 1))
        try:
            return datetime(year, month, day).date().isoformat()
        except ValueError:
            pass

    m_dmy = _DMY_SLASH_RE.search(text)
    if m_dmy:
        day, month, year = int(m_dmy.group(1)), int(m_dmy.group(2)), int(m_dmy.group(3))
        try:
            return datetime(year, month, day).date().isoformat()
        except ValueError:
            pass

    return utc_now().date().isoformat()


def _infer_stage(combined_text: str) -> str:
    low = combined_text.lower()
    if any(k in low for k in ("offer letter", "pleased to offer", "selected for", "congratulations on your offer")):
        return "Selected"
    if any(k in low for k in ("unfortunately", "not moving forward", "regret to inform", "rejected")):
        return "Rejected"
    if any(k in low for k in ("interview", "schedule a call", "technical round", "hr round")):
        return "Interview"
    if any(k in low for k in ("online assessment", "coding test", "hackerrank", "codility", "oa link")):
        return "Assessment"
    return "Applied"


def parse_forwarded_email_metadata(subject: str, body: str) -> Dict[str, str]:
    """
    Extracts `(detected_company, detected_role, detected_date, suggested_status)`
    from forwarded email subject + text in memory only. Callers discard `body`.
    """
    subj = re.sub(r"^(?:fwd?|re)\s*:\s*", "", (subject or "").strip(), flags=re.IGNORECASE)
    combined = f"{subj}\n{body or ''}"

    company = ""
    company_patterns = [
        r"\bCompany\s*:\s*([A-Za-z0-9][A-Za-z0-9 &.\-]{1,50})",
        r"\b(?:applying to|application (?:at|with|to)|interview (?:at|with)|offer from|opportunity at)\s+([A-Z][A-Za-z0-9 &.\-]{1,45}?)(?=\s+(?:for|as|on|regarding|team|-|\|)|[.,\n]|$)",
        r"^([A-Z][A-Za-z0-9 &.\-]{1,40}?)\s*(?:[-|:]|\u2014)\s*",
    ]
    for pat in company_patterns:
        m = re.search(pat, combined, flags=re.IGNORECASE if "Company" in pat else 0)
        if m:
            cand = m.group(1).strip(" .,-|:")
            if 2 <= len(cand) <= 60:
                company = cand
                break
    if not company:
        company = "Unknown Company"

    role = ""
    role_patterns = [
        r"\b(?:Role|Position|Job Title)\s*:\s*([A-Za-z0-9][A-Za-z0-9 /+\-().]{2,60})",
        r"\bfor\s+(?:the\s+)?([A-Za-z0-9][A-Za-z0-9 /+\-().]{2,55}?)\s+(?:role|position|opening|internship|program)\b",
        r"\b((?:Software|Backend|Frontend|Full[\s-]?Stack|Data|ML|Cloud|SDE)\s*(?:Engineer(?:ing)?|Developer|Analyst|Intern)(?:\s*(?:I|1|II|2|Intern))?)\b",
    ]
    for pat in role_patterns:
        m = re.search(pat, combined, flags=re.IGNORECASE)
        if m:
            cand = re.sub(r"\s+", " ", m.group(1)).strip(" .,-|:")
            if 2 <= len(cand) <= 75:
                role = cand
                break
    if not role:
        role = "Software Engineer"

    detected_date = _extract_date_from_text(combined)
    suggested_status = _infer_stage(combined)

    return {
        "detected_company": company,
        "detected_role": role,
        "detected_date": detected_date,
        "suggested_status": suggested_status,
    }


def ingest_forwarded_email(
    *,
    to_address: str,
    from_address: str,
    subject: str = "",
    body: str = "",
    attachments: Optional[List[Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Processes an inbound forwarded email safely:
      1. Unknown recipient forwarding addresses and unknown senders are ignored safely.
      2. Attachments are ignored completely and never saved.
      3. Company, role, and date are parsed into a pending draft (`tracker_email_drafts`).
      4. The original email body is immediately discarded and NEVER stored in SQLite.
    """
    target_addr = _normalize_email(to_address)
    sender_addr = _normalize_email(from_address)
    ignored_attachments = len(attachments) if isinstance(attachments, list) else (1 if attachments else 0)

    if not target_addr or not sender_addr:
        return {
            "accepted": False,
            "ignored": True,
            "reason": "unknown_sender_or_address",
            "attachments_ignored_count": ignored_attachments,
        }

    conn = _get_db_connection(db_path=db_path)
    try:
        profile = conn.execute(
            "SELECT * FROM tracker_forwarding_profiles WHERE lower(forwarding_address) = ?",
            (target_addr,),
        ).fetchone()
        if not profile:
            return {
                "accepted": False,
                "ignored": True,
                "reason": "unknown_forwarding_address",
                "attachments_ignored_count": ignored_attachments,
            }

        allowed_senders = _loads_json_list(profile["allowed_senders_json"])
        if sender_addr not in allowed_senders:
            return {
                "accepted": False,
                "ignored": True,
                "reason": "unknown_sender",
                "attachments_ignored_count": ignored_attachments,
            }

        # Parse in-memory only; body variable is never inserted or returned
        parsed = parse_forwarded_email_metadata(subject=subject, body=body)
        sender_domain = sender_addr.split("@", 1)[1] if "@" in sender_addr else ""
        draft_id = f"drf_{uuid.uuid4().hex[:12]}"
        created_at = utc_now_iso()

        conn.execute(
            """
            INSERT INTO tracker_email_drafts (
                id, student_id, detected_company, detected_role, detected_date,
                suggested_status, sender_domain, attachments_ignored_count,
                draft_status, confirmed_app_id, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', NULL, ?)
            """,
            (
                draft_id,
                profile["student_id"],
                parsed["detected_company"],
                parsed["detected_role"],
                parsed["detected_date"],
                parsed["suggested_status"],
                sender_domain,
                ignored_attachments,
                created_at,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "accepted": True,
        "ignored": False,
        "saved_to_tracker": False,
        "body_discarded": True,
        "attachments_ignored_count": ignored_attachments,
        "draft": {
            "id": draft_id,
            "student_id": profile["student_id"],
            "detected_company": parsed["detected_company"],
            "detected_role": parsed["detected_role"],
            "detected_date": parsed["detected_date"],
            "suggested_status": parsed["suggested_status"],
            "sender_domain": sender_domain,
            "attachments_ignored_count": ignored_attachments,
            "draft_status": "pending",
            "created_at": created_at,
        },
    }


def list_tracker_drafts(
    student_id: str,
    *,
    status_filter: str = "pending",
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Lists pending (or all) email-parsed application drafts for `student_id`."""
    owner = str(student_id or "").strip()
    if not owner:
        return []

    conn = _get_db_connection(db_path=db_path)
    try:
        if status_filter == "all":
            rows = conn.execute(
                "SELECT * FROM tracker_email_drafts WHERE student_id = ? ORDER BY created_at DESC",
                (owner,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM tracker_email_drafts WHERE student_id = ? AND draft_status = ? ORDER BY created_at DESC",
                (owner, status_filter),
            ).fetchall()
    finally:
        conn.close()

    return [
        {
            "id": row["id"],
            "student_id": row["student_id"],
            "detected_company": row["detected_company"],
            "detected_role": row["detected_role"],
            "detected_date": row["detected_date"],
            "suggested_status": row["suggested_status"],
            "sender_domain": row["sender_domain"],
            "attachments_ignored_count": int(row["attachments_ignored_count"] or 0),
            "draft_status": row["draft_status"],
            "confirmed_app_id": row["confirmed_app_id"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def confirm_tracker_draft(
    *,
    student_id: str,
    draft_id: str,
    overrides: Optional[Dict[str, Any]] = None,
    save_fn: Optional[Callable[..., None]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Confirms a pending draft and writes it to `job_applications` only after
    explicit student confirmation.
    """
    owner = str(student_id or "").strip()
    if not owner:
        raise EmailForwardingError("Student identifier is required.")

    conn = _get_db_connection(db_path=db_path)
    try:
        row = conn.execute(
            "SELECT * FROM tracker_email_drafts WHERE id = ? AND student_id = ?",
            (str(draft_id).strip(), owner),
        ).fetchone()
        if not row:
            raise EmailForwardingError("Tracker draft not found or access denied.", status_code=404)
        if row["draft_status"] != "pending":
            raise EmailForwardingError("This draft has already been confirmed or discarded.", status_code=409)

        patch = overrides if isinstance(overrides, dict) else {}
        company = str(patch.get("company_name") or row["detected_company"]).strip()
        role = str(patch.get("role_title") or row["detected_role"]).strip()
        app_date = str(patch.get("application_date") or row["detected_date"]).strip()
        status = str(patch.get("status") or row["suggested_status"] or "Applied").strip()
        notes = str(patch.get("notes") or "").strip()

        if len(company) < 2 or len(role) < 2:
            raise EmailForwardingError("Confirmed company and role must each be at least 2 characters.")

        app_id = f"app_{uuid.uuid4().hex[:12]}"
        if save_fn is None:
            from utils.database import save_job_application

            save_fn = save_job_application

        save_fn(
            app_id=app_id,
            student_id=owner,
            company_name=company,
            role_title=role,
            status=status,
            application_date=app_date,
            notes=notes,
        )

        conn.execute(
            "UPDATE tracker_email_drafts SET draft_status = 'confirmed', confirmed_app_id = ? WHERE id = ? AND student_id = ?",
            (app_id, row["id"], owner),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "confirmed": True,
        "draft_id": draft_id,
        "application_id": app_id,
        "company_name": company,
        "role_title": role,
        "application_date": app_date,
        "status": status,
    }


def discard_tracker_draft(
    *,
    student_id: str,
    draft_id: str,
    db_path: Optional[str] = None,
) -> bool:
    """Deletes/discards a pending draft without saving anything to the tracker."""
    owner = str(student_id or "").strip()
    if not owner:
        return False

    conn = _get_db_connection(db_path=db_path)
    try:
        cur = conn.execute(
            "DELETE FROM tracker_email_drafts WHERE id = ? AND student_id = ?",
            (str(draft_id).strip(), owner),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()
