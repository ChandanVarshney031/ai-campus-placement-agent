import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from config import Config
from db.connection import open_sqlite_connection

LEADERSHIP_COMPETENCIES: Dict[str, str] = {
    "ownership_bias": "Ownership & Bias for Action",
    "debugging_crisis": "Production Bug & Crisis Resolution",
    "conflict_collaboration": "Cross-Team Conflict & Stakeholder Alignment",
    "ambiguity_delivery": "Delivering Under Ambiguity & Tight Deadlines",
    "mentorship_impact": "Mentorship, Code Quality & Team Multiplier",
}

TARGET_STAR_RATIOS: Dict[str, float] = {
    "situation": 0.20,
    "task": 0.10,
    "action": 0.45,
    "result": 0.25,
}


class StarStoryError(Exception):
    """Raised when STAR story inputs or lookups fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def get_star_story_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS star_stories (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            title TEXT NOT NULL,
            project_context TEXT NOT NULL DEFAULT '',
            competencies_json TEXT NOT NULL,
            situation TEXT NOT NULL,
            task TEXT NOT NULL,
            action TEXT NOT NULL,
            result TEXT NOT NULL,
            total_words INTEGER NOT NULL,
            balance_score INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_star_stories_user ON star_stories(user_id)"
    )
    return conn


def _count_words(text: str) -> int:
    return len([w for w in (text or "").split() if w])


def evaluate_star_word_balance(
    situation: str,
    task: str,
    action: str,
    result: str,
) -> Dict[str, Any]:
    """
    Audits word-count distribution across Situation, Task, Action, and Result:
      - Ideal spoken behavioral story length: 140–280 words (~60–115 seconds).
      - Recommended structural balance: ~20% Situation, ~10% Task, ~45% Action ("I", not just "we"), ~25% Result (quantified).
    """
    counts = {
        "situation": _count_words(situation),
        "task": _count_words(task),
        "action": _count_words(action),
        "result": _count_words(result),
    }
    total_words = sum(counts.values())

    if total_words == 0:
        return {
            "counts": counts,
            "shares_pct": {"situation": 0.0, "task": 0.0, "action": 0.0, "result": 0.0},
            "total_words": 0,
            "estimated_speaking_seconds": 0,
            "balance_score": 0,
            "is_well_balanced": False,
            "coaching_notes": ["Fill in Situation, Task, Action, and Result to check balance."],
        }

    shares = {
        sec: round((cnt / total_words) * 100.0, 1)
        for sec, cnt in counts.items()
    }

    coaching_notes: List[str] = []
    penalty = 0

    if total_words < 110:
        penalty += 15
        coaching_notes.append(
            f"Story is concise ({total_words} words) — expand your concrete technical Actions and quantified Results toward 150–250 words."
        )
    elif total_words > 320:
        penalty += 15
        coaching_notes.append(
            f"Story is lengthy ({total_words} words) — trim background context so spoken delivery stays under 2 minutes."
        )

    if shares["situation"] + shares["task"] > 42.0:
        penalty += 20
        coaching_notes.append(
            f"Background setup (Situation + Task = {shares['situation'] + shares['task']:.1f}%) is heavy — keep setup under 35% so most time highlights your Action."
        )

    if shares["action"] < 35.0:
        penalty += 25
        coaching_notes.append(
            f"Action section is {shares['action']}% (target >= 40%) — detail the specific engineering steps, trade-offs, and debugging actions you personally drove."
        )

    if shares["result"] < 15.0:
        penalty += 20
        coaching_notes.append(
            f"Result section is {shares['result']}% (target >= 20%) — add measurable latency, reliability, or adoption outcomes and what you learned."
        )

    if not coaching_notes:
        coaching_notes.append(
            "Well-balanced STAR structure: crisp context, ownership-heavy Action, and clear Result."
        )

    balance_score = max(0, min(100, 100 - penalty))
    estimated_seconds = max(20, round((total_words / 145.0) * 60))

    return {
        "counts": counts,
        "shares_pct": shares,
        "total_words": total_words,
        "estimated_speaking_seconds": estimated_seconds,
        "balance_score": balance_score,
        "is_well_balanced": balance_score >= 80,
        "coaching_notes": coaching_notes,
    }


def _normalize_competencies(raw_tags: Any) -> List[str]:
    if not isinstance(raw_tags, list):
        return ["ownership_bias"]
    cleaned: List[str] = []
    for tag in raw_tags:
        key = str(tag).strip().lower()
        if key in LEADERSHIP_COMPETENCIES and key not in cleaned:
            cleaned.append(key)
    return cleaned or ["ownership_bias"]


def _normalize_story_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise StarStoryError("Invalid STAR story payload.")

    title = str(payload.get("title") or "").strip()
    if not title:
        raise StarStoryError("Story title is required (e.g., 'Resolving WebSocket Latency Spike').")

    situation = str(payload.get("situation") or "").strip()
    task = str(payload.get("task") or "").strip()
    action = str(payload.get("action") or "").strip()
    result = str(payload.get("result") or "").strip()

    if not all((situation, task, action, result)):
        raise StarStoryError(
            "All four STAR sections (Situation, Task, Action, and Result) are required."
        )

    competencies = _normalize_competencies(payload.get("competencies"))
    balance = evaluate_star_word_balance(situation, task, action, result)

    return {
        "title": title[:140],
        "project_context": str(payload.get("project_context") or "").strip()[:140],
        "competencies": competencies,
        "situation": situation[:2500],
        "task": task[:2000],
        "action": action[:4000],
        "result": result[:2500],
        "balance": balance,
    }


def _serialize_story_row(row: sqlite3.Row) -> Dict[str, Any]:
    raw = dict(row)
    comp_ids = json.loads(raw.pop("competencies_json", "[]"))
    balance = evaluate_star_word_balance(
        raw["situation"],
        raw["task"],
        raw["action"],
        raw["result"],
    )
    return {
        "id": raw["id"],
        "title": raw["title"],
        "project_context": raw["project_context"],
        "competencies": comp_ids,
        "competency_labels": [
            LEADERSHIP_COMPETENCIES.get(c, c) for c in comp_ids
        ],
        "situation": raw["situation"],
        "task": raw["task"],
        "action": raw["action"],
        "result": raw["result"],
        "balance": balance,
        "created_at": raw["created_at"],
        "updated_at": raw["updated_at"],
    }


def create_star_story(
    user_id: str,
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    clean = _normalize_story_payload(payload)
    story_id = f"star-{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = get_star_story_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO star_stories (
                id, user_id, title, project_context, competencies_json,
                situation, task, action, result, total_words, balance_score,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                story_id,
                user_id,
                clean["title"],
                clean["project_context"],
                json.dumps(clean["competencies"]),
                clean["situation"],
                clean["task"],
                clean["action"],
                clean["result"],
                clean["balance"]["total_words"],
                clean["balance"]["balance_score"],
                now_iso,
                now_iso,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM star_stories WHERE id = ? AND user_id = ?",
            (story_id, user_id),
        ).fetchone()
        return _serialize_story_row(row)
    finally:
        conn.close()


def list_star_stories(
    user_id: str,
    competency_filter: str = "all",
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    clean_comp = (competency_filter or "all").strip().lower()
    if clean_comp != "all" and clean_comp not in LEADERSHIP_COMPETENCIES:
        raise StarStoryError(f"Unsupported competency filter '{competency_filter}'.")

    conn = get_star_story_db_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM star_stories
            WHERE user_id = ?
            ORDER BY updated_at DESC
            """,
            (user_id,),
        ).fetchall()
        stories = [_serialize_story_row(r) for r in rows]
    finally:
        conn.close()

    if clean_comp == "all":
        return stories
    return [s for s in stories if clean_comp in s["competencies"]]


