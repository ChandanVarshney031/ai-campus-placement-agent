"""
Campus Drive Registration & Live Participant Roster Service (#2436)
=================================================================
Allows placement coordinators to open drive registration with a deadline and
eligibility rules, enables eligible students to register or withdraw before
the deadline (recording withdrawals with UTC timestamps and explaining failed
rules clearly), and provides coordinators with a real-time participant count
and list.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import sqlite3
import uuid
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from config import Config
except Exception:  # pragma: no cover - standalone fallback
    class Config:  # type: ignore[no-redef]
        DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))

from utils.utc_datetime import parse_utc_datetime, utc_now

ALLOWED_COORDINATOR_ROLES = frozenset({"admin", "coordinator"})

BRANCH_ALIASES: Dict[str, str] = {
    "cs": "CSE",
    "cse": "CSE",
    "computer science": "CSE",
    "computer science and engineering": "CSE",
    "it": "IT",
    "information technology": "IT",
    "ece": "ECE",
    "electronics": "ECE",
    "electronics and communication": "ECE",
    "eee": "EEE",
    "electrical": "EEE",
    "electrical and electronics": "EEE",
    "mech": "MECH",
    "mechanical": "MECH",
    "mechanical engineering": "MECH",
    "civil": "CIVIL",
    "civil engineering": "CIVIL",
    "ai_ds": "AI_DS",
    "aids": "AI_DS",
    "ai & ds": "AI_DS",
    "ai/ds": "AI_DS",
}


class DriveRegistrationError(Exception):
    """Domain validation, eligibility, deadline, or authorization error."""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        *,
        reasons: Optional[List[str]] = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.reasons = reasons or []


def normalize_actor_role(raw_role: Any) -> Optional[str]:
    cleaned = str(raw_role or "").strip().lower()
    if cleaned in ("admin", "administrator"):
        return "admin"
    if cleaned in ("coordinator", "placement_coordinator", "faculty_coordinator"):
        return "coordinator"
    return None


def _require_coordinator_or_admin(actor_role: Any) -> str:
    normalized = normalize_actor_role(actor_role)
    if normalized not in ALLOWED_COORDINATOR_ROLES:
        raise DriveRegistrationError(
            "Forbidden: only placement coordinators and administrators can perform this action.",
            status_code=403,
        )
    return normalized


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


def normalize_department(raw_dept: Any) -> Optional[str]:
    if raw_dept is None:
        return None
    cleaned = _clean_text(raw_dept, 80)
    if not cleaned:
        return None
    return BRANCH_ALIASES.get(cleaned.lower(), cleaned.upper())


def _parse_departments(raw: Any) -> List[str]:
    items: List[str] = []
    if raw is None:
        return items
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return items
        if stripped.startswith("["):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    raw_iter: Sequence[Any] = parsed
                else:
                    raw_iter = [stripped]
            except json.JSONDecodeError:
                raw_iter = stripped.split(",")
        else:
            raw_iter = stripped.split(",")
    elif isinstance(raw, (list, tuple, set)):
        raw_iter = list(raw)
    else:
        return items

    seen: set[str] = set()
    for item in raw_iter:
        norm = normalize_department(item)
        if norm and norm not in seen:
            seen.add(norm)
            items.append(norm)
    return items


def _resolve_now(now: Optional[Any]) -> dt.datetime:
    if now is None:
        return utc_now()
    parsed, _ = parse_utc_datetime(now)
    if parsed is None:
        raise DriveRegistrationError("Invalid reference timestamp.", status_code=400)
    return parsed


def _parse_deadline(raw_deadline: Any) -> dt.datetime:
    if raw_deadline is None or str(raw_deadline).strip() == "":
        raise DriveRegistrationError("registration_deadline is required.", status_code=400)
    parsed, has_time = parse_utc_datetime(raw_deadline)
    if parsed is None:
        raise DriveRegistrationError(
            "registration_deadline must be a valid ISO-8601 date/time.",
            status_code=400,
        )
    if not has_time:
        # Date-only deadlines close at the end of that UTC day (23:59:59).
        parsed = parsed.replace(hour=23, minute=59, second=59)
    return parsed


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = sqlite3.connect(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    ensure_drive_registration_schema(conn)
    return conn


def ensure_drive_registration_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS drive_registration_campaigns (
            id TEXT PRIMARY KEY,
            company_name TEXT NOT NULL,
            role_title TEXT NOT NULL,
            drive_date TEXT NOT NULL,
            registration_deadline TEXT NOT NULL,
            min_cgpa REAL DEFAULT NULL,
            allowed_departments_json TEXT NOT NULL DEFAULT '[]',
            allowed_grad_year INTEGER DEFAULT NULL,
            max_backlogs INTEGER DEFAULT NULL,
            is_open INTEGER NOT NULL DEFAULT 1,
            description TEXT DEFAULT '',
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS drive_registrations (
            id TEXT PRIMARY KEY,
            drive_id TEXT NOT NULL,
            student_id TEXT NOT NULL,
            full_name TEXT NOT NULL,
            roll_number TEXT DEFAULT '',
            department TEXT DEFAULT '',
            grad_year INTEGER DEFAULT NULL,
            cgpa REAL DEFAULT NULL,
            active_backlogs INTEGER DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'registered',
            registered_at TEXT DEFAULT NULL,
            withdrawn_at TEXT DEFAULT NULL,
            withdrawal_reason TEXT DEFAULT '',
            updated_at TEXT NOT NULL,
            UNIQUE(drive_id, student_id),
            FOREIGN KEY (drive_id) REFERENCES drive_registration_campaigns(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_drv_reg_drive_status ON drive_registrations(drive_id, status)"
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS drive_registration_events (
            id TEXT PRIMARY KEY,
            drive_id TEXT NOT NULL,
            student_id TEXT NOT NULL,
            action TEXT NOT NULL,
            details TEXT DEFAULT '',
            recorded_at TEXT NOT NULL,
            FOREIGN KEY (drive_id) REFERENCES drive_registration_campaigns(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_drv_reg_events_drive ON drive_registration_events(drive_id, recorded_at DESC)"
    )


def _row_to_campaign(row: sqlite3.Row, *, ref_now: dt.datetime) -> Dict[str, Any]:
    depts: List[str] = []
    try:
        parsed = json.loads(row["allowed_departments_json"] or "[]")
        if isinstance(parsed, list):
            depts = [str(d) for d in parsed]
    except json.JSONDecodeError:
        depts = []

    deadline_dt, _ = parse_utc_datetime(row["registration_deadline"])
    deadline_passed = bool(deadline_dt is not None and ref_now >= deadline_dt)
    manual_open = bool(row["is_open"])
    effective_open = manual_open and not deadline_passed

    if not manual_open:
        closed_reason = "manually_closed"
    elif deadline_passed:
        closed_reason = "deadline_passed"
    else:
        closed_reason = ""

    return {
        "id": row["id"],
        "company_name": row["company_name"],
        "role_title": row["role_title"],
        "drive_date": row["drive_date"],
        "registration_deadline": row["registration_deadline"],
        "min_cgpa": row["min_cgpa"],
        "allowed_departments": depts,
        "allowed_grad_year": row["allowed_grad_year"],
        "max_backlogs": row["max_backlogs"],
        "is_open": manual_open,
        "effective_open": effective_open,
        "deadline_passed": deadline_passed,
        "status": "open" if effective_open else "closed",
        "closed_reason": closed_reason,
        "description": row["description"] or "",
        "created_by": row["created_by"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def open_drive_registration(
    *,
    company_name: str,
    role_title: str,
    drive_date: str,
    registration_deadline: Any,
    actor_id: str,
    actor_role: str,
    min_cgpa: Optional[float] = None,
    allowed_departments: Optional[Sequence[str] | str] = None,
    allowed_grad_year: Optional[int] = None,
    max_backlogs: Optional[int] = None,
    is_open: bool = True,
    description: str = "",
    drive_id: Optional[str] = None,
    now: Optional[Any] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Opens a campus drive registration window with deadline & eligibility rules."""
    normalized_role = _require_coordinator_or_admin(actor_role)
    clean_actor = _clean_text(actor_id, 120) or normalized_role

    clean_company = _clean_text(company_name, 120)
    clean_role = _clean_text(role_title, 120)
    clean_date = _clean_text(drive_date, 32)
    if not clean_company or not clean_role or not clean_date:
        raise DriveRegistrationError(
            "company_name, role_title, and drive_date are required.",
            status_code=400,
        )

    deadline_dt = _parse_deadline(registration_deadline)
    deadline_iso = deadline_dt.isoformat()
    ref_now = _resolve_now(now)
    now_iso = ref_now.isoformat()

    parsed_cgpa = _parse_float(min_cgpa)
    if parsed_cgpa is not None and (parsed_cgpa < 0 or parsed_cgpa > 10.0):
        raise DriveRegistrationError("min_cgpa must be between 0 and 10.", status_code=400)

    parsed_year = _parse_int(allowed_grad_year)
    parsed_backlogs = _parse_int(max_backlogs)
    if parsed_backlogs is not None and parsed_backlogs < 0:
        raise DriveRegistrationError("max_backlogs cannot be negative.", status_code=400)

    depts = _parse_departments(allowed_departments)
    did = _clean_text(drive_id, 64) or f"drc_{uuid.uuid4().hex[:12]}"
    clean_desc = _clean_text(description, 500)

    conn = _get_db_connection(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO drive_registration_campaigns (
                    id, company_name, role_title, drive_date, registration_deadline,
                    min_cgpa, allowed_departments_json, allowed_grad_year,
                    max_backlogs, is_open, description, created_by, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    did,
                    clean_company,
                    clean_role,
                    clean_date,
                    deadline_iso,
                    parsed_cgpa,
                    json.dumps(depts),
                    parsed_year,
                    parsed_backlogs,
                    1 if is_open else 0,
                    clean_desc,
                    clean_actor,
                    now_iso,
                    now_iso,
                ),
            )
            row = conn.execute(
                "SELECT * FROM drive_registration_campaigns WHERE id = ?",
                (did,),
            ).fetchone()
    except sqlite3.IntegrityError as exc:
        raise DriveRegistrationError(f"Drive '{did}' already exists.", status_code=409) from exc
    finally:
        conn.close()

    result = _row_to_campaign(row, ref_now=ref_now)
    result["registered_count"] = 0
    result["withdrawn_count"] = 0
    return result


