import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import Config
from utils.eligibility_rules_store import (
    EligibilityRuleError,
    evaluate_student_eligibility,
)


def _connect_db(db_path: Optional[str | Path] = None) -> sqlite3.Connection:
    target = Path(db_path or Config.DATABASE_PATH).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def ensure_whatif_scenarios_schema(db_path: Optional[str | Path] = None) -> None:
    """Create the `whatif_eligibility_scenarios` table if it does not exist."""
    conn = _connect_db(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS whatif_eligibility_scenarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                name TEXT NOT NULL,
                baseline_json TEXT NOT NULL,
                whatif_json TEXT NOT NULL,
                headline TEXT NOT NULL,
                unlocked_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_whatif_scenarios_user
            ON whatif_eligibility_scenarios (user_id, id DESC)
            """
        )
        conn.commit()
    finally:
        conn.close()


def _build_delta_headline(
    baseline_profile: Dict[str, Any],
    whatif_profile: Dict[str, Any],
    unlocked_count: int,
    lost_count: int,
) -> str:
    parts: List[str] = []
    try:
        base_cgpa = float(baseline_profile.get("cgpa", 0) or 0)
        sim_cgpa = float(whatif_profile.get("cgpa", 0) or 0)
        cgpa_diff = round(sim_cgpa - base_cgpa, 2)
        if cgpa_diff > 0:
            parts.append(f"+{cgpa_diff:.2f} CGPA")
        elif cgpa_diff < 0:
            parts.append(f"{cgpa_diff:.2f} CGPA")
    except (TypeError, ValueError):
        pass

    try:
        base_bl = int(baseline_profile.get("active_backlogs", 0) or 0)
        sim_bl = int(whatif_profile.get("active_backlogs", 0) or 0)
        if sim_bl != base_bl:
            parts.append(f"{sim_bl} backlogs")
    except (TypeError, ValueError):
        pass

    base_branch = str(baseline_profile.get("branch", "") or "").strip().upper()
    sim_branch = str(whatif_profile.get("branch", "") or "").strip().upper()
    if sim_branch and sim_branch != base_branch:
        parts.append(f"Branch {sim_branch}")

    change_label = ", ".join(parts) if parts else "No profile changes"
    drive_word = "drive" if unlocked_count == 1 else "drives"
    if unlocked_count > 0 and lost_count == 0:
        return f"{change_label} unlocks {unlocked_count} {drive_word}"
    if unlocked_count > 0 and lost_count > 0:
        return f"{change_label} unlocks {unlocked_count} {drive_word} ({lost_count} lost)"
    if lost_count > 0:
        lost_word = "drive" if lost_count == 1 else "drives"
        return f"{change_label} loses {lost_count} {lost_word}"
    return f"{change_label} keeps eligible drives unchanged"


def simulate_whatif_eligibility(
    user_id: str,
    baseline_profile: Dict[str, Any],
    whatif_profile: Dict[str, Any],
    db_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """Reuse the eligibility rules engine to compare baseline vs. what-if profiles."""
    baseline_eval = evaluate_student_eligibility(
        user_id=user_id,
        profile=baseline_profile,
        db_path=db_path,
    )
    whatif_eval = evaluate_student_eligibility(
        user_id=user_id,
        profile=whatif_profile,
        db_path=db_path,
    )

    base_by_id = {
        row["id"]: row for row in baseline_eval.get("evaluations", [])
    }
    sim_by_id = {
        row["id"]: row for row in whatif_eval.get("evaluations", [])
    }

    newly_unlocked: List[Dict[str, Any]] = []
    newly_lost: List[Dict[str, Any]] = []

    for rule_id, sim_row in sim_by_id.items():
        base_row = base_by_id.get(rule_id)
        was_eligible = bool(base_row and base_row.get("eligible"))
        is_eligible = bool(sim_row.get("eligible"))
        if not was_eligible and is_eligible:
            newly_unlocked.append(
                {
                    "id": rule_id,
                    "company_name": sim_row.get("company_name"),
                    "role_title": sim_row.get("role_title"),
                    "package_lpa": sim_row.get("package_lpa"),
                    "previous_reasons": (base_row or {}).get("reasons", []),
                }
            )
        elif was_eligible and not is_eligible:
            newly_lost.append(
                {
                    "id": rule_id,
                    "company_name": sim_row.get("company_name"),
                    "role_title": sim_row.get("role_title"),
                    "package_lpa": sim_row.get("package_lpa"),
                    "new_reasons": sim_row.get("reasons", []),
                }
            )

    headline = _build_delta_headline(
        baseline_profile,
        whatif_profile,
        len(newly_unlocked),
        len(newly_lost),
    )

    return {
        "baseline_summary": baseline_eval.get("summary", {}),
        "whatif_summary": whatif_eval.get("summary", {}),
        "delta": {
            "headline": headline,
            "unlocked_count": len(newly_unlocked),
            "lost_count": len(newly_lost),
            "net_change": len(newly_unlocked) - len(newly_lost),
            "newly_unlocked": newly_unlocked,
            "newly_lost": newly_lost,
        },
        "recommended_tools": [
            {
                "label": "Open Grade Planner",
                "href": "/grade-planner",
                "reason": "Plan semester grades to reach your target CGPA.",
            },
            {
                "label": "Open Skill-Gap Analyzer",
                "href": "/#skill-gap",
                "reason": "Close role skill gaps for newly unlocked drives.",
            },
        ],
    }


def save_whatif_scenario(
    user_id: str,
    name: str,
    baseline_profile: Dict[str, Any],
    whatif_profile: Dict[str, Any],
    headline: str,
    unlocked_count: int,
    db_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    clean_name = (name or "").strip()[:80]
    if not clean_name:
        raise EligibilityRuleError("Scenario name is required.", status_code=400)

    ensure_whatif_scenarios_schema(db_path)
    created_at = datetime.now(timezone.utc).isoformat()
    conn = _connect_db(db_path)
    try:
        cursor = conn.execute(
            """
            INSERT INTO whatif_eligibility_scenarios (
                user_id, name, baseline_json, whatif_json, headline, unlocked_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                clean_name,
                json.dumps(baseline_profile),
                json.dumps(whatif_profile),
                (headline or "")[:160],
                int(unlocked_count or 0),
                created_at,
            ),
        )
        conn.commit()
        row_id = cursor.lastrowid
    finally:
        conn.close()

    return {
        "id": row_id,
        "name": clean_name,
        "baseline": baseline_profile,
        "whatif": whatif_profile,
        "headline": headline,
        "unlocked_count": int(unlocked_count or 0),
        "created_at": created_at,
    }


def list_whatif_scenarios(
    user_id: str,
    db_path: Optional[str | Path] = None,
) -> List[Dict[str, Any]]:
    ensure_whatif_scenarios_schema(db_path)
    conn = _connect_db(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, name, baseline_json, whatif_json, headline, unlocked_count, created_at
            FROM whatif_eligibility_scenarios
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT 20
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    results: List[Dict[str, Any]] = []
    for row in rows:
        results.append(
            {
                "id": row["id"],
                "name": row["name"],
                "baseline": json.loads(row["baseline_json"]),
                "whatif": json.loads(row["whatif_json"]),
                "headline": row["headline"],
                "unlocked_count": row["unlocked_count"],
                "created_at": row["created_at"],
            }
        )
    return results


def delete_whatif_scenario(
    user_id: str,
    scenario_id: int,
    db_path: Optional[str | Path] = None,
) -> bool:
    ensure_whatif_scenarios_schema(db_path)
    conn = _connect_db(db_path)
    try:
        cursor = conn.execute(
            "DELETE FROM whatif_eligibility_scenarios WHERE id = ? AND user_id = ?",
            (scenario_id, user_id),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()
