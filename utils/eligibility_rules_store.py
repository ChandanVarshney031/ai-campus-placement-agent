import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config import Config

ALLOWED_BRANCHES: Tuple[str, ...] = (
    "CS",
    "IT",
    "ENTC",
    "AIDS",
    "AIML",
    "ECE",
    "EE",
    "MECH",
    "CIVIL",
    "ALL",
)

DEFAULT_SAMPLE_RULES: Tuple[Dict[str, Any], ...] = (
    {
        "company_name": "Product Tier-1 Drive",
        "role_title": "SDE-1",
        "allowed_branches": "CS,IT,AIDS,AIML",
        "min_cgpa": 7.5,
        "min_tenth_pct": 75.0,
        "min_twelfth_pct": 75.0,
        "max_active_backlogs": 0,
        "package_lpa": 18.0,
    },
    {
        "company_name": "FinTech Analyst Drive",
        "role_title": "Software Engineer",
        "allowed_branches": "CS,IT,ENTC,ECE,AIDS,AIML",
        "min_cgpa": 7.0,
        "min_tenth_pct": 65.0,
        "min_twelfth_pct": 65.0,
        "max_active_backlogs": 0,
        "package_lpa": 12.5,
    },
    {
        "company_name": "Mass Recruiter Drive",
        "role_title": "Systems Engineer",
        "allowed_branches": "ALL",
        "min_cgpa": 6.0,
        "min_tenth_pct": 60.0,
        "min_twelfth_pct": 60.0,
        "max_active_backlogs": 1,
        "package_lpa": 7.0,
    },
)


class EligibilityRuleError(Exception):
    """Raised when eligibility rule or student profile inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _connect_db(db_path: Optional[str | Path] = None) -> sqlite3.Connection:
    target = Path(db_path or Config.DATABASE_PATH).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def ensure_eligibility_schema(db_path: Optional[str | Path] = None) -> None:
    """Creates the isolated `company_eligibility_rules` table and index if missing."""
    conn = _connect_db(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS company_eligibility_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                company_name TEXT NOT NULL,
                role_title TEXT NOT NULL,
                allowed_branches TEXT NOT NULL,
                min_cgpa REAL NOT NULL,
                min_tenth_pct REAL NOT NULL,
                min_twelfth_pct REAL NOT NULL,
                max_active_backlogs INTEGER NOT NULL,
                package_lpa REAL NOT NULL DEFAULT 0.0,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_eligibility_rules_user_created
            ON company_eligibility_rules (user_id, created_at DESC)
            """
        )
        conn.commit()
    finally:
        conn.close()


def _parse_bounded_float(
    raw: Any,
    label: str,
    low: float,
    high: float,
    default: Optional[float] = None,
) -> float:
    if raw is None or str(raw).strip() == "":
        if default is not None:
            return float(default)
        raise EligibilityRuleError(f"'{label}' is required.")
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise EligibilityRuleError(f"'{label}' must be a valid number.") from exc
    if not (low <= val <= high):
        raise EligibilityRuleError(f"'{label}' must be between {low} and {high}.")
    return round(val, 2)


def _parse_bounded_int(
    raw: Any,
    label: str,
    low: int,
    high: int,
    default: Optional[int] = None,
) -> int:
    if raw is None or str(raw).strip() == "":
        if default is not None:
            return int(default)
        raise EligibilityRuleError(f"'{label}' is required.")
    try:
        val = int(raw)
    except (TypeError, ValueError) as exc:
        raise EligibilityRuleError(f"'{label}' must be an integer.") from exc
    if not (low <= val <= high):
        raise EligibilityRuleError(f"'{label}' must be between {low} and {high}.")
    return val


def _normalize_branches(raw_branches: Any) -> str:
    if isinstance(raw_branches, list):
        tokens = [str(b).strip().upper() for b in raw_branches if str(b).strip()]
    else:
        tokens = [tok.strip().upper() for tok in str(raw_branches or "").split(",") if tok.strip()]

    if not tokens:
        raise EligibilityRuleError("Select or enter at least one allowed branch (or 'ALL').")

    cleaned: List[str] = []
    for tok in tokens:
        if tok not in ALLOWED_BRANCHES:
            raise EligibilityRuleError(
                f"Unsupported branch '{tok}'. Allowed: {', '.join(ALLOWED_BRANCHES)}."
            )
        if tok == "ALL":
            return "ALL"
        if tok not in cleaned:
            cleaned.append(tok)

    return ",".join(cleaned)


