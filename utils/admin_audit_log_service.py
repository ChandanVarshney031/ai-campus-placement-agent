from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
import io
import json
import logging
import os
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple
import uuid

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import utc_now_iso

logger = logging.getLogger(__name__)

_SECRET_KEY_KEYWORDS = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "auth",
    "credential",
    "private_key",
    "cookie",
    "session_id",
    "csrf",
    "otp",
    "pin",
    "smtp_pass",
)

_RESUME_OR_BODY_KEY_KEYWORDS = (
    "resume_text",
    "resume_content",
    "raw_resume",
    "cv_text",
    "cv_content",
    "extracted_text",
    "resume_body",
    "pdf_text",
    "docx_text",
    "cover_letter",
    "email_body",
    "raw_text",
    "file_content",
)

_SECRET_VALUE_PATTERNS: List[re.Pattern[str]] = [
    re.compile(r"AIza[0-9A-Za-z_\-]{16,}"),
    re.compile(r"sk-[0-9A-Za-z_\-]{16,}"),
    re.compile(r"gh[pousr]_[0-9A-Za-z]{20,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{12,}", re.IGNORECASE),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*"),
]

_RESUME_TEXT_HEURISTIC = re.compile(
    r"\b(?:work\s+experience|education|curriculum\s+vitae|technical\s+skills|summary\s+of\s+qualifications)\b",
    re.IGNORECASE,
)


