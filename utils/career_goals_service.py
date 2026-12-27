"""
1 / 3 / 5-Year Career Goals & Spoken Answer Outline Service (#2385)
==================================================================
Guides students to plan 1-year, 3-year, and 5-year career goals with prompts
for target role, skills, and learning focus; maps every goal to concrete
preparation roadmap tasks; generates a concise spoken outline for "Where do
you see yourself in five years?"; and keeps all goals private by default.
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

from utils.utc_datetime import utc_now_iso
from db.connection import open_sqlite_connection

VALID_HORIZONS: Tuple[int, ...] = (1, 3, 5)
MAX_ROLE_LEN = 120
MAX_LEARNING_LEN = 400
MAX_NOTES_LEN = 500
MAX_SKILLS = 12

HORIZON_PROMPTS: Dict[int, Dict[str, str]] = {
    1: {
        "horizon_label": "1-Year Goal (Foundation & Delivery)",
        "role_prompt": "What entry-level role or first-year impact do you want (e.g., Backend SDE-1 shipping reliable APIs)?",
        "skills_prompt": "Which 3-5 core technical skills do you want to solidify first (e.g., Python, SQL, REST APIs, PyTest)?",
        "learning_prompt": "What foundational engineering habit or depth do you plan to learn in Year 1 (e.g., production debugging, CI/CD, clean code reviews)?",
    },
    3: {
        "horizon_label": "3-Year Goal (Ownership & Specialization)",
        "role_prompt": "What mid-level ownership scope fits Year 3 (e.g., SDE-2 owning a core service or data pipeline end-to-end)?",
        "skills_prompt": "Which deeper skills will you grow by Year 3 (e.g., Distributed Systems, Redis, Kubernetes, System Design)?",
        "learning_prompt": "What architectural or cross-team learning milestone matters most by Year 3 (e.g., leading design docs, mentoring interns)?",
    },
    5: {
        "horizon_label": "5-Year Goal (Leadership & Long-Term Impact)",
        "role_prompt": "Where do you aim to contribute in 5 years (e.g., Senior/Tech Lead shaping platform reliability or ML systems)?",
        "skills_prompt": "Which strategic or specialist capabilities support that track (e.g., Architecture, Observability, Technical Mentorship)?",
        "learning_prompt": "What broader domain mastery or team-multiplying impact do you want to build over 5 years?",
    },
}

_ROADMAP_TASK_CATALOG: List[Dict[str, Any]] = [
    {
        "keywords": ("python", "java", "c++", "dsa", "algorithm", "coding", "data structures"),
        "task": {
            "id": "rm_dsa_practice",
            "title": "Complete targeted Coding & DSA problem drills",
            "track": "Coding & Problem Solving",
            "url": "/coding-practice",
            "cadence": "3 problems/week",
        },
    },
    {
        "keywords": ("system design", "distributed", "microservices", "architecture", "scalability", "redis", "kafka", "backend"),
        "task": {
            "id": "rm_system_design",
            "title": "Practice System Design blueprints & database indexing labs",
            "track": "Architecture & Backend Depth",
            "url": "/coding-practice/code-review",
            "cadence": "1 architecture case/week",
        },
    },
    {
        "keywords": ("sql", "database", "postgres", "mysql", "sqlite", "data", "analytics"),
        "task": {
            "id": "rm_sql_mastery",
            "title": "Benchmark SQL queries and schema indexing tradeoffs",
            "track": "Data & Storage Engineering",
            "url": "/sql-index-lab",
            "cadence": "2 lab scenarios/week",
        },
    },
    {
        "keywords": ("docker", "kubernetes", "aws", "cloud", "devops", "ci/cd", "linux", "deploy"),
        "task": {
            "id": "rm_cloud_courses",
            "title": "Log & complete structured Cloud/DevOps course milestones",
            "track": "Cloud & Reliability Roadmap",
            "url": "/courses",
            "cadence": "2 modules/week",
        },
    },
    {
        "keywords": ("api", "rest", "flask", "fastapi", "django", "react", "typescript", "javascript", "frontend", "full"),
        "task": {
            "id": "rm_project_build",
            "title": "Ship a quantified end-to-end project & audit code quality",
            "track": "Applied Engineering Portfolio",
            "url": "/resume-builder",
            "cadence": "1 measurable milestone/fortnight",
        },
    },
    {
        "keywords": ("ml", "machine learning", "ai", "nlp", "pytorch", "tensorflow"),
        "task": {
            "id": "rm_ml_track",
            "title": "Complete applied ML course evaluations & model trade-off drills",
            "track": "AI / ML Specialization",
            "url": "/courses",
            "cadence": "2 labs/week",
        },
    },
    {
        "keywords": ("mentor", "lead", "leadership", "communication", "stakeholder", "ownership", "product"),
        "task": {
            "id": "rm_behavioral_stories",
            "title": "Document 3 ownership & leadership stories in STAR format",
            "track": "Behavioral & Managerial Readiness",
            "url": "/interview-history",
            "cadence": "1 refined story/week",
        },
    },
]

_HORIZON_FALLBACK_TASKS: Dict[int, Dict[str, str]] = {
    1: {
        "id": "rm_h1_foundation",
        "title": "Strengthen core CS fundamentals, resume bullets, and mock interview delivery",
        "track": "Year-1 Placement Foundation",
        "url": "/phone-screening",
        "cadence": "Weekly sprint review",
    },
    3: {
        "id": "rm_h3_ownership",
        "title": "Practice architectural code reviews and multi-component debugging scenarios",
        "track": "Year-3 Service Ownership Prep",
        "url": "/coding-practice/code-review",
        "cadence": "Bi-weekly deep dive",
    },
    5: {
        "id": "rm_h5_leadership",
        "title": "Build a repeatable track record via system design, mentoring, and outcome metrics",
        "track": "Year-5 Leadership & Impact Track",
        "url": "/courses",
        "cadence": "Monthly milestone checkpoint",
    },
}


class CareerGoalsError(Exception):
    """Raised when career goal input validation or ownership check fails."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _normalize_horizon(raw_horizon: Any) -> int:
    try:
        h = int(raw_horizon)
    except (TypeError, ValueError) as exc:
        raise CareerGoalsError("Goal horizon must be 1, 3, or 5 years.") from exc
    if h not in VALID_HORIZONS:
        raise CareerGoalsError("Goal horizon must be 1, 3, or 5 years.")
    return h