def _clean_text(raw: Any, label: str, max_len: int = 80, default: str = "") -> str:
    val = re.sub(r"\s+", " ", str(raw or default)).strip()
    if not val:
        raise EligibilityRuleError(f"'{label}' cannot be empty.")
    if len(val) > max_len:
        raise EligibilityRuleError(f"'{label}' exceeds {max_len} characters.")
    return val


def seed_default_rules_if_empty(
    user_id: str,
    db_path: Optional[str | Path] = None,
) -> None:
    ensure_eligibility_schema(db_path)
    conn = _connect_db(db_path)
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM company_eligibility_rules WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if row and int(row[0]) > 0:
            return

        now_iso = datetime.now(timezone.utc).isoformat()
        for sample in DEFAULT_SAMPLE_RULES:
            conn.execute(
                """
                INSERT INTO company_eligibility_rules (
                    user_id, company_name, role_title, allowed_branches,
                    min_cgpa, min_tenth_pct, min_twelfth_pct,
                    max_active_backlogs, package_lpa, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    sample["company_name"],
                    sample["role_title"],
                    sample["allowed_branches"],
                    sample["min_cgpa"],
                    sample["min_tenth_pct"],
                    sample["min_twelfth_pct"],
                    sample["max_active_backlogs"],
                    sample["package_lpa"],
                    now_iso,
                ),
            )
        conn.commit()
    finally:
        conn.close()


def list_company_rules(
    user_id: str,
    db_path: Optional[str | Path] = None,
) -> List[Dict[str, Any]]:
    ensure_eligibility_schema(db_path)
    conn = _connect_db(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, company_name, role_title, allowed_branches,
                   min_cgpa, min_tenth_pct, min_twelfth_pct,
                   max_active_backlogs, package_lpa, created_at
            FROM company_eligibility_rules
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            """,
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def create_company_rule(
    user_id: str,
    payload: Dict[str, Any],
    db_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise EligibilityRuleError("Invalid request payload.")

    ensure_eligibility_schema(db_path)

    company_name = _clean_text(payload.get("company_name"), "company_name", max_len=80)
    role_title = _clean_text(payload.get("role_title"), "role_title", max_len=80, default="SDE-1")
    allowed_branches = _normalize_branches(payload.get("allowed_branches"))
    min_cgpa = _parse_bounded_float(payload.get("min_cgpa"), "min_cgpa", 0.0, 10.0, default=6.0)
    min_tenth_pct = _parse_bounded_float(
        payload.get("min_tenth_pct"), "min_tenth_pct", 0.0, 100.0, default=60.0
    )
    min_twelfth_pct = _parse_bounded_float(
        payload.get("min_twelfth_pct"), "min_twelfth_pct", 0.0, 100.0, default=60.0
    )
    max_active_backlogs = _parse_bounded_int(
        payload.get("max_active_backlogs"), "max_active_backlogs", 0, 20, default=0
    )
    package_lpa = _parse_bounded_float(
        payload.get("package_lpa"), "package_lpa", 0.0, 250.0, default=0.0
    )
    created_at = datetime.now(timezone.utc).isoformat()

    conn = _connect_db(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO company_eligibility_rules (
                user_id, company_name, role_title, allowed_branches,
                min_cgpa, min_tenth_pct, min_twelfth_pct,
                max_active_backlogs, package_lpa, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                company_name,
                role_title,
                allowed_branches,
                min_cgpa,
                min_tenth_pct,
                min_twelfth_pct,
                max_active_backlogs,
                package_lpa,
                created_at,
            ),
        )
        rule_id = int(cur.lastrowid)
        conn.commit()
    finally:
        conn.close()

    return {
        "id": rule_id,
        "company_name": company_name,
        "role_title": role_title,
        "allowed_branches": allowed_branches,
        "min_cgpa": min_cgpa,
        "min_tenth_pct": min_tenth_pct,
        "min_twelfth_pct": min_twelfth_pct,
        "max_active_backlogs": max_active_backlogs,
        "package_lpa": package_lpa,
        "created_at": created_at,
    }


def delete_company_rule(
    user_id: str,
    rule_id: int,
    db_path: Optional[str | Path] = None,
) -> bool:
    ensure_eligibility_schema(db_path)
    conn = _connect_db(db_path)
    try:
        cur = conn.execute(
            "DELETE FROM company_eligibility_rules WHERE id = ? AND user_id = ?",
            (int(rule_id), user_id),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def evaluate_student_eligibility(
    user_id: str,
    profile_payload: Dict[str, Any],
    db_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """
    Evaluates a student's branch, CGPA, 10th/12th percentages, and active
    backlogs against all saved company cutoffs for `user_id`.
    """
    if not isinstance(profile_payload, dict):
        raise EligibilityRuleError("Invalid student profile payload.")

    branch = str(profile_payload.get("branch") or "").strip().upper()
    if branch not in ALLOWED_BRANCHES or branch == "ALL":
        selectable = [b for b in ALLOWED_BRANCHES if b != "ALL"]
        raise EligibilityRuleError(
            f"Select a valid branch. Allowed: {', '.join(selectable)}."
        )

    cgpa = _parse_bounded_float(profile_payload.get("cgpa"), "cgpa", 0.0, 10.0)
    tenth_pct = _parse_bounded_float(profile_payload.get("tenth_pct"), "tenth_pct", 0.0, 100.0)
    twelfth_pct = _parse_bounded_float(
        profile_payload.get("twelfth_pct"), "twelfth_pct", 0.0, 100.0
    )
    active_backlogs = _parse_bounded_int(
        profile_payload.get("active_backlogs"), "active_backlogs", 0, 20, default=0
    )

    rules = list_company_rules(user_id, db_path=db_path)
    evaluations: List[Dict[str, Any]] = []
    eligible_count = 0

    for rule in rules:
        reasons: List[str] = []
        allowed_raw = str(rule["allowed_branches"]).upper()
        allowed_set = {b.strip() for b in allowed_raw.split(",") if b.strip()}

        if "ALL" not in allowed_set and branch not in allowed_set:
            reasons.append(f"Branch '{branch}' not in allowed list ({allowed_raw}).")
        if cgpa < float(rule["min_cgpa"]):
            reasons.append(f"CGPA {cgpa} < required {rule['min_cgpa']}.")
        if tenth_pct < float(rule["min_tenth_pct"]):
            reasons.append(f"10th {tenth_pct}% < required {rule['min_tenth_pct']}%.")
        if twelfth_pct < float(rule["min_twelfth_pct"]):
            reasons.append(f"12th {twelfth_pct}% < required {rule['min_twelfth_pct']}%.")
        if active_backlogs > int(rule["max_active_backlogs"]):
            reasons.append(
                f"Active backlogs {active_backlogs} > max allowed {rule['max_active_backlogs']}."
            )

        is_eligible = len(reasons) == 0
        if is_eligible:
            eligible_count += 1

        evaluations.append(
            {
                **rule,
                "eligible": is_eligible,
                "reasons": reasons if reasons else ["Meets all saved cutoff criteria."],
            }
        )

    total = len(evaluations)
    ineligible_count = total - eligible_count
    rate_pct = round((eligible_count / total) * 100.0, 1) if total > 0 else 0.0

    return {
        "profile": {
            "branch": branch,
            "cgpa": cgpa,
            "tenth_pct": tenth_pct,
            "twelfth_pct": twelfth_pct,
            "active_backlogs": active_backlogs,
        },
        "summary": {
            "total_companies": total,
            "eligible_count": eligible_count,
            "ineligible_count": ineligible_count,
            "eligibility_rate_pct": rate_pct,
        },
        "evaluations": evaluations,
    }


def resolve_guest_user_id(session_obj: Any) -> str:
    """Assigns or reads an opaque per-session guest identifier (`user-<hex>`)."""
    existing = session_obj.get("guest_user_id")
    if isinstance(existing, str) and existing.startswith("user-") and len(existing) >= 12:
        return existing
    new_id = f"user-{uuid.uuid4().hex[:16]}"
    session_obj["guest_user_id"] = new_id
    return new_id