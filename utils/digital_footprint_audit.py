"""
Digital Footprint Audit Tool.

Privacy-respecting, student-guided audit wizard:
- No scraping of private data: students run manual checks and enter findings.
- Risk-scored report (0-100) across key visibility & privacy categories.
- Prioritized cleanup checklist with completion tracking.
- Re-audit reminders with .ics calendar export.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from db.connection import open_sqlite_connection

AUDIT_CATEGORIES: List[Dict[str, Any]] = [
    {
        "id": "search_results",
        "label": "Search Engine Results",
        "guidance": "Search your full name + college/city in an incognito browser.",
        "checks": [
            "Outdated or embarrassing public posts appear on page 1",
            "Personal phone number or home address is publicly indexed",
            "Old forum/blog accounts with unprofessional handles show up",
        ],
    },
    {
        "id": "github_portfolio",
        "label": "GitHub & Code Portfolios",
        "guidance": "Review your public repositories, commit history, and READMEs.",
        "checks": [
            "API keys, tokens, or .env files committed in public repos",
            "Incomplete/empty pinned repositories without READMEs",
            "Unprofessional commit messages or fork clutter",
        ],
    },
    {
        "id": "linkedin_professional",
        "label": "LinkedIn & Professional Profiles",
        "guidance": "View your LinkedIn profile as a public/recruiter visitor.",
        "checks": [
            "Headline or summary is missing target role keywords",
            "Inconsistent dates or titles compared to resume",
            "Public activity feed shows off-topic or argumentative comments",
        ],
    },
    {
        "id": "social_media_privacy",
        "label": "Social Media Privacy",
        "guidance": "Check privacy settings on Instagram, X/Twitter, Facebook, and Reddit.",
        "checks": [
            "Personal accounts are public with non-professional content",
            "Tagged photos from others are visible without approval",
            "Bio or posts contain polarizing or NSFW material",
        ],
    },
    {
        "id": "email_exposure",
        "label": "Email & Username Hygiene",
        "guidance": "Check if your primary placement email uses a professional format.",
        "checks": [
            "Using an unprofessional email alias for applications",
            "Primary email appears in recent public data breaches",
        ],
    },
]

SEVERITY_WEIGHTS: Dict[str, int] = {
    "critical": 25,
    "high": 15,
    "medium": 8,
    "low": 4,
}

PRIORITY_ORDER: Dict[str, int] = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
}


class DigitalFootprintError(Exception):
    """Domain error with HTTP status code for digital footprint audit operations."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _get_conn() -> sqlite3.Connection:
    conn = open_sqlite_connection()
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS digital_footprint_audits (
            audit_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            findings_json TEXT NOT NULL,
            risk_score INTEGER NOT NULL,
            risk_level TEXT NOT NULL,
            category_scores_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS digital_footprint_checklist (
            item_id TEXT PRIMARY KEY,
            audit_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            priority TEXT NOT NULL,
            action_hint TEXT NOT NULL DEFAULT '',
            completed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS digital_footprint_reminders (
            user_id TEXT PRIMARY KEY,
            cadence_days INTEGER NOT NULL DEFAULT 90,
            next_audit_date TEXT NOT NULL,
            email_opt_in INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    return conn


def _classify_risk_level(score: int) -> str:
    if score >= 70:
        return "Critical"
    if score >= 45:
        return "High"
    if score >= 20:
        return "Moderate"
    return "Low"


def submit_audit_findings(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Accepts student-entered findings from the guided wizard (no scraping),
    computes a risk-scored report, and generates a prioritized cleanup checklist.
    """
    findings = payload.get("findings")
    if not isinstance(findings, list) or len(findings) == 0:
        raise DigitalFootprintError("At least one audit finding is required.", 400)

    valid_categories = {c["id"] for c in AUDIT_CATEGORIES}
    category_scores: Dict[str, int] = {cid: 0 for cid in valid_categories}
    normalized_findings: List[Dict[str, Any]] = []
    checklist_items: List[Dict[str, Any]] = []

    total_risk = 0
    for raw in findings:
        if not isinstance(raw, dict):
            continue
        category = str(raw.get("category") or "search_results").strip().lower()
        if category not in valid_categories:
            category = "search_results"

        issue = str(raw.get("issue") or "").strip()
        if not issue:
            continue

        severity = str(raw.get("severity") or "medium").strip().lower()
        if severity not in SEVERITY_WEIGHTS:
            severity = "medium"

        action_hint = str(raw.get("action_hint") or f"Review and remediate: {issue}").strip()[:300]
        weight = SEVERITY_WEIGHTS[severity]
        total_risk += weight
        category_scores[category] = min(100, category_scores[category] + weight)

        normalized_findings.append(
            {
                "category": category,
                "issue": issue[:250],
                "severity": severity,
                "action_hint": action_hint,
            }
        )
        checklist_items.append(
            {
                "item_id": f"chk-{uuid.uuid4().hex[:10]}",
                "category": category,
                "title": issue[:250],
                "priority": severity,
                "action_hint": action_hint,
            }
        )

    if not normalized_findings:
        raise DigitalFootprintError("No valid findings were provided.", 400)

    risk_score = min(100, total_risk)
    risk_level = _classify_risk_level(risk_score)
    audit_id = f"audit-{uuid.uuid4().hex[:10]}"
    now_iso = _utc_now().isoformat()

    checklist_items.sort(key=lambda x: PRIORITY_ORDER.get(x["priority"], 3))

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO digital_footprint_audits (
                audit_id, user_id, findings_json, risk_score, risk_level,
                category_scores_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                audit_id,
                user_id,
                json.dumps(normalized_findings),
                risk_score,
                risk_level,
                json.dumps(category_scores),
                now_iso,
            ),
        )
        for item in checklist_items:
            conn.execute(
                """
                INSERT INTO digital_footprint_checklist (
                    item_id, audit_id, user_id, category, title, priority,
                    action_hint, completed, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    item["item_id"],
                    audit_id,
                    user_id,
                    item["category"],
                    item["title"],
                    item["priority"],
                    item["action_hint"],
                    now_iso,
                ),
            )
        conn.commit()
    finally:
        conn.close()

    return get_latest_audit_report(user_id)


def get_latest_audit_report(user_id: str) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        row = conn.execute(
            """
            SELECT * FROM digital_footprint_audits
            WHERE user_id = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        if not row:
            return {
                "has_audit": False,
                "risk_score": 0,
                "risk_level": "Low",
                "category_scores": {},
                "findings": [],
                "checklist": [],
            }

        checklist_rows = conn.execute(
            """
            SELECT * FROM digital_footprint_checklist
            WHERE audit_id = ?
            ORDER BY completed ASC, created_at ASC
            """,
            (row["audit_id"],),
        ).fetchall()

        checklist = [
            {
                "item_id": r["item_id"],
                "category": r["category"],
                "title": r["title"],
                "priority": r["priority"],
                "action_hint": r["action_hint"],
                "completed": bool(r["completed"]),
            }
            for r in checklist_rows
        ]
        checklist.sort(key=lambda x: (x["completed"], PRIORITY_ORDER.get(x["priority"], 3)))

        return {
            "has_audit": True,
            "audit_id": row["audit_id"],
            "risk_score": row["risk_score"],
            "risk_level": row["risk_level"],
            "category_scores": json.loads(row["category_scores_json"]),
            "findings": json.loads(row["findings_json"]),
            "checklist": checklist,
            "created_at": row["created_at"],
        }
    finally:
        conn.close()


def toggle_checklist_item(user_id: str, item_id: str, completed: Optional[bool] = None) -> Dict[str, Any]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM digital_footprint_checklist WHERE item_id = ? AND user_id = ?",
            (item_id, user_id),
        ).fetchone()
        if not row:
            raise DigitalFootprintError("Checklist item not found.", 404)

        new_val = (1 if completed else 0) if completed is not None else (0 if row["completed"] else 1)
        conn.execute(
            "UPDATE digital_footprint_checklist SET completed = ? WHERE item_id = ?",
            (new_val, item_id),
        )
        conn.commit()
        return {"item_id": item_id, "completed": bool(new_val)}
    finally:
        conn.close()


def set_reaudit_reminder(user_id: str, cadence_days: int = 90, email_opt_in: bool = False) -> Dict[str, Any]:
    try:
        days = int(cadence_days)
    except (TypeError, ValueError):
        days = 90
    days = max(7, min(365, days))
    next_date = (_utc_now() + timedelta(days=days)).date().isoformat()
    now_iso = _utc_now().isoformat()

    conn = _get_conn()
    try:
        conn.execute(
            """
            INSERT INTO digital_footprint_reminders (
                user_id, cadence_days, next_audit_date, email_opt_in, updated_at
            ) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                cadence_days = excluded.cadence_days,
                next_audit_date = excluded.next_audit_date,
                email_opt_in = excluded.email_opt_in,
                updated_at = excluded.updated_at
            """,
            (user_id, days, next_date, 1 if email_opt_in else 0, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "user_id": user_id,
        "cadence_days": days,
        "next_audit_date": next_date,
        "email_opt_in": bool(email_opt_in),
    }


def get_reaudit_reminder(user_id: str) -> Optional[Dict[str, Any]]:
    conn = _get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM digital_footprint_reminders WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if not row:
            return None
        return {
            "user_id": row["user_id"],
            "cadence_days": row["cadence_days"],
            "next_audit_date": row["next_audit_date"],
            "email_opt_in": bool(row["email_opt_in"]),
            "updated_at": row["updated_at"],
        }
    finally:
        conn.close()


def export_reaudit_ics(user_id: str) -> str:
    reminder = get_reaudit_reminder(user_id)
    next_date = reminder["next_audit_date"] if reminder else (_utc_now() + timedelta(days=90)).date().isoformat()
    dt_str = next_date.replace("-", "")
    dtstamp = _utc_now().strftime("%Y%m%dT%H%M%SZ")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//AI Campus Placement Agent//Digital Footprint Audit//EN",
        "CALSCALE:GREGORIAN",
        "BEGIN:VEVENT",
        f"UID:footprint-reaudit-{user_id}@campus-placement-agent",
        f"DTSTAMP:{dtstamp}",
        f"DTSTART;VALUE=DATE:{dt_str}",
        "SUMMARY:Digital Footprint Re-Audit Reminder",
        "DESCRIPTION:Run your periodic privacy-respecting digital footprint check before placement drives.",
        "STATUS:CONFIRMED",
        "END:VEVENT",
        "END:VCALENDAR",
        "",
    ]
    return "\r\n".join(lines)