def _normalize_skills(raw_skills: Any) -> List[str]:
    if isinstance(raw_skills, str):
        items = [part.strip() for part in re.split(r"[,;\n]+", raw_skills) if part.strip()]
    elif isinstance(raw_skills, list):
        items = [str(part).strip() for part in raw_skills if str(part).strip()]
    else:
        items = []

    deduped: List[str] = []
    seen = set()
    for item in items:
        clean = re.sub(r"\s+", " ", item)[:48]
        key = clean.lower()
        if clean and key not in seen:
            seen.add(key)
            deduped.append(clean)
        if len(deduped) >= MAX_SKILLS:
            break

    if not deduped:
        raise CareerGoalsError("Please specify at least one target skill for this goal.")
    return deduped


def _clean_required_text(value: Any, label: str, max_len: int) -> str:
    cleaned = re.sub(r"\s+", " ", str(value or "").strip())
    if len(cleaned) < 3:
        raise CareerGoalsError(f"{label} must be at least 3 characters.")
    if len(cleaned) > max_len:
        raise CareerGoalsError(f"{label} must be {max_len} characters or fewer.")
    return cleaned


def _parse_is_private(raw_val: Any, *, default: bool = True) -> bool:
    if raw_val is None:
        return default
    if isinstance(raw_val, bool):
        return raw_val
    if isinstance(raw_val, (int, float)):
        return bool(raw_val)
    text = str(raw_val).strip().lower()
    if text in ("false", "0", "no", "off", "public"):
        return False
    if text in ("true", "1", "yes", "on", "private"):
        return True
    return default


