"""
Coordinator Placement Drive Student List Export Service (#2437)
==============================================================
Allows placement coordinators and administrators to export eligible or
registered students for a campus drive with selectable columns, strict
default exclusion of sensitive contact fields, CSV formula sanitization,
and immutable audit logging for every export.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sqlite3
import uuid
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import utc_now_iso

ALLOWED_ACTOR_ROLES = frozenset({"admin", "coordinator"})
ALLOWED_AUDIENCES = frozenset({"registered", "eligible", "all"})
ALLOWED_FORMATS = frozenset({"csv", "json"})
MAX_REASON_LENGTH = 300
MAX_SKILLS_LENGTH = 300

EXPORT_COLUMNS: Tuple[Dict[str, Any], ...] = (
    {
        "key": "student_id",
        "label": "Student ID",
        "sensitive": False,
        "default": False,
        "description": "Internal student identifier.",
    },
    {
        "key": "roll_number",
        "label": "Roll Number",
        "sensitive": False,
        "default": True,
        "description": "University roll or registration number.",
    },
    {
        "key": "full_name",
        "label": "Full Name",
        "sensitive": False,
        "default": True,
        "description": "Candidate full name.",
    },
    {
        "key": "department",
        "label": "Department / Branch",
        "sensitive": False,
        "default": True,
        "description": "Academic branch or department.",
    },
    {
        "key": "grad_year",
        "label": "Graduation Year",
        "sensitive": False,
        "default": True,
        "description": "Expected graduation year.",
    },
    {
        "key": "cgpa",
        "label": "CGPA",
        "sensitive": False,
        "default": True,
        "description": "Cumulative GPA on 10-point scale.",
    },
    {
        "key": "active_backlogs",
        "label": "Active Backlogs",
        "sensitive": False,
        "default": False,
        "description": "Count of currently active backlogs.",
    },
    {
        "key": "skills",
        "label": "Key Skills",
        "sensitive": False,
        "default": False,
        "description": "Primary technical or domain skills.",
    },
    {
        "key": "college",
        "label": "College",
        "sensitive": False,
        "default": False,
        "description": "Campus or institute name.",
    },
    {
        "key": "registration_status",
        "label": "Registration Status",
        "sensitive": False,
        "default": True,
        "description": "Drive status (registered, eligible, or ineligible).",
    },
    {
        "key": "eligible",
        "label": "Eligible",
        "sensitive": False,
        "default": False,
        "description": "Whether student satisfies drive criteria (Yes/No).",
    },
    {
        "key": "registered_at",
        "label": "Registered At",
        "sensitive": False,
        "default": False,
        "description": "UTC timestamp when student registered for the drive.",
    },
    {
        "key": "email",
        "label": "Email Address",
        "sensitive": True,
        "default": False,
        "description": "Personal or campus email address (sensitive contact field).",
    },
    {
        "key": "phone",
        "label": "Phone Number",
        "sensitive": True,
        "default": False,
        "description": "Mobile phone number (sensitive contact field).",
    },
    {
        "key": "linkedin_url",
        "label": "LinkedIn URL",
        "sensitive": True,
        "default": False,
        "description": "Candidate LinkedIn profile link (sensitive contact field).",
    },
    {
        "key": "github_url",
        "label": "GitHub URL",
        "sensitive": True,
        "default": False,
        "description": "Candidate GitHub profile link (sensitive contact field).",
    },
)

COLUMN_META_BY_KEY: Dict[str, Dict[str, Any]] = {col["key"]: col for col in EXPORT_COLUMNS}
ALL_COLUMN_KEYS: Tuple[str, ...] = tuple(col["key"] for col in EXPORT_COLUMNS)
DEFAULT_PUBLIC_COLUMNS: Tuple[str, ...] = tuple(
    col["key"] for col in EXPORT_COLUMNS if col["default"] and not col["sensitive"]
)
SENSITIVE_COLUMNS: frozenset[str] = frozenset(
    col["key"] for col in EXPORT_COLUMNS if col["sensitive"]
)
DEFAULT_CONTACT_COLUMNS: Tuple[str, ...] = ("email", "phone")


class DriveStudentExportError(Exception):
    """Domain validation, authorization, or lookup error for drive exports."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def sanitize_csv_cell(value: Any) -> str:
    """Neutralizes spreadsheet formula triggers and strips unsafe control chars."""
    if value is None:
        return ""
    cleaned = "".join(ch for ch in str(value) if ch >= " " or ch in ("\n", "\t"))
    stripped = cleaned.lstrip(" \t")
    if stripped and stripped[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{cleaned}"
    return cleaned


def normalize_actor_role(raw_role: Any) -> Optional[str]:
    """Maps accepted role aliases to canonical `'admin'` or `'coordinator'`."""
    cleaned = str(raw_role or "").strip().lower()
    if cleaned in ("admin", "administrator"):
        return "admin"
    if cleaned in ("coordinator", "placement_coordinator", "faculty_coordinator"):
        return "coordinator"
    return None


def _require_coordinator_or_admin(actor_role: Any) -> str:
    normalized = normalize_actor_role(actor_role)
    if normalized not in ALLOWED_ACTOR_ROLES:
        raise DriveStudentExportError(
            "Forbidden: only placement coordinators and administrators can perform this action.",
            status_code=403,
        )
    return normalized


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = sqlite3.connect(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    ensure_drive_export_schema(conn)
    return conn


def ensure_drive_export_schema(conn: sqlite3.Connection) -> None:
    """Creates drive export roster and audit log tables if absent."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS placement_drives (
            id TEXT PRIMARY KEY,
            company_name TEXT NOT NULL,
            role_title TEXT NOT NULL,
            drive_date TEXT NOT NULL,
            min_cgpa REAL DEFAULT NULL,
            allowed_departments_json TEXT NOT NULL DEFAULT '[]',
            allowed_grad_year INTEGER DEFAULT NULL,
            max_backlogs INTEGER DEFAULT NULL,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS drive_student_rosters (
            id TEXT PRIMARY KEY,
            drive_id TEXT NOT NULL,
            student_id TEXT NOT NULL,
            roll_number TEXT DEFAULT '',
            full_name TEXT NOT NULL,
            department TEXT DEFAULT '',
            grad_year INTEGER DEFAULT NULL,
            cgpa REAL DEFAULT NULL,
            active_backlogs INTEGER NOT NULL DEFAULT 0,
            skills TEXT DEFAULT '',
            college TEXT DEFAULT '',
            registration_status TEXT NOT NULL DEFAULT 'registered',
            eligible INTEGER NOT NULL DEFAULT 1,
            email TEXT DEFAULT '',
            phone TEXT DEFAULT '',
            linkedin_url TEXT DEFAULT '',
            github_url TEXT DEFAULT '',
            registered_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(drive_id, student_id),
            FOREIGN KEY (drive_id) REFERENCES placement_drives(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_drive_roster_drive ON drive_student_rosters(drive_id, registration_status)"
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS drive_export_audit_logs (
            id TEXT PRIMARY KEY,
            drive_id TEXT NOT NULL,
            company_name TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            actor_role TEXT NOT NULL,
            audience TEXT NOT NULL,
            export_format TEXT NOT NULL,
            selected_columns_json TEXT NOT NULL,
            included_sensitive_fields_json TEXT NOT NULL,
            include_contact_details INTEGER NOT NULL DEFAULT 0,
            row_count INTEGER NOT NULL DEFAULT 0,
            reason TEXT DEFAULT '',
            ip_address TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_drive_export_audit_time ON drive_export_audit_logs(created_at DESC)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_drive_export_audit_drive ON drive_export_audit_logs(drive_id, created_at DESC)"
    )


def _clean_text(value: Any, max_len: int = 200) -> str:
    cleaned = re.sub(r"\s+", " ", str(value or "").strip())
    return cleaned[:max_len]


def _parse_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _parse_departments(raw: Any) -> List[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return []
        if stripped.startswith("["):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [_clean_text(item, 60) for item in parsed if _clean_text(item, 60)]
            except json.JSONDecodeError:
                pass
        return [_clean_text(part, 60) for part in stripped.split(",") if _clean_text(part, 60)]
    if isinstance(raw, (list, tuple, set)):
        return [_clean_text(item, 60) for item in raw if _clean_text(item, 60)]
    return []


def _format_skills(raw: Any) -> str:
    if raw is None:
        return ""
    if isinstance(raw, (list, tuple)):
        return ", ".join(_clean_text(item, 40) for item in raw if _clean_text(item, 40))[:MAX_SKILLS_LENGTH]
    text = str(raw).strip()
    if text.startswith("["):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return ", ".join(_clean_text(item, 40) for item in parsed if _clean_text(item, 40))[:MAX_SKILLS_LENGTH]
        except json.JSONDecodeError:
            pass
    return _clean_text(text, MAX_SKILLS_LENGTH)


def get_column_catalog() -> List[Dict[str, Any]]:
    """Returns selectable column metadata so UI and callers stay in sync."""
    return [dict(item) for item in EXPORT_COLUMNS]


def resolve_export_columns(
    selected_columns: Optional[Sequence[str]] = None,
    *,
    include_contact_details: bool = False,
) -> Tuple[List[str], List[str]]:
    """
    Validates and normalizes the requested columns.

    Security guarantee:
    - Sensitive contact columns (`email`, `phone`, `linkedin_url`, `github_url`)
      are excluded by default and CANNOT be exported unless
      `include_contact_details=True` is explicitly provided.
    - When `selected_columns` is provided, only those exact columns (in the
      caller's deduplicated order) are returned.
    """
    if selected_columns is None:
        chosen = list(DEFAULT_PUBLIC_COLUMNS)
        if include_contact_details:
            for col in DEFAULT_CONTACT_COLUMNS:
                if col not in chosen:
                    chosen.append(col)
    else:
        if isinstance(selected_columns, str):
            raw_items = [part.strip() for part in selected_columns.split(",") if part.strip()]
        else:
            raw_items = [str(part).strip() for part in selected_columns if str(part).strip()]

        if not raw_items:
            raise DriveStudentExportError(
                "At least one export column must be selected.",
                status_code=400,
            )

        chosen = []
        unknown = []
        for col in raw_items:
            if col not in COLUMN_META_BY_KEY:
                unknown.append(col)
            elif col not in chosen:
                chosen.append(col)

        if unknown:
            raise DriveStudentExportError(
                f"Unknown export column(s): {', '.join(unknown)}.",
                status_code=400,
            )

        blocked_sensitive = [col for col in chosen if col in SENSITIVE_COLUMNS]
        if blocked_sensitive and not include_contact_details:
            raise DriveStudentExportError(
                "Explicit confirmation (include_contact_details=True) is required to export sensitive contact details: "
                + ", ".join(blocked_sensitive)
                + ".",
                status_code=400,
            )

    included_sensitive = [col for col in chosen if col in SENSITIVE_COLUMNS]
    return chosen, included_sensitive


def create_drive(
    *,
    company_name: str,
    role_title: str,
    drive_date: str,
    created_by: str,
    min_cgpa: Optional[float] = None,
    allowed_departments: Optional[Sequence[str] | str] = None,
    allowed_grad_year: Optional[int] = None,
    max_backlogs: Optional[int] = None,
    drive_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Creates a placement drive record with optional eligibility criteria."""
    clean_company = _clean_text(company_name, 120)
    clean_role = _clean_text(role_title, 120)
    clean_date = _clean_text(drive_date, 32)
    if not clean_company or not clean_role or not clean_date:
        raise DriveStudentExportError(
            "company_name, role_title, and drive_date are required.",
            status_code=400,
        )

    did = _clean_text(drive_id, 64) or f"drv_{uuid.uuid4().hex[:12]}"
    depts = _parse_departments(allowed_departments)
    parsed_cgpa = _parse_float(min_cgpa)
    parsed_year = _parse_int(allowed_grad_year)
    parsed_backlogs = _parse_int(max_backlogs)
    now = utc_now_iso()

    conn = _get_db_connection(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO placement_drives (
                    id, company_name, role_title, drive_date,
                    min_cgpa, allowed_departments_json, allowed_grad_year,
                    max_backlogs, created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    did,
                    clean_company,
                    clean_role,
                    clean_date,
                    parsed_cgpa,
                    json.dumps(depts),
                    parsed_year,
                    parsed_backlogs,
                    _clean_text(created_by, 120) or "coordinator",
                    now,
                ),
            )
    except sqlite3.IntegrityError as exc:
        raise DriveStudentExportError(f"Drive '{did}' already exists.", status_code=409) from exc
    finally:
        conn.close()

    return {
        "id": did,
        "company_name": clean_company,
        "role_title": clean_role,
        "drive_date": clean_date,
        "min_cgpa": parsed_cgpa,
        "allowed_departments": depts,
        "allowed_grad_year": parsed_year,
        "max_backlogs": parsed_backlogs,
        "created_by": _clean_text(created_by, 120) or "coordinator",
        "created_at": now,
    }


def upsert_drive_student(
    *,
    drive_id: str,
    student_id: str,
    full_name: str,
    roll_number: str = "",
    department: str = "",
    grad_year: Optional[int] = None,
    cgpa: Optional[float] = None,
    active_backlogs: int = 0,
    skills: Any = "",
    college: str = "",
    registration_status: str = "registered",
    eligible: Optional[bool] = None,
    email: str = "",
    phone: str = "",
    linkedin_url: str = "",
    github_url: str = "",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Adds or updates a student entry for a placement drive roster."""
    clean_drive_id = _clean_text(drive_id, 64)
    clean_student_id = _clean_text(student_id, 120)
    clean_name = _clean_text(full_name, 120)
    if not clean_drive_id or not clean_student_id or not clean_name:
        raise DriveStudentExportError(
            "drive_id, student_id, and full_name are required.",
            status_code=400,
        )

    status_clean = _clean_text(registration_status, 32).lower()
    if status_clean not in ("registered", "eligible", "ineligible"):
        raise DriveStudentExportError(
            "registration_status must be 'registered', 'eligible', or 'ineligible'.",
            status_code=400,
        )

    if eligible is None:
        eligible_flag = 0 if status_clean == "ineligible" else 1
    else:
        eligible_flag = 1 if bool(eligible) else 0

    now = utc_now_iso()
    row_id = f"dsr_{uuid.uuid4().hex[:12]}"
    parsed_grad_year = _parse_int(grad_year)
    parsed_cgpa = _parse_float(cgpa)
    parsed_backlogs = _parse_int(active_backlogs) or 0
    formatted_skills = _format_skills(skills)

    conn = _get_db_connection(db_path)
    try:
        drive_row = conn.execute(
            "SELECT id FROM placement_drives WHERE id = ?",
            (clean_drive_id,),
        ).fetchone()
        if not drive_row:
            raise DriveStudentExportError(f"Drive '{clean_drive_id}' not found.", status_code=404)

        with conn:
            conn.execute(
                """
                INSERT INTO drive_student_rosters (
                    id, drive_id, student_id, roll_number, full_name,
                    department, grad_year, cgpa, active_backlogs, skills,
                    college, registration_status, eligible,
                    email, phone, linkedin_url, github_url,
                    registered_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(drive_id, student_id) DO UPDATE SET
                    roll_number = excluded.roll_number,
                    full_name = excluded.full_name,
                    department = excluded.department,
                    grad_year = excluded.grad_year,
                    cgpa = excluded.cgpa,
                    active_backlogs = excluded.active_backlogs,
                    skills = excluded.skills,
                    college = excluded.college,
                    registration_status = excluded.registration_status,
                    eligible = excluded.eligible,
                    email = excluded.email,
                    phone = excluded.phone,
                    linkedin_url = excluded.linkedin_url,
                    github_url = excluded.github_url,
                    updated_at = excluded.updated_at
                """,
                (
                    row_id,
                    clean_drive_id,
                    clean_student_id,
                    _clean_text(roll_number, 64),
                    clean_name,
                    _clean_text(department, 80),
                    parsed_grad_year,
                    parsed_cgpa,
                    parsed_backlogs,
                    formatted_skills,
                    _clean_text(college, 120),
                    status_clean,
                    eligible_flag,
                    _clean_text(email, 160),
                    _clean_text(phone, 40),
                    _clean_text(linkedin_url, 200),
                    _clean_text(github_url, 200),
                    now,
                    now,
                ),
            )
    finally:
        conn.close()

    return {
        "drive_id": clean_drive_id,
        "student_id": clean_student_id,
        "roll_number": _clean_text(roll_number, 64),
        "full_name": clean_name,
        "department": _clean_text(department, 80),
        "grad_year": parsed_grad_year,
        "cgpa": parsed_cgpa,
        "active_backlogs": parsed_backlogs,
        "skills": formatted_skills,
        "college": _clean_text(college, 120),
        "registration_status": status_clean,
        "eligible": bool(eligible_flag),
    }


def _row_to_drive_dict(row: sqlite3.Row) -> Dict[str, Any]:
    depts: List[str] = []
    try:
        parsed = json.loads(row["allowed_departments_json"] or "[]")
        if isinstance(parsed, list):
            depts = [str(item) for item in parsed]
    except json.JSONDecodeError:
        depts = []
    return {
        "id": row["id"],
        "company_name": row["company_name"],
        "role_title": row["role_title"],
        "drive_date": row["drive_date"],
        "min_cgpa": row["min_cgpa"],
        "allowed_departments": depts,
        "allowed_grad_year": row["allowed_grad_year"],
        "max_backlogs": row["max_backlogs"],
        "created_by": row["created_by"],
        "created_at": row["created_at"],
    }


def list_drives(*, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Lists configured placement drives along with registered and eligible counts."""
    conn = _get_db_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM placement_drives ORDER BY drive_date ASC, created_at DESC"
        ).fetchall()
        drives = []
        for row in rows:
            drive = _row_to_drive_dict(row)
            counts = conn.execute(
                """
                SELECT
                    SUM(CASE WHEN registration_status = 'registered' THEN 1 ELSE 0 END) AS registered_count,
                    SUM(CASE WHEN eligible = 1 THEN 1 ELSE 0 END) AS eligible_count
                FROM drive_student_rosters
                WHERE drive_id = ?
                """,
                (drive["id"],),
            ).fetchone()
            drive["registered_count"] = int(counts["registered_count"] or 0) if counts else 0
            drive["eligible_count"] = int(counts["eligible_count"] or 0) if counts else 0
            drives.append(drive)
        return drives
    finally:
        conn.close()


def _matches_drive_criteria(drive: Dict[str, Any], student: Dict[str, Any]) -> bool:
    min_cgpa = drive.get("min_cgpa")
    if min_cgpa is not None:
        cgpa = _parse_float(student.get("cgpa"))
        if cgpa is None or cgpa < float(min_cgpa):
            return False

    allowed_depts = [d.strip().lower() for d in (drive.get("allowed_departments") or []) if d.strip()]
    if allowed_depts:
        student_dept = str(student.get("department") or "").strip().lower()
        if not student_dept or student_dept not in allowed_depts:
            return False

    allowed_year = drive.get("allowed_grad_year")
    if allowed_year is not None:
        grad_year = _parse_int(student.get("grad_year"))
        if grad_year != int(allowed_year):
            return False

    max_backlogs = drive.get("max_backlogs")
    if max_backlogs is not None:
        backlogs = _parse_int(student.get("active_backlogs"))
        if backlogs is None or backlogs > int(max_backlogs):
            return False

    return True


def _load_profile_enrichment(conn: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    """Loads existing `student_profiles` rows when that table exists in the DB."""
    has_profiles = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='student_profiles'"
    ).fetchone()
    if not has_profiles:
        return {}

    rows = conn.execute("SELECT * FROM student_profiles").fetchall()
    profiles: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        data = dict(row)
        sid = str(data.get("student_id") or "").strip()
        if sid:
            profiles[sid] = data
    return profiles


def _fetch_drive_audience_records(
    conn: sqlite3.Connection,
    drive: Dict[str, Any],
    audience: str,
) -> List[Dict[str, Any]]:
    """Collects eligible/registered students for a drive merged with `student_profiles`."""
    profiles = _load_profile_enrichment(conn)
    roster_rows = conn.execute(
        """
        SELECT * FROM drive_student_rosters
        WHERE drive_id = ?
        ORDER BY full_name ASC, roll_number ASC
        """,
        (drive["id"],),
    ).fetchall()

    records_by_student: Dict[str, Dict[str, Any]] = {}
    explicit_ineligible: set[str] = set()

    for row in roster_rows:
        item = dict(row)
        sid = str(item["student_id"])
        prof = profiles.get(sid, {})
        is_eligible = bool(item.get("eligible"))
        if not is_eligible or item.get("registration_status") == "ineligible":
            explicit_ineligible.add(sid)

        merged = {
            "student_id": sid,
            "roll_number": item.get("roll_number") or sid,
            "full_name": item.get("full_name") or prof.get("full_name") or sid,
            "department": item.get("department") or prof.get("department") or "",
            "grad_year": item.get("grad_year") if item.get("grad_year") is not None else prof.get("grad_year"),
            "cgpa": item.get("cgpa") if item.get("cgpa") is not None else prof.get("cgpa"),
            "active_backlogs": item.get("active_backlogs", 0),
            "skills": item.get("skills") or _format_skills(prof.get("skills_json")),
            "college": item.get("college") or prof.get("college") or "",
            "registration_status": item.get("registration_status") or "registered",
            "eligible": "Yes" if is_eligible else "No",
            "_is_eligible_bool": is_eligible,
            "registered_at": item.get("registered_at") or "",
            "email": item.get("email") or prof.get("email") or "",
            "phone": item.get("phone") or prof.get("phone") or "",
            "linkedin_url": item.get("linkedin_url") or prof.get("linkedin_url") or "",
            "github_url": item.get("github_url") or prof.get("github_url") or "",
        }
        records_by_student[sid] = merged

    # Include eligible students from `student_profiles` who are not explicitly marked ineligible
    if audience in ("eligible", "all"):
        for sid, prof in profiles.items():
            if sid in records_by_student or sid in explicit_ineligible:
                continue
            candidate = {
                "student_id": sid,
                "roll_number": sid,
                "full_name": prof.get("full_name") or sid,
                "department": prof.get("department") or "",
                "grad_year": prof.get("grad_year"),
                "cgpa": prof.get("cgpa"),
                "active_backlogs": 0,
                "skills": _format_skills(prof.get("skills_json")),
                "college": prof.get("college") or "",
                "registration_status": "eligible",
                "eligible": "Yes",
                "_is_eligible_bool": True,
                "registered_at": "",
                "email": prof.get("email") or "",
                "phone": prof.get("phone") or "",
                "linkedin_url": prof.get("linkedin_url") or "",
                "github_url": prof.get("github_url") or "",
            }
            if _matches_drive_criteria(drive, candidate):
                records_by_student[sid] = candidate

    filtered: List[Dict[str, Any]] = []
    for rec in records_by_student.values():
        reg_status = rec["registration_status"]
        is_elig = rec["_is_eligible_bool"]
        if audience == "registered" and reg_status == "registered":
            filtered.append(rec)
        elif audience == "eligible" and is_elig:
            filtered.append(rec)
        elif audience == "all" and (reg_status == "registered" or is_elig):
            filtered.append(rec)

    filtered.sort(key=lambda item: (str(item.get("full_name") or "").lower(), str(item.get("roll_number") or "")))
    return filtered


def _project_rows(records: Iterable[Dict[str, Any]], columns: Sequence[str]) -> List[Dict[str, Any]]:
    projected: List[Dict[str, Any]] = []
    for rec in records:
        row: Dict[str, Any] = {}
        for col in columns:
            val = rec.get(col)
            row[col] = "" if val is None else val
        projected.append(row)
    return projected


def preview_drive_students(
    *,
    drive_id: str,
    actor_role: str,
    audience: str = "registered",
    selected_columns: Optional[Sequence[str]] = None,
    include_contact_details: bool = False,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Returns projected student rows for coordinator preview WITHOUT creating
    an export audit log entry. Enforces coordinator/admin role and sensitive-field rules.
    """
    _require_coordinator_or_admin(actor_role)

    clean_audience = _clean_text(audience, 32).lower() or "registered"
    if clean_audience not in ALLOWED_AUDIENCES:
        raise DriveStudentExportError(
            "audience must be 'registered', 'eligible', or 'all'.",
            status_code=400,
        )

    columns, included_sensitive = resolve_export_columns(
        selected_columns,
        include_contact_details=bool(include_contact_details),
    )

    conn = _get_db_connection(db_path)
    try:
        drive_row = conn.execute(
            "SELECT * FROM placement_drives WHERE id = ?",
            (_clean_text(drive_id, 64),),
        ).fetchone()
        if not drive_row:
            raise DriveStudentExportError(f"Drive '{drive_id}' not found.", status_code=404)
        drive = _row_to_drive_dict(drive_row)
        records = _fetch_drive_audience_records(conn, drive, clean_audience)
    finally:
        conn.close()

    rows = _project_rows(records, columns)
    return {
        "drive": drive,
        "audience": clean_audience,
        "columns": columns,
        "column_labels": [COLUMN_META_BY_KEY[c]["label"] for c in columns],
        "included_sensitive_fields": included_sensitive,
        "include_contact_details": bool(include_contact_details),
        "row_count": len(rows),
        "rows": rows,
    }


def export_drive_students(
    *,
    drive_id: str,
    actor_id: str,
    actor_role: str,
    audience: str = "registered",
    selected_columns: Optional[Sequence[str]] = None,
    include_contact_details: bool = False,
    export_format: str = "csv",
    reason: str = "",
    ip_address: str = "",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Exports eligible or registered students for a placement drive using ONLY the
    selected columns, excluding sensitive fields unless explicitly chosen, and
    recording an audit log entry for every export.
    """
    normalized_role = _require_coordinator_or_admin(actor_role)
    clean_actor_id = _clean_text(actor_id, 120) or normalized_role

    clean_audience = _clean_text(audience, 32).lower() or "registered"
    if clean_audience not in ALLOWED_AUDIENCES:
        raise DriveStudentExportError(
            "audience must be 'registered', 'eligible', or 'all'.",
            status_code=400,
        )

    clean_format = _clean_text(export_format, 16).lower() or "csv"
    if clean_format not in ALLOWED_FORMATS:
        raise DriveStudentExportError(
            "export_format must be 'csv' or 'json'.",
            status_code=400,
        )

    columns, included_sensitive = resolve_export_columns(
        selected_columns,
        include_contact_details=bool(include_contact_details),
    )
    clean_reason = _clean_text(reason, MAX_REASON_LENGTH)
    clean_ip = _clean_text(ip_address, 64)

    conn = _get_db_connection(db_path)
    try:
        drive_row = conn.execute(
            "SELECT * FROM placement_drives WHERE id = ?",
            (_clean_text(drive_id, 64),),
        ).fetchone()
        if not drive_row:
            raise DriveStudentExportError(f"Drive '{drive_id}' not found.", status_code=404)

        drive = _row_to_drive_dict(drive_row)
        records = _fetch_drive_audience_records(conn, drive, clean_audience)
        projected_rows = _project_rows(records, columns)

        audit_id = f"dexp_{uuid.uuid4().hex[:12]}"
        exported_at = utc_now_iso()
        with conn:
            conn.execute(
                """
                INSERT INTO drive_export_audit_logs (
                    id, drive_id, company_name, actor_id, actor_role,
                    audience, export_format, selected_columns_json,
                    included_sensitive_fields_json, include_contact_details,
                    row_count, reason, ip_address, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    audit_id,
                    drive["id"],
                    drive["company_name"],
                    clean_actor_id,
                    normalized_role,
                    clean_audience,
                    clean_format,
                    json.dumps(columns),
                    json.dumps(included_sensitive),
                    1 if include_contact_details else 0,
                    len(projected_rows),
                    clean_reason,
                    clean_ip,
                    exported_at,
                ),
            )
    finally:
        conn.close()

    slug_company = re.sub(r"[^a-z0-9]+", "_", drive["company_name"].lower()).strip("_") or "drive"
    filename = f"{slug_company}_{clean_audience}_students.{clean_format}"

    csv_text = ""
    if clean_format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf, quoting=csv.QUOTE_MINIMAL)
        writer.writerow([COLUMN_META_BY_KEY[col]["label"] for col in columns])
        for row in projected_rows:
            writer.writerow([sanitize_csv_cell(row.get(col, "")) for col in columns])
        csv_text = buf.getvalue()

    return {
        "audit_id": audit_id,
        "drive": drive,
        "actor_id": clean_actor_id,
        "actor_role": normalized_role,
        "audience": clean_audience,
        "export_format": clean_format,
        "columns": columns,
        "column_labels": [COLUMN_META_BY_KEY[col]["label"] for col in columns],
        "included_sensitive_fields": included_sensitive,
        "include_contact_details": bool(include_contact_details),
        "row_count": len(projected_rows),
        "rows": projected_rows,
        "csv_content": csv_text,
        "filename": filename,
        "exported_at": exported_at,
    }


def get_drive_export_audit_logs(
    *,
    drive_id: Optional[str] = None,
    limit: int = 50,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Returns recent drive export audit log entries ordered newest first."""
    safe_limit = max(1, min(int(limit or 50), 200))
    conn = _get_db_connection(db_path)
    try:
        if drive_id and _clean_text(drive_id, 64):
            rows = conn.execute(
                """
                SELECT * FROM drive_export_audit_logs
                WHERE drive_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (_clean_text(drive_id, 64), safe_limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM drive_export_audit_logs
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
    finally:
        conn.close()

    entries: List[Dict[str, Any]] = []
    for row in rows:
        try:
            cols = json.loads(row["selected_columns_json"] or "[]")
        except json.JSONDecodeError:
            cols = []
        try:
            sens = json.loads(row["included_sensitive_fields_json"] or "[]")
        except json.JSONDecodeError:
            sens = []
        entries.append(
            {
                "id": row["id"],
                "drive_id": row["drive_id"],
                "company_name": row["company_name"],
                "actor_id": row["actor_id"],
                "actor_role": row["actor_role"],
                "audience": row["audience"],
                "export_format": row["export_format"],
                "selected_columns": cols,
                "included_sensitive_fields": sens,
                "include_contact_details": bool(row["include_contact_details"]),
                "row_count": row["row_count"],
                "reason": row["reason"] or "",
                "ip_address": row["ip_address"] or "",
                "created_at": row["created_at"],
            }
        )
    return entries


def seed_sample_drives_if_empty(*, db_path: Optional[str] = None) -> None:
    """Seeds sample placement drives & students only when no drives exist yet."""
    conn = _get_db_connection(db_path)
    try:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM placement_drives").fetchone()
        if row and int(row["cnt"]) > 0:
            return
    finally:
        conn.close()

    d1 = create_drive(
        drive_id="drv_demo_tcs",
        company_name="Tata Consultancy Services",
        role_title="Systems Engineer",
        drive_date="2026-09-18",
        min_cgpa=6.5,
        allowed_departments=["CSE", "IT", "ECE"],
        allowed_grad_year=2026,
        max_backlogs=1,
        created_by="placement_coordinator",
        db_path=db_path,
    )
    upsert_drive_student(
        drive_id=d1["id"],
        student_id="stu_demo_01",
        roll_number="22CSE014",
        full_name="Aarav Sharma",
        department="CSE",
        grad_year=2026,
        cgpa=8.45,
        active_backlogs=0,
        skills="Python, SQL, REST APIs",
        college="ABC Institute of Technology",
        registration_status="registered",
        eligible=True,
        email="aarav.sharma@example.edu",
        phone="+91-9876543210",
        linkedin_url="https://linkedin.com/in/aarav-sharma",
        github_url="https://github.com/aarav-sharma",
        db_path=db_path,
    )
    upsert_drive_student(
        drive_id=d1["id"],
        student_id="stu_demo_02",
        roll_number="22IT027",
        full_name="Meera Nair",
        department="IT",
        grad_year=2026,
        cgpa=8.10,
        active_backlogs=0,
        skills="Java, Spring Boot, React",
        college="ABC Institute of Technology",
        registration_status="eligible",
        eligible=True,
        email="meera.nair@example.edu",
        phone="+91-9811122233",
        linkedin_url="https://linkedin.com/in/meera-nair",
        github_url="https://github.com/meera-nair",
        db_path=db_path,
    )