def update_star_story(
    user_id: str,
    story_id: str,
    updates: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    conn = get_star_story_db_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM star_stories WHERE id = ? AND user_id = ?",
            (story_id, user_id),
        ).fetchone()
        if not existing:
            raise StarStoryError("STAR story not found.", status_code=404)

        merged = {
            "title": updates.get("title", existing["title"]),
            "project_context": updates.get("project_context", existing["project_context"]),
            "competencies": updates.get(
                "competencies", json.loads(existing["competencies_json"] or "[]")
            ),
            "situation": updates.get("situation", existing["situation"]),
            "task": updates.get("task", existing["task"]),
            "action": updates.get("action", existing["action"]),
            "result": updates.get("result", existing["result"]),
        }
        clean = _normalize_story_payload(merged)
        now_iso = datetime.now(timezone.utc).isoformat()

        conn.execute(
            """
            UPDATE star_stories
            SET title = ?, project_context = ?, competencies_json = ?,
                situation = ?, task = ?, action = ?, result = ?,
                total_words = ?, balance_score = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                clean["title"],
                clean["project_context"],
                json.dumps(clean["competencies"]),
                clean["situation"],
                clean["task"],
                clean["action"],
                clean["result"],
                clean["balance"]["total_words"],
                clean["balance"]["balance_score"],
                now_iso,
                story_id,
                user_id,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM star_stories WHERE id = ? AND user_id = ?",
            (story_id, user_id),
        ).fetchone()
        return _serialize_story_row(row)
    finally:
        conn.close()


def delete_star_story(
    user_id: str,
    story_id: str,
    db_path: Optional[str] = None,
) -> bool:
    conn = get_star_story_db_connection(db_path)
    try:
        cursor = conn.execute(
            "DELETE FROM star_stories WHERE id = ? AND user_id = ?",
            (story_id, user_id),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def render_star_crib_sheet_markdown(stories: List[Dict[str, Any]]) -> str:
    """
    Exports saved behavioral STAR stories into a printable GitHub Flavored
    Markdown interview crib sheet indexed by leadership/ownership competencies.
    """
    lines: List[str] = [
        "# Behavioral Interview STAR Story Crib Sheet",
        "",
        f"- **Generated At:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- **Total Prepared Stories:** {len(stories)}",
        "",
    ]

    if not stories:
        lines.append("_No STAR stories saved yet._")
        lines.append("")
        return "\n".join(lines)

    for idx, story in enumerate(stories, start=1):
        bal = story["balance"]
        comp_str = ", ".join(story["competency_labels"])
        lines.extend(
            [
                "---",
                "",
                f"## {idx}. {story['title']}",
            ]
        )
        if story.get("project_context"):
            lines.append(f"- **Project / Internship Context:** {story['project_context']}")
        lines.extend(
            [
                f"- **Competency Tags:** {comp_str}",
                f"- **Pacing & Structure:** {bal['total_words']} words (~{bal['estimated_speaking_seconds']}s spoken) | Balance Score: **{bal['balance_score']}/100** (S: {bal['shares_pct']['situation']}% / T: {bal['shares_pct']['task']}% / A: {bal['shares_pct']['action']}% / R: {bal['shares_pct']['result']}%)",
                "",
                f"### S — Situation ({bal['counts']['situation']}w)",
                story["situation"],
                "",
                f"### T — Task ({bal['counts']['task']}w)",
                story["task"],
                "",
                f"### A — Action ({bal['counts']['action']}w)",
                story["action"],
                "",
                f"### R — Result ({bal['counts']['result']}w)",
                story["result"],
                "",
            ]
        )

    return "\n".join(lines)