def suggest_roadmap_tasks(
    *,
    horizon_years: int,
    target_role: str,
    skills: List[str],
    learning_focus: str,
) -> List[Dict[str, str]]:
    """
    Deterministically links a 1/3/5-year career goal to concrete roadmap tasks,
    guaranteeing at least one tailored roadmap action per goal.
    """
    combined = " ".join([target_role, " ".join(skills), learning_focus]).lower()
    suggested: List[Dict[str, str]] = []
    seen_ids = set()

    for entry in _ROADMAP_TASK_CATALOG:
        if any(
            re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", combined)
            for kw in entry["keywords"]
        ):
            t = dict(entry["task"])
            if t["id"] not in seen_ids:
                seen_ids.add(t["id"])
                matched_skill = skills[0] if skills else target_role
                t["why_linked"] = f"Supports your {horizon_years}-year {target_role} goal ({matched_skill})."
                suggested.append(t)
        if len(suggested) >= 3:
            break

    if not suggested:
        fallback = dict(_HORIZON_FALLBACK_TASKS[horizon_years])
        fallback["why_linked"] = f"Core preparation step for your {horizon_years}-year {target_role} milestone."
        suggested.append(fallback)
    elif len(suggested) < 2:
        fallback = dict(_HORIZON_FALLBACK_TASKS[horizon_years])
        if fallback["id"] not in seen_ids:
            fallback["why_linked"] = f"Reinforces your {horizon_years}-year learning focus: {learning_focus[:70]}."
            suggested.append(fallback)

    return suggested