class AdminAuditError(Exception):
    """Raised when admin audit query or export parameters are invalid."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _is_secret_key(key_name: str) -> bool:
    low = (key_name or "").strip().lower()
    return any(kw in low for kw in _SECRET_KEY_KEYWORDS)


def _is_resume_key(key_name: str) -> bool:
    low = (key_name or "").strip().lower()
    return any(kw in low for kw in _RESUME_OR_BODY_KEY_KEYWORDS) or low == "resume"


def sanitize_audit_text(value: str, *, key_name: str = "", max_len: int = 240) -> str:
    """Redact secret patterns and resume/content text before saving to audit storage."""
    if key_name and _is_secret_key(key_name):
        return "[REDACTED_SECRET]"
    if key_name and _is_resume_key(key_name):
        return "[REDACTED_RESUME_CONTENT]"

    text = str(value or "")
    for pat in _SECRET_VALUE_PATTERNS:
        text = pat.sub("[REDACTED_SECRET]", text)

    if "\n" in text and len(_RESUME_TEXT_HEURISTIC.findall(text)) >= 2:
        return "[REDACTED_RESUME_CONTENT]"
    if len(text) > 120 and _RESUME_TEXT_HEURISTIC.search(text) and "\n" in text:
        return "[REDACTED_RESUME_CONTENT]"

    cleaned = " ".join(text.split())
    if len(cleaned) > max_len:
        return cleaned[:max_len] + "..."
    return cleaned


def sanitize_audit_metadata(
    raw: Any,
    *,
    key_name: str = "",
    _depth: int = 0,
) -> Any:
    """Recursively strip secrets and resume content from audit event metadata."""
    if _depth > 5:
        return "[TRUNCATED]"

    if key_name and _is_secret_key(key_name):
        return "[REDACTED_SECRET]"
    if key_name and _is_resume_key(key_name):
        return "[REDACTED_RESUME_CONTENT]"

    if raw is None or isinstance(raw, (bool, int, float)):
        return raw

    if isinstance(raw, dict):
        sanitized: Dict[str, Any] = {}
        for k, v in raw.items():
            k_str = str(k)
            sanitized[k_str] = sanitize_audit_metadata(v, key_name=k_str, _depth=_depth + 1)
        return sanitized

    if isinstance(raw, (list, tuple, set)):
        return [
            sanitize_audit_metadata(item, key_name=key_name, _depth=_depth + 1)
            for item in list(raw)[:25]
        ]

    return sanitize_audit_text(str(raw), key_name=key_name)


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    resolved = db_path or Config.DATABASE_PATH
    parent = os.path.dirname(resolved)
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(resolved)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS admin_audit_events (
            id TEXT PRIMARY KEY,
            actor_id TEXT NOT NULL,
            action TEXT NOT NULL,
            record_type TEXT NOT NULL,
            record_id TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            metadata_json TEXT NOT NULL DEFAULT '{}',
            ip_address TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_aae_created ON admin_audit_events(created_at DESC)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_aae_actor ON admin_audit_events(actor_id, created_at DESC)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_aae_action ON admin_audit_events(action, created_at DESC)"
    )
    conn.commit()
    return conn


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


def record_admin_audit_event(
    *,
    actor_id: str,
    action: str,
    record_type: str,
    record_id: str,
    summary: str = "",
    metadata: Optional[Any] = None,
    ip_address: str = "",
    created_at: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Record an immutable admin audit event capturing who, what, when, and the affected record,
    while stripping secrets and resume content from summary and metadata.
    """
    clean_actor = sanitize_audit_text(actor_id or "admin", max_len=120) or "admin"
    clean_action = sanitize_audit_text(action or "ADMIN_ACTION", max_len=80).upper()
    clean_rtype = sanitize_audit_text(record_type or "record", max_len=60).lower()
    clean_rid = sanitize_audit_text(record_id or "", max_len=120)
    clean_summary = sanitize_audit_text(summary or f"{clean_action} on {clean_rtype} {clean_rid}", max_len=240)
    clean_meta = sanitize_audit_metadata(metadata if metadata is not None else {})
    meta_json = json.dumps(clean_meta, sort_keys=True)
    clean_ip = sanitize_audit_text(ip_address or "", max_len=64)

    if created_at:
        parsed = _parse_iso_utc(created_at)
        when_iso = (
            parsed.isoformat().replace("+00:00", "Z")
            if parsed is not None
            else utc_now_iso()
        )
    else:
        when_iso = utc_now_iso()

    event_id = uuid.uuid4().hex[:16]
    conn = _get_db_connection(db_path=db_path)
    try:
        conn.execute(
            """
            INSERT INTO admin_audit_events (
                id, actor_id, action, record_type, record_id,
                summary, metadata_json, ip_address, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                clean_actor,
                clean_action,
                clean_rtype,
                clean_rid,
                clean_summary,
                meta_json,
                clean_ip,
                when_iso,
            ),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "id": event_id,
        "actor_id": clean_actor,
        "action": clean_action,
        "record_type": clean_rtype,
        "record_id": clean_rid,
        "summary": clean_summary,
        "metadata": clean_meta,
        "ip_address": clean_ip,
        "created_at": when_iso,
    }


def _validate_date_bound(raw: Optional[str], field_label: str) -> Optional[datetime]:
    cleaned = str(raw or "").strip()
    if not cleaned:
        return None
    try:
        dt = datetime.strptime(cleaned, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return dt
    except ValueError as exc:
        raise AdminAuditError(f"{field_label} must use YYYY-MM-DD format.") from exc


def list_admin_audit_events(
    *,
    user_filter: str = "",
    action_filter: str = "",
    record_type_filter: str = "",
    date_from: str = "",
    date_to: str = "",
    limit: int = 100,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Query unified admin audit events with filters by user, action, record type, and date range."""
    dt_from = _validate_date_bound(date_from, "date_from")
    dt_to = _validate_date_bound(date_to, "date_to")
    safe_limit = max(1, min(1000, int(limit or 100)))

    where_clauses: List[str] = []
    params: List[Any] = []

    clean_user = str(user_filter or "").strip()
    if clean_user:
        like_pat = f"%{clean_user}%"
        where_clauses.append("(actor_id LIKE ? COLLATE NOCASE OR record_id LIKE ? COLLATE NOCASE)")
        params.extend([like_pat, like_pat])

    clean_action = str(action_filter or "").strip().upper()
    if clean_action and clean_action != "ALL":
        where_clauses.append("UPPER(action) = ?")
        params.append(clean_action)

    clean_rtype = str(record_type_filter or "").strip().lower()
    if clean_rtype and clean_rtype != "all":
        where_clauses.append("LOWER(record_type) = ?")
        params.append(clean_rtype)

    if dt_from is not None:
        where_clauses.append("created_at >= ?")
        params.append(dt_from.isoformat().replace("+00:00", "Z"))

    if dt_to is not None:
        end_exclusive = dt_to + timedelta(days=1)
        where_clauses.append("created_at < ?")
        params.append(end_exclusive.isoformat().replace("+00:00", "Z"))

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    conn = _get_db_connection(db_path=db_path)
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM admin_audit_events
            {where_sql}
            ORDER BY created_at DESC
            LIMIT ?
            """,
            [*params, safe_limit],
        ).fetchall()

        action_rows = conn.execute(
            "SELECT DISTINCT action FROM admin_audit_events ORDER BY action ASC"
        ).fetchall()
        rtype_rows = conn.execute(
            "SELECT DISTINCT record_type FROM admin_audit_events ORDER BY record_type ASC"
        ).fetchall()
    finally:
        conn.close()

    events: List[Dict[str, Any]] = []
    for r in rows:
        try:
            parsed_meta = json.loads(r["metadata_json"] or "{}")
        except Exception:
            parsed_meta = {}
        events.append(
            {
                "id": str(r["id"]),
                "actor_id": str(r["actor_id"]),
                "action": str(r["action"]),
                "record_type": str(r["record_type"]),
                "record_id": str(r["record_id"]),
                "summary": str(r["summary"]),
                "metadata": parsed_meta,
                "metadata_json": str(r["metadata_json"] or "{}"),
                "ip_address": str(r["ip_address"] or ""),
                "created_at": str(r["created_at"]),
            }
        )

    return {
        "events": events,
        "count": len(events),
        "available_actions": [str(r["action"]) for r in action_rows],
        "available_record_types": [str(r["record_type"]) for r in rtype_rows],
        "filters": {
            "user": clean_user,
            "action": clean_action if clean_action != "ALL" else "",
            "record_type": clean_rtype if clean_rtype != "all" else "",
            "date_from": str(date_from or "").strip(),
            "date_to": str(date_to or "").strip(),
            "limit": safe_limit,
        },
    }


def _csv_safe_cell(val: Any) -> str:
    text = str(val if val is not None else "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def export_admin_audit_events_csv(
    *,
    user_filter: str = "",
    action_filter: str = "",
    record_type_filter: str = "",
    date_from: str = "",
    date_to: str = "",
    limit: int = 1000,
    db_path: Optional[str] = None,
) -> Tuple[str, int]:
    """Serialize filtered admin audit events to CSV with spreadsheet formula-injection safety."""
    listing = list_admin_audit_events(
        user_filter=user_filter,
        action_filter=action_filter,
        record_type_filter=record_type_filter,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        db_path=db_path,
    )
    events = listing["events"]

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "created_at",
            "actor_id",
            "action",
            "record_type",
            "record_id",
            "summary",
            "metadata_json",
            "ip_address",
        ]
    )
    for ev in events:
        writer.writerow(
            [
                _csv_safe_cell(ev["id"]),
                _csv_safe_cell(ev["created_at"]),
                _csv_safe_cell(ev["actor_id"]),
                _csv_safe_cell(ev["action"]),
                _csv_safe_cell(ev["record_type"]),
                _csv_safe_cell(ev["record_id"]),
                _csv_safe_cell(ev["summary"]),
                _csv_safe_cell(ev["metadata_json"]),
                _csv_safe_cell(ev["ip_address"]),
            ]
        )
    return buf.getvalue(), len(events)
