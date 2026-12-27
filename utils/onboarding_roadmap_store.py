import os
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from config import Config
from db.connection import open_sqlite_connection

ONBOARDING_PHASES: Dict[str, Dict[str, Any]] = {
    "days_1_30": {
        "order": 1,
        "label": "Days 1–30 (Setup & Codebase)",
        "focus": "Environment setup, local test suite execution, architecture mapping, and shipping your first merged PR.",
    },
    "days_31_60": {
        "order": 2,
        "label": "Days 31–60 (Feature Ownership)",
        "focus": "End-to-end feature ownership, code reviews, observability/logging, and cross-team design syncs.",
    },
    "days_61_90": {
        "order": 3,
        "label": "Days 61–90 (Impact & PPO Review)",
        "focus": "Quantifying latency/reliability wins, documenting runbooks, and presenting your 1:1 brag-doc for PPO/FTE conversion.",
    },
}

DEFAULT_ONBOARDING_MILESTONES: List[Dict[str, Any]] = [
    {
        "phase_key": "days_1_30",
        "title": "Configure Local Dev Environment, Git SSH Keys & CI Secrets",
        "deliverable_hint": "Run backend/frontend services locally and pass the full unit test suite without manual workarounds.",
        "impact_note": "",
    },
    {
        "phase_key": "days_1_30",
        "title": "Map Core Service Architecture & Request Lifecycle Diagram",
        "deliverable_hint": "Document API entrypoints, database schemas, and queue workers in team onboarding notes.",
        "impact_note": "",
    },
    {
        "phase_key": "days_1_30",
        "title": "Ship First Starter Bug-Fix or Unit-Test Pull Request to Production",
        "deliverable_hint": "Complete PR review cycle, CI checks, and staging verification within Week 2.",
        "impact_note": "",
    },
    {
        "phase_key": "days_1_30",
        "title": "Establish Weekly 1:1 Cadence & 30-Day Alignment with Mentor/Manager",
        "deliverable_hint": "Confirm engineering expectations, code style conventions, and Q1/Q2 team OKRs.",
        "impact_note": "",
    },
    {
        "phase_key": "days_31_60",
        "title": "Own an End-to-End Feature Module from Design Doc to Deployment",
        "deliverable_hint": "Author a concise 1-page technical spec covering API contracts, edge cases, and rollback plan.",
        "impact_note": "",
    },
    {
        "phase_key": "days_31_60",
        "title": "Add Automated Regression Tests & Edge-Case Coverage",
        "deliverable_hint": "Achieve >= 85% test coverage on owned modules and eliminate flaky test paths.",
        "impact_note": "",
    },
    {
        "phase_key": "days_31_60",
        "title": "Actively Review Teammates' PRs & Participate in On-Call Shadowing",
        "deliverable_hint": "Provide constructive code review feedback and inspect production logs/dashboards.",
        "impact_note": "",
    },
    {
        "phase_key": "days_61_90",
        "title": "Deliver a Measurable Performance, Latency, or Reliability Improvement",
        "deliverable_hint": "Benchmark before/after p95 latency, query count, or build duration with concrete metrics.",
        "impact_note": "",
    },
    {
        "phase_key": "days_61_90",
        "title": "Publish Team Runbook / Onboarding Documentation Upgrade",
        "deliverable_hint": "Eliminate setup friction for incoming interns and new hires using lessons from your first 60 days.",
        "impact_note": "",
    },
    {
        "phase_key": "days_61_90",
        "title": "Compile Quantified 90-Day Brag-Doc & Present PPO / FTE Conversion Demo",
        "deliverable_hint": "Summarize merged PRs, owned features, reliability metrics, and next-quarter roadmap for manager review.",
        "impact_note": "",
    },
]