def generate_five_year_answer_outline(goals: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Synthesizes a concise, structured spoken answer outline for the interview
    question "Where do you see yourself in five years?" directly from saved goals.
    Works 100% deterministically without any AI call.
    """
    ordered = sorted(goals, key=lambda g: int(g.get("horizon_years", 99)))
    if not ordered:
        return {
            "has_goals": False,
            "estimated_seconds": 0,
            "sections": [],
            "spoken_outline_bullets": [],
            "concise_script": "",
            "empty_message": "Save at least one 1, 3, or 5-year goal to generate your tailored interview answer outline.",
        }

    by_horizon = {int(g["horizon_years"]): g for g in ordered}
    sections: List[Dict[str, Any]] = []
    bullets: List[str] = []
    script_sentences: List[str] = []

    if 1 in by_horizon:
        g1 = by_horizon[1]
        skills_str = ", ".join(g1["skills"][:3])
        task_title = g1["roadmap_tasks"][0]["title"] if g1.get("roadmap_tasks") else "hands-on execution"
        line = (
            f"Year 1 (Foundation): Contribute quickly as a {g1['target_role']} by deepening {skills_str} "
            f"and focusing on {g1['learning_focus']}."
        )
        sections.append(
            {
                "horizon_years": 1,
                "heading": "1-Year Foundation (Deliver Value Fast)",
                "bullet": line,
                "linked_task": task_title,
            }
        )
        bullets.append(line)
        script_sentences.append(
            f"In my first year, my focus is ramping up quickly as a {g1['target_role']}, "
            f"applying {skills_str} while prioritizing {g1['learning_focus'].rstrip('.')}."
        )

    if 3 in by_horizon:
        g3 = by_horizon[3]
        skills_str = ", ".join(g3["skills"][:3])
        task_title = g3["roadmap_tasks"][0]["title"] if g3.get("roadmap_tasks") else "service ownership"
        line = (
            f"Year 3 (Ownership): Grow into {g3['target_role']}, taking ownership of larger scope using "
            f"{skills_str} and building mastery in {g3['learning_focus']}."
        )
        sections.append(
            {
                "horizon_years": 3,
                "heading": "3-Year Growth (Broaden Ownership)",
                "bullet": line,
                "linked_task": task_title,
            }
        )
        bullets.append(line)
        script_sentences.append(
            f"By year three, I want to grow into {g3['target_role']}, owning end-to-end initiatives "
            f"around {skills_str} and investing in {g3['learning_focus'].rstrip('.')}."
        )

    if 5 in by_horizon:
        g5 = by_horizon[5]
        skills_str = ", ".join(g5["skills"][:3])
        task_title = g5["roadmap_tasks"][0]["title"] if g5.get("roadmap_tasks") else "technical leadership"
        line = (
            f"Year 5 (Impact): Step into {g5['target_role']}, combining {skills_str} with "
            f"{g5['learning_focus']} to multiply team impact."
        )
        sections.append(
            {
                "horizon_years": 5,
                "heading": "5-Year Horizon (Strategic Impact)",
                "bullet": line,
                "linked_task": task_title,
            }
        )
        bullets.append(line)
        script_sentences.append(
            f"Over five years, I aim to progress into {g5['target_role']}, bringing together "
            f"{skills_str} and {g5['learning_focus'].rstrip('.')} to mentor teammates and drive long-term impact."
        )

    closing = "Closing Bridge: Show enthusiasm for growing within the team and tying these steps to current preparation."
    bullets.append(closing)
    script_sentences.append(
        "That progression builds directly on the roadmap milestones I am practicing right now."
    )

    concise_script = " ".join(script_sentences)
    word_count = len(concise_script.split())
    estimated_seconds = max(15, round((word_count / 135.0) * 60.0))

    return {
        "has_goals": True,
        "estimated_seconds": estimated_seconds,
        "word_count": word_count,
        "sections": sections,
        "spoken_outline_bullets": bullets,
        "concise_script": concise_script,
    }


def _get_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS career_horizon_goals (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            horizon_years INTEGER NOT NULL CHECK(horizon_years IN (1, 3, 5)),
            target_role TEXT NOT NULL,
            skills_json TEXT NOT NULL,
            learning_focus TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            is_private INTEGER NOT NULL DEFAULT 1,
            roadmap_tasks_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_career_horizon_student ON career_horizon_goals(student_id, horizon_years)"
    )
    return conn


def _row_to_goal(row: sqlite3.Row) -> Dict[str, Any]:
    skills = json.loads(row["skills_json"] or "[]")
    roadmap_tasks = json.loads(row["roadmap_tasks_json"] or "[]")
    horizon = int(row["horizon_years"])
    return {
        "id": row["id"],
        "student_id": row["student_id"],
        "horizon_years": horizon,
        "horizon_label": HORIZON_PROMPTS[horizon]["horizon_label"],
        "target_role": row["target_role"],
        "skills": skills,
        "learning_focus": row["learning_focus"],
        "notes": row["notes"],
        "is_private": bool(row["is_private"]),
        "roadmap_tasks": roadmap_tasks,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def save_career_goal(
    *,
    student_id: str,
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Creates and saves a 1, 3, or 5-year career goal for `student_id`.
    Goals default to `is_private=True` and automatically attach suggested roadmap tasks.
    """
    owner = str(student_id or "").strip()
    if not owner:
        raise CareerGoalsError("Student identifier is required.", status_code=400)
    if not isinstance(payload, dict):
        raise CareerGoalsError("Invalid goal payload.")

    horizon = _normalize_horizon(payload.get("horizon_years"))
    target_role = _clean_required_text(payload.get("target_role"), "Target role", MAX_ROLE_LEN)
    skills = _normalize_skills(payload.get("skills"))
    learning_focus = _clean_required_text(
        payload.get("learning_focus"),
        "Learning goal",
        MAX_LEARNING_LEN,
    )
    notes = re.sub(r"\s+", " ", str(payload.get("notes") or "").strip())[:MAX_NOTES_LEN]
    is_private = _parse_is_private(payload.get("is_private"), default=True)

    roadmap_tasks = suggest_roadmap_tasks(
        horizon_years=horizon,
        target_role=target_role,
        skills=skills,
        learning_focus=learning_focus,
    )

    goal_id = f"cg_{uuid.uuid4().hex[:12]}"
    now_iso = utc_now_iso()

    conn = _get_db_connection(db_path=db_path)
    try:
        conn.execute(
            """
            INSERT INTO career_horizon_goals (
                id, student_id, horizon_years, target_role, skills_json,
                learning_focus, notes, is_private, roadmap_tasks_json,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                goal_id,
                owner,
                horizon,
                target_role,
                json.dumps(skills),
                learning_focus,
                notes,
                1 if is_private else 0,
                json.dumps(roadmap_tasks),
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM career_horizon_goals WHERE id = ?",
            (goal_id,),
        ).fetchone()
    finally:
        conn.close()

    return _row_to_goal(row)


def list_career_goals(
    student_id: str,
    *,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Lists all career goals owned by `student_id`, ordered 1 -> 3 -> 5 years."""
    owner = str(student_id or "").strip()
    if not owner:
        return []

    conn = _get_db_connection(db_path=db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM career_horizon_goals
            WHERE student_id = ?
            ORDER BY horizon_years ASC, updated_at DESC
            """,
            (owner,),
        ).fetchall()
    finally:
        conn.close()

    return [_row_to_goal(row) for row in rows]


def update_career_goal(
    *,
    student_id: str,
    goal_id: str,
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Updates an existing owned career goal and refreshes linked roadmap tasks."""
    owner = str(student_id or "").strip()
    if not owner:
        raise CareerGoalsError("Student identifier is required.", status_code=400)
    if not isinstance(payload, dict):
        raise CareerGoalsError("Invalid update payload.")

    conn = _get_db_connection(db_path=db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM career_horizon_goals WHERE id = ? AND student_id = ?",
            (str(goal_id).strip(), owner),
        ).fetchone()
        if not existing:
            raise CareerGoalsError("Career goal not found or access denied.", status_code=404)

        current = _row_to_goal(existing)
        horizon = _normalize_horizon(payload.get("horizon_years", current["horizon_years"]))
        target_role = _clean_required_text(
            payload.get("target_role", current["target_role"]),
            "Target role",
            MAX_ROLE_LEN,
        )
        skills = (
            _normalize_skills(payload["skills"])
            if "skills" in payload and payload["skills"] not in (None, "")
            else current["skills"]
        )
        learning_focus = _clean_required_text(
            payload.get("learning_focus", current["learning_focus"]),
            "Learning goal",
            MAX_LEARNING_LEN,
        )
        notes = (
            re.sub(r"\s+", " ", str(payload.get("notes") or "").strip())[:MAX_NOTES_LEN]
            if "notes" in payload
            else current["notes"]
        )
        is_private = _parse_is_private(
            payload.get("is_private"),
            default=current["is_private"],
        )

        roadmap_tasks = suggest_roadmap_tasks(
            horizon_years=horizon,
            target_role=target_role,
            skills=skills,
            learning_focus=learning_focus,
        )
        now_iso = utc_now_iso()

        conn.execute(
            """
            UPDATE career_horizon_goals
            SET horizon_years = ?, target_role = ?, skills_json = ?,
                learning_focus = ?, notes = ?, is_private = ?,
                roadmap_tasks_json = ?, updated_at = ?
            WHERE id = ? AND student_id = ?
            """,
            (
                horizon,
                target_role,
                json.dumps(skills),
                learning_focus,
                notes,
                1 if is_private else 0,
                json.dumps(roadmap_tasks),
                now_iso,
                current["id"],
                owner,
            ),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM career_horizon_goals WHERE id = ? AND student_id = ?",
            (current["id"], owner),
        ).fetchone()
    finally:
        conn.close()

    return _row_to_goal(updated)


def delete_career_goal(
    *,
    student_id: str,
    goal_id: str,
    db_path: Optional[str] = None,
) -> bool:
    """Deletes a career goal belonging to `student_id`."""
    owner = str(student_id or "").strip()
    if not owner:
        return False

    conn = _get_db_connection(db_path=db_path)
    try:
        cur = conn.execute(
            "DELETE FROM career_horizon_goals WHERE id = ? AND student_id = ?",
            (str(goal_id).strip(), owner),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()