def set_drive_registration_open(
    *,
    drive_id: str,
    is_open: bool,
    actor_role: str,
    now: Optional[Any] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Allows a coordinator or admin to manually close or reopen drive registration."""
    _require_coordinator_or_admin(actor_role)
    ref_now = _resolve_now(now)
    clean_id = _clean_text(drive_id, 64)
    conn = _get_db_connection(db_path)
    try:
        with conn:
            cur = conn.execute(
                "UPDATE drive_registration_campaigns SET is_open = ?, updated_at = ? WHERE id = ?",
                (1 if is_open else 0, ref_now.isoformat(), clean_id),
            )
            if cur.rowcount == 0:
                raise DriveRegistrationError(f"Drive '{drive_id}' not found.", status_code=404)
            row = conn.execute(
                "SELECT * FROM drive_registration_campaigns WHERE id = ?",
                (clean_id,),
            ).fetchone()
    finally:
        conn.close()
    return _row_to_campaign(row, ref_now=ref_now)


def evaluate_student_eligibility(
    drive: Dict[str, Any],
    student_profile: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Checks a student's academic profile against the drive's eligibility rules.
    Returns `eligible` plus detailed human-readable rule pass/fail explanations.
    """
    profile = student_profile or {}
    reasons: List[str] = []
    checks: List[Dict[str, Any]] = []

    min_cgpa = _parse_float(drive.get("min_cgpa"))
    if min_cgpa is not None:
        student_cgpa = _parse_float(profile.get("cgpa"))
        if student_cgpa is None:
            msg = f"Minimum CGPA required is {min_cgpa:.2f}, but your profile has no CGPA recorded."
            reasons.append(msg)
            checks.append({"rule": "min_cgpa", "passed": False, "explanation": msg})
        elif student_cgpa < min_cgpa:
            msg = f"Minimum CGPA required is {min_cgpa:.2f}, whereas your CGPA is {student_cgpa:.2f}."
            reasons.append(msg)
            checks.append({"rule": "min_cgpa", "passed": False, "explanation": msg})
        else:
            checks.append(
                {
                    "rule": "min_cgpa",
                    "passed": True,
                    "explanation": f"CGPA {student_cgpa:.2f} meets minimum {min_cgpa:.2f}.",
                }
            )

    allowed_depts = _parse_departments(drive.get("allowed_departments"))
    if allowed_depts and "ALL" not in allowed_depts:
        student_dept = normalize_department(profile.get("department") or profile.get("branch"))
        allowed_label = ", ".join(allowed_depts)
        if not student_dept:
            msg = f"Eligible branches are {allowed_label}, but your profile has no department/branch recorded."
            reasons.append(msg)
            checks.append({"rule": "allowed_departments", "passed": False, "explanation": msg})
        elif student_dept not in allowed_depts:
            msg = f"Drive is open only to {allowed_label}; your branch is {student_dept}."
            reasons.append(msg)
            checks.append({"rule": "allowed_departments", "passed": False, "explanation": msg})
        else:
            checks.append(
                {
                    "rule": "allowed_departments",
                    "passed": True,
                    "explanation": f"Branch {student_dept} is in eligible list ({allowed_label}).",
                }
            )

    allowed_year = _parse_int(drive.get("allowed_grad_year"))
    if allowed_year is not None:
        student_year = _parse_int(profile.get("grad_year") or profile.get("passing_year"))
        if student_year is None:
            msg = f"Drive is restricted to the {allowed_year} graduating batch, and your graduation year is missing."
            reasons.append(msg)
            checks.append({"rule": "allowed_grad_year", "passed": False, "explanation": msg})
        elif student_year != allowed_year:
            msg = f"Drive is restricted to graduating batch {allowed_year}, whereas your batch is {student_year}."
            reasons.append(msg)
            checks.append({"rule": "allowed_grad_year", "passed": False, "explanation": msg})
        else:
            checks.append(
                {
                    "rule": "allowed_grad_year",
                    "passed": True,
                    "explanation": f"Graduation batch {student_year} matches {allowed_year}.",
                }
            )

    max_backlogs = _parse_int(drive.get("max_backlogs"))
    if max_backlogs is not None:
        raw_backlogs = profile.get("active_backlogs")
        if raw_backlogs is None or raw_backlogs == "":
            raw_backlogs = profile.get("backlogs")
        student_backlogs = _parse_int(raw_backlogs)
        if student_backlogs is None:
            msg = f"Maximum active backlogs allowed is {max_backlogs}, and your backlog count is not specified."
            reasons.append(msg)
            checks.append({"rule": "max_backlogs", "passed": False, "explanation": msg})
        elif student_backlogs > max_backlogs:
            msg = f"Maximum active backlogs allowed is {max_backlogs}, but you have {student_backlogs} active backlog(s)."
            reasons.append(msg)
            checks.append({"rule": "max_backlogs", "passed": False, "explanation": msg})
        else:
            checks.append(
                {
                    "rule": "max_backlogs",
                    "passed": True,
                    "explanation": f"Active backlogs ({student_backlogs}) within limit ({max_backlogs}).",
                }
            )

    return {
        "eligible": len(reasons) == 0,
        "reasons": reasons,
        "checks": checks,
    }


def _load_student_profile_from_db(conn: sqlite3.Connection, student_id: str) -> Dict[str, Any]:
    has_profiles = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='student_profiles'"
    ).fetchone()
    if not has_profiles:
        return {}
    row = conn.execute(
        "SELECT * FROM student_profiles WHERE student_id = ?",
        (student_id,),
    ).fetchone()
    return dict(row) if row else {}


