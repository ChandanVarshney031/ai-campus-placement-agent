import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import Config

MILESTONE_CHECKLISTS: List[Dict[str, Any]] = [
    {
        "phase": "Days 1–30: Onboarding & Setup",
        "items": [
            "Complete HR/IT onboarding, dev environment setup, and access requests.",
            "Schedule 15-minute coffee chats with your manager, buddy, and immediate teammates.",
            "Ship your first small bugfix or documentation PR to learn the release pipeline.",
        ],
    },
    {
        "phase": "Days 31–60: First Deliverables & Team Rhythm",
        "items": [
            "Own a scoped feature or ticket end-to-end from design review to production.",
            "Document recurring team workflows or tribal knowledge you had to ask about.",
            "Ask your manager for mid-point feedback on communication and code quality.",
        ],
    },
    {
        "phase": "Days 61–90: Ownership & Probation Review",
        "items": [
            "Present a demo or knowledge-sharing session on a module you worked on.",
            "Compile your 90-day impact brag doc with metrics and PR links.",
            "Complete your probation-review self-assessment and align on Q2 goals.",
        ],
    },
]

WEEKLY_REFLECTION_PROMPTS: List[str] = [
    "What was your biggest win or shipped artifact this week?",
    "What blocked you, and how did you unblock yourself (or who helped)?",
    "What is one codebase/domain concept you want to understand deeper next week?",
]

PROBATION_REVIEW_PREP_KIT: Dict[str, Any] = {
    "checklist": [
        "List 3–5 concrete deliverables with measurable outcomes (latency, bugs fixed, tests added).",
        "Summarize feedback received from code reviews and how you acted on it.",
        "Prepare 2–3 growth goals for the next 6 months.",
    ],
    "brag_doc_template": (
        "1. Key Deliverables: [Feature/Ticket + Link + Impact]\n"
        "2. Collaboration & Reviews: [PRs reviewed, onboarding docs improved]\n"
        "3. Next-Quarter Focus: [Skill or system area to own next]"
    ),
}

ALUMNI_STORIES: List[Dict[str, str]] = [
    {
        "author": "Ananya S. (SDE-1, FinTech)",
        "quote": "I waited too long to ask questions when stuck. Timebox yourself to 30 minutes, then ask with what you already tried.",
    },
    {
        "author": "Rohan K. (Analyst, Product MNC)",
        "quote": "Keeping a weekly brag doc made my 90-day probation review effortless—I had every metric and link ready.",
    },
    {
        "author": "Meera P. (Backend Engineer, SaaS)",
        "quote": "Reading recent PRs and incident postmortems taught me more about team standards than any onboarding slide deck.",
    },
]


def _connect_db(db_path: Optional[str | Path] = None) -> sqlite3.Connection:
    target = Path(db_path or Config.DATABASE_PATH).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def ensure_journal_schema(db_path: Optional[str | Path] = None) -> None:
    conn = _connect_db(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS first_90_days_journal (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id TEXT NOT NULL,
                week_number INTEGER NOT NULL,
                prompt TEXT NOT NULL,
                reflection TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def save_reflection_entry(
    student_id: str,
    week_number: int,
    prompt: str,
    reflection: str,
    db_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    ensure_journal_schema(db_path)
    created_at = datetime.now(timezone.utc).isoformat()
    conn = _connect_db(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO first_90_days_journal (student_id, week_number, prompt, reflection, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (student_id, int(week_number), prompt.strip(), reflection.strip(), created_at),
        )
        conn.commit()
        entry_id = cur.lastrowid
    finally:
        conn.close()

    return {
        "id": entry_id,
        "week_number": int(week_number),
        "prompt": prompt.strip(),
        "reflection": reflection.strip(),
        "created_at": created_at,
    }


def list_reflection_entries(
    student_id: str,
    db_path: Optional[str | Path] = None,
) -> List[Dict[str, Any]]:
    ensure_journal_schema(db_path)
    conn = _connect_db(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, week_number, prompt, reflection, created_at
            FROM first_90_days_journal
            WHERE student_id = ?
            ORDER BY id DESC
            LIMIT 25
            """,
            (student_id,),
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def get_first_90_days_data(student_id: str) -> Dict[str, Any]:
    return {
        "milestones": MILESTONE_CHECKLISTS,
        "prompts": WEEKLY_REFLECTION_PROMPTS,
        "probation_kit": PROBATION_REVIEW_PREP_KIT,
        "alumni_stories": ALUMNI_STORIES,
        "journal": list_reflection_entries(student_id),
    }
