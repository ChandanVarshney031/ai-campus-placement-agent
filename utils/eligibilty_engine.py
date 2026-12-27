import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from config import Config
from db.connection import open_sqlite_connection

SUPPORTED_BRANCHES: Dict[str, str] = {
    "CSE": "Computer Science & Engineering (CSE)",
    "IT": "Information Technology (IT)",
    "AI_DS": "Artificial Intelligence & Data Science (AI&DS)",
    "ECE": "Electronics & Telecommunication (ECE/E&TC)",
    "EE": "Electrical Engineering (EE)",
    "MECH": "Mechanical Engineering (MECH)",
}

DEFAULT_COMPANY_RULES: List[Dict[str, Any]] = [
    {
        "company_name": "Atlassian",
        "role_title": "SDE-1 (Backend / Full-Stack)",
        "ctc_lpa": 48.0,
        "min_cgpa": 8.0,
        "min_tenth_pct": 75.0,
        "min_twelfth_pct": 75.0,
        "max_active_backlogs": 0,
        "allowed_branches": ["CSE", "IT", "AI_DS"],
    },
    {
        "company_name": "Barclays",
        "role_title": "Graduate Analyst (BA3)",
        "ctc_lpa": 14.5,
        "min_cgpa": 7.5,
        "min_tenth_pct": 70.0,
        "min_twelfth_pct": 70.0,
        "max_active_backlogs": 0,
        "allowed_branches": ["CSE", "IT", "AI_DS", "ECE"],
    },
    {
        "company_name": "PubMatic",
        "role_title": "Associate Software Engineer",
        "ctc_lpa": 12.0,
        "min_cgpa": 7.2,
        "min_tenth_pct": 65.0,
        "min_twelfth_pct": 65.0,
        "max_active_backlogs": 0,
        "allowed_branches": ["CSE", "IT", "AI_DS", "ECE"],
    },
    {
        "company_name": "TCS Digital",
        "role_title": "Systems Engineer — Digital",
        "ctc_lpa": 7.0,
        "min_cgpa": 7.0,
        "min_tenth_pct": 60.0,
        "min_twelfth_pct": 60.0,
        "max_active_backlogs": 0,
        "allowed_branches": ["CSE", "IT", "AI_DS", "ECE", "EE", "MECH"],
    },
    {
        "company_name": "Cognizant GenC Next",
        "role_title": "Programmer Analyst",
        "ctc_lpa": 6.75,
        "min_cgpa": 6.5,
        "min_tenth_pct": 60.0,
        "min_twelfth_pct": 60.0,
        "max_active_backlogs": 1,
        "allowed_branches": ["CSE", "IT", "AI_DS", "ECE", "EE", "MECH"],
    },
]


class EligibilityCheckerError(Exception):
    """Raised when student profile or company cutoff rule inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def get_eligibility_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS company_eligibility_rules (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            company_name TEXT NOT NULL,
            role_title TEXT NOT NULL,
            ctc_lpa REAL NOT NULL DEFAULT 0.0,
            min_cgpa REAL NOT NULL,
            min_tenth_pct REAL NOT NULL,
            min_twelfth_pct REAL NOT NULL,
            max_active_backlogs INTEGER NOT NULL DEFAULT 0,
            allowed_branches_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_company_elig_user ON company_eligibility_rules(user_id)"
    )
    return conn


def _parse_bounded_float(raw: Any, label: str, low: float, high: float, default: float) -> float:
    if raw is None or str(raw).strip() == "":
        return default
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise EligibilityCheckerError(f"{label} must be a valid number.") from exc
    if not (low <= val <= high):
        raise EligibilityCheckerError(f"{label} must be between {low} and {high}.")
    return round(val, 2)


def _parse_non_negative_int(raw: Any, label: str, max_val: int, default: int) -> int:
    if raw is None or str(raw).strip() == "":
        return default
    try:
        val = int(raw)
    except (TypeError, ValueError) as exc:
        raise EligibilityCheckerError(f"{label} must be an integer.") from exc
    if not (0 <= val <= max_val):
        raise EligibilityCheckerError(f"{label} must be between 0 and {max_val}.")
    return val


def _normalize_branches(raw_branches: Any) -> List[str]:
    if not isinstance(raw_branches, list) or not raw_branches:
        return list(SUPPORTED_BRANCHES.keys())
    cleaned: List[str] = []
    for item in raw_branches:
        code = str(item).strip().upper()
        if code in SUPPORTED_BRANCHES and code not in cleaned:
            cleaned.append(code)
    return cleaned or list(SUPPORTED_BRANCHES.keys())


def ensure_default_rules_seeded(user_id: str, db_path: Optional[str] = None) -> None:
    conn = get_eligibility_db_connection(db_path)
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM company_eligibility_rules WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if row and int(row["cnt"]) > 0:
            return

        now_iso = datetime.now(timezone.utc).isoformat()
        for rule in DEFAULT_COMPANY_RULES:
            conn.execute(
                """
                INSERT INTO company_eligibility_rules (
                    id, user_id, company_name, role_title, ctc_lpa,
                    min_cgpa, min_tenth_pct, min_twelfth_pct,
                    max_active_backlogs, allowed_branches_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"elig-{uuid.uuid4().hex[:12]}",
                    user_id,
                    rule["company_name"],
                    rule["role_title"],
                    rule["ctc_lpa"],
                    rule["min_cgpa"],
                    rule["min_tenth_pct"],
                    rule["min_twelfth_pct"],
                    rule["max_active_backlogs"],
                    json.dumps(rule["allowed_branches"]),
                    now_iso,
                ),
            )
        conn.commit()
    finally:
        conn.close()


