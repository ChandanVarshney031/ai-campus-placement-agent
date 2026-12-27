"""
Unified XP & Level Progression Service.
=======================================
Append-only XP ledger across all practice domains with derived balances,
progressive level curve, badge catalog, and decay-free design (XP never expires).
"""

from datetime import datetime, timezone
import json
import math
import uuid
from typing import Any, Dict, List, Optional
from utils.database import get_db_connection

XP_DOMAINS = (
    "DSA & Coding",
    "Aptitude & Reasoning",
    "Mock Interviews & STAR",
    "Group Discussion",
    "Resume & Applications",
)

XP_BADGE_CATALOG: List[Dict[str, Any]] = [
    {"id": "first_steps", "title": "First Steps", "min_xp": 50, "icon": "fa-seedling", "description": "Earned your first 50 XP."},
    {"id": "rising_contender", "title": "Rising Contender", "min_xp": 250, "icon": "fa-bolt", "description": "Reached 250 XP across practice tools."},
    {"id": "domain_specialist", "title": "Domain Specialist", "min_xp": 500, "icon": "fa-medal", "description": "Accumulated 500 XP of sustained practice."},
    {"id": "placement_ready", "title": "Placement Ready", "min_xp": 1000, "icon": "fa-trophy", "description": "Achieved 1,000+ XP across placement preparation."},
]


def _ensure_xp_ledger_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS xp_ledger (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            domain TEXT NOT NULL,
            event_type TEXT NOT NULL,
            xp_amount INTEGER NOT NULL,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


def calculate_level_from_xp(total_xp: int) -> Dict[str, Any]:
    xp = max(0, int(total_xp))
    level = int(math.floor(math.sqrt(xp / 50.0))) + 1
    current_floor = ((level - 1) ** 2) * 50
    next_floor = (level ** 2) * 50
    span = max(1, next_floor - current_floor)
    progress_pct = min(100, int(round(((xp - current_floor) / span) * 100)))
    return {
        "level": level,
        "total_xp": xp,
        "current_level_xp": current_floor,
        "next_level_xp": next_floor,
        "xp_to_next_level": max(0, next_floor - xp),
        "progress_pct": progress_pct,
    }


def record_xp_event(
    student_id: str,
    domain: str,
    event_type: str,
    xp_amount: int,
    metadata: Optional[Dict[str, Any]] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Appends an immutable XP event to the ledger (decay-free)."""
    amt = max(1, int(xp_amount))
    rec_id = f"xp-{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_db_connection(db_path) as conn:
        _ensure_xp_ledger_table(conn)
        conn.execute(
            """
            INSERT INTO xp_ledger (id, student_id, domain, event_type, xp_amount, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (rec_id, student_id.strip(), domain.strip(), event_type.strip(), amt, json.dumps(metadata or {}), now_iso),
        )
        conn.commit()
    return {"id": rec_id, "domain": domain, "event_type": event_type, "xp_amount": amt, "created_at": now_iso}


def get_student_progression(
    student_id: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Derives total XP, level, domain breakdown, and earned badges from the append-only ledger."""
    sid = (student_id or "default_student").strip()
    with get_db_connection(db_path) as conn:
        _ensure_xp_ledger_table(conn)
        rows = conn.execute(
            """
            SELECT id, domain, event_type, xp_amount, created_at
            FROM xp_ledger
            WHERE student_id = ?
            ORDER BY created_at DESC
            """,
            (sid,),
        ).fetchall()

    xp_by_domain: Dict[str, int] = {d: 0 for d in XP_DOMAINS}
    total_xp = 0
    recent_events: List[Dict[str, Any]] = []
    for row in rows:
        r = dict(row)
        amt = int(r.get("xp_amount") or 0)
        total_xp += amt
        dom = r.get("domain") or "DSA & Coding"
        xp_by_domain[dom] = xp_by_domain.get(dom, 0) + amt
        if len(recent_events) < 15:
            recent_events.append(r)

    level_info = calculate_level_from_xp(total_xp)
    badges = [
        {**b, "unlocked": total_xp >= b["min_xp"]}
        for b in XP_BADGE_CATALOG
    ]
    return {
        **level_info,
        "decay_free": True,
        "xp_by_domain": xp_by_domain,
        "badges": badges,
        "recent_events": recent_events,
    }