class OnboardingRoadmapError(Exception):
    """Raised when onboarding roadmap milestone inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def get_onboarding_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS onboarding_milestones (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            phase_key TEXT NOT NULL,
            phase_order INTEGER NOT NULL,
            title TEXT NOT NULL,
            deliverable_hint TEXT NOT NULL DEFAULT '',
            impact_note TEXT NOT NULL DEFAULT '',
            is_custom INTEGER NOT NULL DEFAULT 0,
            completed INTEGER NOT NULL DEFAULT 0,
            completed_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_onboarding_user_phase ON onboarding_milestones(user_id, phase_order)"
    )
    return conn


def ensure_onboarding_milestones_seeded(
    user_id: str,
    db_path: Optional[str] = None,
) -> None:
    conn = get_onboarding_db_connection(db_path)
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM onboarding_milestones WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if row and int(row["cnt"]) > 0:
            return

        now_iso = datetime.now(timezone.utc).isoformat()
        for item in DEFAULT_ONBOARDING_MILESTONES:
            pkey = item["phase_key"]
            p_order = int(ONBOARDING_PHASES[pkey]["order"])
            conn.execute(
                """
                INSERT INTO onboarding_milestones (
                    id, user_id, phase_key, phase_order, title,
                    deliverable_hint, impact_note, is_custom,
                    completed, completed_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, '', ?)
                """,
                (
                    f"onb-{uuid.uuid4().hex[:12]}",
                    user_id,
                    pkey,
                    p_order,
                    item["title"],
                    item["deliverable_hint"],
                    item["impact_note"],
                    now_iso,
                ),
            )
        conn.commit()
    finally:
        conn.close()


def _serialize_milestone_row(row: sqlite3.Row) -> Dict[str, Any]:
    item = dict(row)
    pkey = item["phase_key"]
    item["phase_label"] = ONBOARDING_PHASES.get(pkey, {}).get("label", pkey)
    item["is_custom"] = bool(item["is_custom"])
    item["completed"] = bool(item["completed"])
    return item


def get_onboarding_roadmap_state(
    user_id: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_onboarding_milestones_seeded(user_id=user_id, db_path=db_path)
    conn = get_onboarding_db_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM onboarding_milestones
            WHERE user_id = ?
            ORDER BY phase_order ASC, is_custom ASC, rowid ASC
            """,
            (user_id,),
        ).fetchall()
        milestones = [_serialize_milestone_row(r) for r in rows]
    finally:
        conn.close()

    total_count = len(milestones)
    completed_count = sum(1 for m in milestones if m["completed"])
    overall_pct = round((completed_count / total_count) * 100.0, 1) if total_count > 0 else 0.0

    phases_list: List[Dict[str, Any]] = []
    for pkey, meta in sorted(ONBOARDING_PHASES.items(), key=lambda kv: kv[1]["order"]):
        p_items = [m for m in milestones if m["phase_key"] == pkey]
        p_total = len(p_items)
        p_done = sum(1 for m in p_items if m["completed"])
        p_pct = round((p_done / p_total) * 100.0, 1) if p_total > 0 else 0.0
        phases_list.append(
            {
                "phase_key": pkey,
                "order": meta["order"],
                "label": meta["label"],
                "focus": meta["focus"],
                "total_count": p_total,
                "completed_count": p_done,
                "progress_pct": p_pct,
                "milestones": p_items,
            }
        )

    return {
        "summary": {
            "total_milestones": total_count,
            "completed_milestones": completed_count,
            "overall_progress_pct": overall_pct,
            "custom_tasks_count": sum(1 for m in milestones if m["is_custom"]),
        },
        "phases": phases_list,
        "milestones": milestones,
    }