def _merge_profile(base: Dict[str, Any], override: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    merged = dict(base)
    if override:
        for key, value in override.items():
            if value is not None and value != "":
                merged[key] = value
    return merged


def _attach_counts(conn: sqlite3.Connection, campaign: Dict[str, Any]) -> Dict[str, Any]:
    counts = conn.execute(
        """
        SELECT
            SUM(CASE WHEN status = 'registered' THEN 1 ELSE 0 END) AS registered_count,
            SUM(CASE WHEN status = 'withdrawn' THEN 1 ELSE 0 END) AS withdrawn_count
        FROM drive_registrations
        WHERE drive_id = ?
        """,
        (campaign["id"],),
    ).fetchone()
    campaign["registered_count"] = int(counts["registered_count"] or 0) if counts else 0
    campaign["withdrawn_count"] = int(counts["withdrawn_count"] or 0) if counts else 0
    return campaign


def list_drives_for_student(
    *,
    student_id: str,
    student_profile: Optional[Dict[str, Any]] = None,
    now: Optional[Any] = None,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Lists drives annotated with live participant count, deadline state, and rule eligibility."""
    clean_sid = _clean_text(student_id, 120)
    ref_now = _resolve_now(now)

    conn = _get_db_connection(db_path)
    try:
        stored_profile = _load_student_profile_from_db(conn, clean_sid) if clean_sid else {}
        effective_profile = _merge_profile(stored_profile, student_profile)

        rows = conn.execute(
            "SELECT * FROM drive_registration_campaigns ORDER BY registration_deadline ASC, created_at DESC"
        ).fetchall()

        reg_rows = (
            conn.execute(
                "SELECT * FROM drive_registrations WHERE student_id = ?",
                (clean_sid,),
            ).fetchall()
            if clean_sid
            else []
        )
        reg_by_drive = {r["drive_id"]: dict(r) for r in reg_rows}

        result: List[Dict[str, Any]] = []
        for row in rows:
            campaign = _attach_counts(conn, _row_to_campaign(row, ref_now=ref_now))
            eligibility = evaluate_student_eligibility(campaign, effective_profile)
            my_reg = reg_by_drive.get(campaign["id"])
            my_status = my_reg["status"] if my_reg else "not_registered"

            campaign["eligibility"] = eligibility
            campaign["my_registration"] = {
                "status": my_status,
                "registered_at": my_reg.get("registered_at") if my_reg else None,
                "withdrawn_at": my_reg.get("withdrawn_at") if my_reg else None,
                "withdrawal_reason": my_reg.get("withdrawal_reason") if my_reg else "",
            }
            campaign["can_register"] = (
                campaign["effective_open"]
                and eligibility["eligible"]
                and my_status != "registered"
            )
            campaign["can_withdraw"] = (
                campaign["effective_open"]
                and my_status == "registered"
            )
            result.append(campaign)
        return result
    finally:
        conn.close()


def register_for_drive(
    *,
    drive_id: str,
    student_id: str,
    student_profile: Optional[Dict[str, Any]] = None,
    now: Optional[Any] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Registers an eligible student for a drive before its deadline."""
    clean_did = _clean_text(drive_id, 64)
    clean_sid = _clean_text(student_id, 120)
    if not clean_did or not clean_sid:
        raise DriveRegistrationError("drive_id and student_id are required.", status_code=400)

    ref_now = _resolve_now(now)
    now_iso = ref_now.isoformat()

    conn = _get_db_connection(db_path)
    try:
        drive_row = conn.execute(
            "SELECT * FROM drive_registration_campaigns WHERE id = ?",
            (clean_did,),
        ).fetchone()
        if not drive_row:
            raise DriveRegistrationError(f"Drive '{drive_id}' not found.", status_code=404)

        campaign = _row_to_campaign(drive_row, ref_now=ref_now)
        if not campaign["is_open"]:
            raise DriveRegistrationError(
                "Registration for this drive has been closed by a coordinator.",
                status_code=400,
            )
        if campaign["deadline_passed"]:
            raise DriveRegistrationError(
                f"Registration closed at the deadline ({campaign['registration_deadline']}).",
                status_code=400,
            )

        stored_profile = _load_student_profile_from_db(conn, clean_sid)
        effective_profile = _merge_profile(stored_profile, student_profile)
        eligibility = evaluate_student_eligibility(campaign, effective_profile)
        if not eligibility["eligible"]:
            raise DriveRegistrationError(
                "You are not eligible for this drive: " + " ".join(eligibility["reasons"]),
                status_code=403,
                reasons=eligibility["reasons"],
            )

        full_name = _clean_text(effective_profile.get("full_name") or clean_sid, 120)
        roll_number = _clean_text(effective_profile.get("roll_number") or clean_sid, 64)
        department = normalize_department(
            effective_profile.get("department") or effective_profile.get("branch")
        ) or ""
        grad_year = _parse_int(effective_profile.get("grad_year") or effective_profile.get("passing_year"))
        cgpa = _parse_float(effective_profile.get("cgpa"))
        raw_backlogs = effective_profile.get("active_backlogs")
        if raw_backlogs is None or raw_backlogs == "":
            raw_backlogs = effective_profile.get("backlogs")
        active_backlogs = _parse_int(raw_backlogs) or 0

        existing = conn.execute(
            "SELECT id, status FROM drive_registrations WHERE drive_id = ? AND student_id = ?",
            (clean_did, clean_sid),
        ).fetchone()
        if existing and existing["status"] == "registered":
            raise DriveRegistrationError(
                "You are already registered for this drive.",
                status_code=409,
            )

        reg_id = existing["id"] if existing else f"reg_{uuid.uuid4().hex[:12]}"
        with conn:
            conn.execute(
                """
                INSERT INTO drive_registrations (
                    id, drive_id, student_id, full_name, roll_number,
                    department, grad_year, cgpa, active_backlogs,
                    status, registered_at, withdrawn_at, withdrawal_reason, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'registered', ?, NULL, '', ?)
                ON CONFLICT(drive_id, student_id) DO UPDATE SET
                    full_name = excluded.full_name,
                    roll_number = excluded.roll_number,
                    department = excluded.department,
                    grad_year = excluded.grad_year,
                    cgpa = excluded.cgpa,
                    active_backlogs = excluded.active_backlogs,
                    status = 'registered',
                    registered_at = excluded.registered_at,
                    withdrawn_at = NULL,
                    withdrawal_reason = '',
                    updated_at = excluded.updated_at
                """,
                (
                    reg_id,
                    clean_did,
                    clean_sid,
                    full_name,
                    roll_number,
                    department,
                    grad_year,
                    cgpa,
                    active_backlogs,
                    now_iso,
                    now_iso,
                ),
            )
            conn.execute(
                """
                INSERT INTO drive_registration_events (id, drive_id, student_id, action, details, recorded_at)
                VALUES (?, ?, ?, 'registered', ?, ?)
                """,
                (
                    f"evt_{uuid.uuid4().hex[:12]}",
                    clean_did,
                    clean_sid,
                    f"{full_name} registered",
                    now_iso,
                ),
            )

        updated_campaign = _attach_counts(conn, campaign)
        reg_row = conn.execute(
            "SELECT * FROM drive_registrations WHERE drive_id = ? AND student_id = ?",
            (clean_did, clean_sid),
        ).fetchone()
        return {
            "registration": dict(reg_row),
            "drive": updated_campaign,
            "eligibility": eligibility,
        }
    finally:
        conn.close()


def withdraw_from_drive(
    *,
    drive_id: str,
    student_id: str,
    reason: str = "",
    now: Optional[Any] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Withdraws a registered student before the registration deadline with a timestamp."""
    clean_did = _clean_text(drive_id, 64)
    clean_sid = _clean_text(student_id, 120)
    if not clean_did or not clean_sid:
        raise DriveRegistrationError("drive_id and student_id are required.", status_code=400)

    ref_now = _resolve_now(now)
    now_iso = ref_now.isoformat()
    clean_reason = _clean_text(reason, 300)

    conn = _get_db_connection(db_path)
    try:
        drive_row = conn.execute(
            "SELECT * FROM drive_registration_campaigns WHERE id = ?",
            (clean_did,),
        ).fetchone()
        if not drive_row:
            raise DriveRegistrationError(f"Drive '{drive_id}' not found.", status_code=404)

        campaign = _row_to_campaign(drive_row, ref_now=ref_now)
        if not campaign["is_open"]:
            raise DriveRegistrationError(
                "Registration window is closed; withdrawals are no longer accepted.",
                status_code=400,
            )
        if campaign["deadline_passed"]:
            raise DriveRegistrationError(
                f"Withdrawal deadline has passed ({campaign['registration_deadline']}).",
                status_code=400,
            )

        reg_row = conn.execute(
            "SELECT * FROM drive_registrations WHERE drive_id = ? AND student_id = ?",
            (clean_did, clean_sid),
        ).fetchone()
        if not reg_row:
            raise DriveRegistrationError(
                "You are not registered for this drive.",
                status_code=404,
            )
        if reg_row["status"] == "withdrawn":
            raise DriveRegistrationError(
                "You have already withdrawn from this drive.",
                status_code=409,
            )

        with conn:
            conn.execute(
                """
                UPDATE drive_registrations
                SET status = 'withdrawn',
                    withdrawn_at = ?,
                    withdrawal_reason = ?,
                    updated_at = ?
                WHERE drive_id = ? AND student_id = ?
                """,
                (now_iso, clean_reason, now_iso, clean_did, clean_sid),
            )
            conn.execute(
                """
                INSERT INTO drive_registration_events (id, drive_id, student_id, action, details, recorded_at)
                VALUES (?, ?, ?, 'withdrawn', ?, ?)
                """,
                (
                    f"evt_{uuid.uuid4().hex[:12]}",
                    clean_did,
                    clean_sid,
                    clean_reason or "Student withdrew before deadline",
                    now_iso,
                ),
            )

        updated_campaign = _attach_counts(conn, campaign)
        updated_reg = conn.execute(
            "SELECT * FROM drive_registrations WHERE drive_id = ? AND student_id = ?",
            (clean_did, clean_sid),
        ).fetchone()
        return {
            "registration": dict(updated_reg),
            "drive": updated_campaign,
        }
    finally:
        conn.close()


def get_coordinator_drive_roster(
    *,
    drive_id: str,
    actor_role: str,
    now: Optional[Any] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Returns live participant count, active participant list, and timestamped withdrawals."""
    _require_coordinator_or_admin(actor_role)
    ref_now = _resolve_now(now)
    clean_did = _clean_text(drive_id, 64)

    conn = _get_db_connection(db_path)
    try:
        drive_row = conn.execute(
            "SELECT * FROM drive_registration_campaigns WHERE id = ?",
            (clean_did,),
        ).fetchone()
        if not drive_row:
            raise DriveRegistrationError(f"Drive '{drive_id}' not found.", status_code=404)

        campaign = _attach_counts(conn, _row_to_campaign(drive_row, ref_now=ref_now))
        rows = conn.execute(
            """
            SELECT * FROM drive_registrations
            WHERE drive_id = ?
            ORDER BY registered_at DESC, full_name ASC
            """,
            (clean_did,),
        ).fetchall()

        participants: List[Dict[str, Any]] = []
        withdrawals: List[Dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            if item["status"] == "registered":
                participants.append(item)
            elif item["status"] == "withdrawn":
                withdrawals.append(item)

        withdrawals.sort(key=lambda w: str(w.get("withdrawn_at") or ""), reverse=True)

        events = [
            dict(ev)
            for ev in conn.execute(
                """
                SELECT * FROM drive_registration_events
                WHERE drive_id = ?
                ORDER BY recorded_at DESC
                LIMIT 50
                """,
                (clean_did,),
            ).fetchall()
        ]

        return {
            "drive": campaign,
            "registered_count": len(participants),
            "withdrawn_count": len(withdrawals),
            "participants": participants,
            "withdrawals": withdrawals,
            "events": events,
            "refreshed_at": ref_now.isoformat(),
        }
    finally:
        conn.close()


def list_coordinator_drives(
    *,
    actor_role: str,
    now: Optional[Any] = None,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    _require_coordinator_or_admin(actor_role)
    ref_now = _resolve_now(now)
    conn = _get_db_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM drive_registration_campaigns ORDER BY registration_deadline ASC, created_at DESC"
        ).fetchall()
        return [_attach_counts(conn, _row_to_campaign(r, ref_now=ref_now)) for r in rows]
    finally:
        conn.close()


def seed_sample_drive_campaigns_if_empty(*, db_path: Optional[str] = None) -> None:
    conn = _get_db_connection(db_path)
    try:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM drive_registration_campaigns").fetchone()
        if row and int(row["cnt"]) > 0:
            return
    finally:
        conn.close()

    future_deadline = (utc_now() + dt.timedelta(days=14)).replace(microsecond=0).isoformat()
    drive_day = (utc_now() + dt.timedelta(days=18)).date().isoformat()
    open_drive_registration(
        drive_id="drc_demo_infosys",
        company_name="Infosys",
        role_title="Specialist Programmer",
        drive_date=drive_day,
        registration_deadline=future_deadline,
        min_cgpa=7.0,
        allowed_departments=["CSE", "IT", "ECE"],
        allowed_grad_year=2026,
        max_backlogs=0,
        description="On-campus coding test + technical interviews for 2026 graduates.",
        actor_id="placement_coordinator",
        actor_role="coordinator",
        db_path=db_path,
    )