def _serialize_rule_row(row: sqlite3.Row) -> Dict[str, Any]:
    item = dict(row)
    item["allowed_branches"] = json.loads(item.pop("allowed_branches_json", "[]"))
    return item


def list_company_eligibility_rules(
    user_id: str,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    ensure_default_rules_seeded(user_id=user_id, db_path=db_path)
    conn = get_eligibility_db_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM company_eligibility_rules
            WHERE user_id = ?
            ORDER BY ctc_lpa DESC, min_cgpa DESC
            """,
            (user_id,),
        ).fetchall()
        return [_serialize_rule_row(r) for r in rows]
    finally:
        conn.close()


def create_company_eligibility_rule(
    user_id: str,
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_default_rules_seeded(user_id=user_id, db_path=db_path)
    if not isinstance(payload, dict):
        raise EligibilityCheckerError("Invalid company eligibility rule payload.")

    company_name = str(payload.get("company_name") or "").strip()
    if not company_name:
        raise EligibilityCheckerError("Company name is required.")

    role_title = str(payload.get("role_title") or "Graduate Engineer").strip()
    ctc_lpa = _parse_bounded_float(payload.get("ctc_lpa"), "CTC (LPA)", 0.0, 200.0, 8.0)
    min_cgpa = _parse_bounded_float(payload.get("min_cgpa"), "Minimum CGPA", 0.0, 10.0, 7.0)
    min_tenth = _parse_bounded_float(
        payload.get("min_tenth_pct"), "Minimum 10th %", 0.0, 100.0, 60.0
    )
    min_twelfth = _parse_bounded_float(
        payload.get("min_twelfth_pct"), "Minimum 12th/Diploma %", 0.0, 100.0, 60.0
    )
    max_backlogs = _parse_non_negative_int(
        payload.get("max_active_backlogs"), "Max active backlogs", 10, 0
    )
    allowed_branches = _normalize_branches(payload.get("allowed_branches"))

    rule_id = f"elig-{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = get_eligibility_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO company_eligibility_rules (
                id, user_id, company_name, role_title, ctc_lpa,
                min_cgpa, min_tenth_pct, min_twelfth_pct,
                max_active_backlogs, allowed_branches_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rule_id,
                user_id,
                company_name[:120],
                role_title[:120],
                ctc_lpa,
                min_cgpa,
                min_tenth,
                min_twelfth,
                max_backlogs,
                json.dumps(allowed_branches),
                now_iso,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM company_eligibility_rules WHERE id = ? AND user_id = ?",
            (rule_id, user_id),
        ).fetchone()
        return _serialize_rule_row(row)
    finally:
        conn.close()


def delete_company_eligibility_rule(
    user_id: str,
    rule_id: str,
    db_path: Optional[str] = None,
) -> bool:
    conn = get_eligibility_db_connection(db_path)
    try:
        cursor = conn.execute(
            "DELETE FROM company_eligibility_rules WHERE id = ? AND user_id = ?",
            (rule_id, user_id),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def normalize_student_profile(raw_profile: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(raw_profile, dict):
        raise EligibilityCheckerError("Invalid student profile payload.")

    cgpa = _parse_bounded_float(raw_profile.get("cgpa"), "Student CGPA", 0.0, 10.0, 7.85)
    tenth_pct = _parse_bounded_float(
        raw_profile.get("tenth_pct"), "10th Percentage", 0.0, 100.0, 82.0
    )
    twelfth_pct = _parse_bounded_float(
        raw_profile.get("twelfth_pct"), "12th / Diploma Percentage", 0.0, 100.0, 78.0
    )
    active_backlogs = _parse_non_negative_int(
        raw_profile.get("active_backlogs"), "Active Backlogs", 20, 0
    )
    branch = str(raw_profile.get("branch") or "CSE").strip().upper()
    if branch not in SUPPORTED_BRANCHES:
        raise EligibilityCheckerError(
            f"Unsupported branch '{branch}'. Valid options: {', '.join(SUPPORTED_BRANCHES.keys())}."
        )

    return {
        "student_name": str(raw_profile.get("student_name") or "Candidate").strip()[:120],
        "branch": branch,
        "branch_label": SUPPORTED_BRANCHES[branch],
        "cgpa": cgpa,
        "tenth_pct": tenth_pct,
        "twelfth_pct": twelfth_pct,
        "active_backlogs": active_backlogs,
    }


def evaluate_profile_against_rules(
    user_id: str,
    raw_profile: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Deterministically evaluates a student's academic profile against all stored
    company eligibility rules and computes exact shortfall gaps (e.g., `0.15 CGPA`,
    `2.0% 12th/Diploma`, `1 excess active backlog`, or branch restriction).
    """
    profile = normalize_student_profile(raw_profile)
    rules = list_company_eligibility_rules(user_id=user_id, db_path=db_path)

    evaluations: List[Dict[str, Any]] = []
    eligible_count = 0

    for rule in rules:
        gaps: List[Dict[str, Any]] = []

        if profile["branch"] not in rule["allowed_branches"]:
            gaps.append(
                {
                    "criterion": "Branch",
                    "shortfall_label": f"Branch {profile['branch']} not in {', '.join(rule['allowed_branches'])}",
                    "numeric_gap": 1,
                }
            )

        cgpa_diff = round(float(rule["min_cgpa"]) - float(profile["cgpa"]), 2)
        if cgpa_diff > 0:
            gaps.append(
                {
                    "criterion": "CGPA",
                    "shortfall_label": f"{cgpa_diff:.2f} CGPA short (need {rule['min_cgpa']:.2f}, have {profile['cgpa']:.2f})",
                    "numeric_gap": cgpa_diff,
                }
            )

        tenth_diff = round(float(rule["min_tenth_pct"]) - float(profile["tenth_pct"]), 2)
        if tenth_diff > 0:
            gaps.append(
                {
                    "criterion": "10th %",
                    "shortfall_label": f"{tenth_diff:.1f}% short in 10th (need {rule['min_tenth_pct']:.1f}%)",
                    "numeric_gap": tenth_diff,
                }
            )

        twelfth_diff = round(float(rule["min_twelfth_pct"]) - float(profile["twelfth_pct"]), 2)
        if twelfth_diff > 0:
            gaps.append(
                {
                    "criterion": "12th / Diploma %",
                    "shortfall_label": f"{twelfth_diff:.1f}% short in 12th/Diploma (need {rule['min_twelfth_pct']:.1f}%)",
                    "numeric_gap": twelfth_diff,
                }
            )

        backlog_excess = int(profile["active_backlogs"]) - int(rule["max_active_backlogs"])
        if backlog_excess > 0:
            gaps.append(
                {
                    "criterion": "Active Backlogs",
                    "shortfall_label": f"{backlog_excess} excess active backlog(s) (max allowed: {rule['max_active_backlogs']})",
                    "numeric_gap": backlog_excess,
                }
            )

        is_eligible = len(gaps) == 0
        if is_eligible:
            eligible_count += 1

        cgpa_headroom = round(float(profile["cgpa"]) - float(rule["min_cgpa"]), 2)

        evaluations.append(
            {
                "rule_id": rule["id"],
                "company_name": rule["company_name"],
                "role_title": rule["role_title"],
                "ctc_lpa": rule["ctc_lpa"],
                "min_cgpa": rule["min_cgpa"],
                "min_tenth_pct": rule["min_tenth_pct"],
                "min_twelfth_pct": rule["min_twelfth_pct"],
                "max_active_backlogs": rule["max_active_backlogs"],
                "allowed_branches": rule["allowed_branches"],
                "is_eligible": is_eligible,
                "cgpa_headroom": cgpa_headroom,
                "shortfall_gaps": gaps,
            }
        )

    total_drives = len(evaluations)
    ineligible_count = total_drives - eligible_count
    eligibility_rate_pct = (
        round((eligible_count / total_drives) * 100.0, 1) if total_drives > 0 else 0.0
    )

    return {
        "schema": "campus-eligibility-report-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "profile": profile,
        "summary": {
            "total_drives": total_drives,
            "eligible_drives": eligible_count,
            "ineligible_drives": ineligible_count,
            "eligibility_rate_pct": eligibility_rate_pct,
        },
        "evaluations": evaluations,
    }