def add_custom_onboarding_milestone(
    user_id: str,
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_onboarding_milestones_seeded(user_id=user_id, db_path=db_path)
    if not isinstance(payload, dict):
        raise OnboardingRoadmapError("Invalid custom task payload.")

    title = str(payload.get("title") or "").strip()
    if not title:
        raise OnboardingRoadmapError("Custom task title is required.")

    phase_key = str(payload.get("phase_key") or "days_31_60").strip().lower()
    if phase_key not in ONBOARDING_PHASES:
        raise OnboardingRoadmapError(
            f"Unsupported onboarding phase '{phase_key}'. "
            f"Valid options: {', '.join(ONBOARDING_PHASES.keys())}."
        )

    deliverable_hint = str(payload.get("deliverable_hint") or "").strip()[:300]
    impact_note = str(payload.get("impact_note") or "").strip()[:500]
    milestone_id = f"onb-{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).isoformat()
    phase_order = int(ONBOARDING_PHASES[phase_key]["order"])

    conn = get_onboarding_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO onboarding_milestones (
                id, user_id, phase_key, phase_order, title,
                deliverable_hint, impact_note, is_custom,
                completed, completed_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, 0, '', ?)
            """,
            (
                milestone_id,
                user_id,
                phase_key,
                phase_order,
                title[:180],
                deliverable_hint,
                impact_note,
                now_iso,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM onboarding_milestones WHERE id = ? AND user_id = ?",
            (milestone_id, user_id),
        ).fetchone()
        return _serialize_milestone_row(row)
    finally:
        conn.close()


def update_onboarding_milestone(
    user_id: str,
    milestone_id: str,
    updates: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_onboarding_milestones_seeded(user_id=user_id, db_path=db_path)
    if not isinstance(updates, dict):
        raise OnboardingRoadmapError("Invalid update payload.")

    conn = get_onboarding_db_connection(db_path)
    try:
        existing = conn.execute(
            "SELECT * FROM onboarding_milestones WHERE id = ? AND user_id = ?",
            (milestone_id, user_id),
        ).fetchone()
        if not existing:
            raise OnboardingRoadmapError("Onboarding milestone not found.", status_code=404)

        completed_val = (
            (1 if bool(updates["completed"]) else 0)
            if "completed" in updates
            else int(existing["completed"])
        )
        impact_note = (
            str(updates["impact_note"]).strip()[:500]
            if "impact_note" in updates
            else existing["impact_note"]
        )
        completed_at = existing["completed_at"]
        if completed_val == 1 and not completed_at:
            completed_at = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        elif completed_val == 0:
            completed_at = ""

        conn.execute(
            """
            UPDATE onboarding_milestones
            SET completed = ?, impact_note = ?, completed_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (completed_val, impact_note, completed_at, milestone_id, user_id),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM onboarding_milestones WHERE id = ? AND user_id = ?",
            (milestone_id, user_id),
        ).fetchone()
        return _serialize_milestone_row(row)
    finally:
        conn.close()


def delete_onboarding_milestone(
    user_id: str,
    milestone_id: str,
    db_path: Optional[str] = None,
) -> bool:
    conn = get_onboarding_db_connection(db_path)
    try:
        cursor = conn.execute(
            "DELETE FROM onboarding_milestones WHERE id = ? AND user_id = ?",
            (milestone_id, user_id),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def render_onboarding_brag_doc_markdown(
    roadmap_state: Dict[str, Any],
    engineer_name: str = "New-Grad / Intern Engineer",
) -> str:
    s = roadmap_state["summary"]
    lines: List[str] = [
        f"# First-90-Days Engineering Onboarding & 1:1 Brag-Doc — {engineer_name}",
        "",
        f"- **Generated At:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- **Overall 90-Day Completion:** **{s['completed_milestones']} / {s['total_milestones']} ({s['overall_progress_pct']}%)**",
        "",
        "## Phase Progress Overview",
        "",
        "| Onboarding Phase | Completed | Progress | Core Focus |",
        "| :--- | :---: | :---: | :--- |",
    ]

    for ph in roadmap_state["phases"]:
        lines.append(
            f"| **{ph['label']}** | {ph['completed_count']}/{ph['total_count']} | {ph['progress_pct']}% | {ph['focus']} |"
        )

    lines.append("")

    for ph in roadmap_state["phases"]:
        lines.extend(
            [
                f"## {ph['label']} — {ph['progress_pct']}% Complete",
                "",
            ]
        )
        for m in ph["milestones"]:
            box = "x" if m["completed"] else " "
            done_tag = f" _(Completed: {m['completed_at']})_" if m["completed"] and m["completed_at"] else ""
            custom_tag = " `[Custom Goal]`" if m["is_custom"] else ""
            lines.append(f"- [{box}] **{m['title']}**{custom_tag}{done_tag}")
            if m.get("deliverable_hint"):
                lines.append(f"  - *Target Deliverable:* {m['deliverable_hint']}")
            if m.get("impact_note"):
                lines.append(f"  - *1:1 Impact & PR Evidence:* **{m['impact_note']}**")
        lines.append("")

    return "\n".join(lines)
