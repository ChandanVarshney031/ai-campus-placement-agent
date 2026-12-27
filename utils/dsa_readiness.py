import json
import os
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from config import Config
from db.connection import open_sqlite_connection

HIGH_WEIGHT_THRESHOLD_PCT = 14.0
UNDER_PRACTICED_MASTERY_THRESHOLD_PCT = 60.0


class DSATrackerError(Exception):
    """Raised when DSA progress inputs or company weights are invalid."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def load_dsa_weights_catalog(weights_path: Optional[str] = None) -> Dict[str, Any]:
    path = weights_path or os.path.join("data", "company_dsa_weights.json")
    if not os.path.exists(path):
        raise DSATrackerError(f"DSA weights configuration not found at '{path}'.", status_code=500)
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def get_dsa_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS dsa_topic_progress (
            user_id TEXT NOT NULL,
            topic_id TEXT NOT NULL,
            easy_solved INTEGER NOT NULL DEFAULT 0,
            medium_solved INTEGER NOT NULL DEFAULT 0,
            hard_solved INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (user_id, topic_id)
        )
        """
    )
    return conn


def _parse_non_negative_int(value: Any, field_name: str) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise DSATrackerError(f"'{field_name}' must be a non-negative integer.") from exc
    if parsed < 0:
        raise DSATrackerError(f"'{field_name}' cannot be negative.")
    if parsed > 5000:
        raise DSATrackerError(f"'{field_name}' exceeds realistic limit (5000).")
    return parsed


def upsert_topic_progress(
    user_id: str,
    topic_id: str,
    easy_solved: Any,
    medium_solved: Any,
    hard_solved: Any,
    db_path: Optional[str] = None,
    weights_path: Optional[str] = None,
) -> Dict[str, Any]:
    catalog = load_dsa_weights_catalog(weights_path)
    valid_topics = {t["id"] for t in catalog.get("topics", [])}
    clean_topic = (topic_id or "").strip()
    if clean_topic not in valid_topics:
        raise DSATrackerError(
            f"Unknown DSA topic '{topic_id}'. Valid topics: {', '.join(sorted(valid_topics))}."
        )

    easy = _parse_non_negative_int(easy_solved, "easy_solved")
    medium = _parse_non_negative_int(medium_solved, "medium_solved")
    hard = _parse_non_negative_int(hard_solved, "hard_solved")
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = get_dsa_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO dsa_topic_progress (
                user_id, topic_id, easy_solved, medium_solved, hard_solved, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, topic_id) DO UPDATE SET
                easy_solved = excluded.easy_solved,
                medium_solved = excluded.medium_solved,
                hard_solved = excluded.hard_solved,
                updated_at = excluded.updated_at
            """,
            (user_id, clean_topic, easy, medium, hard, now_iso),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "topic_id": clean_topic,
        "easy_solved": easy,
        "medium_solved": medium,
        "hard_solved": hard,
        "updated_at": now_iso,
    }


def save_bulk_topic_progress(
    user_id: str,
    entries: List[Dict[str, Any]],
    db_path: Optional[str] = None,
    weights_path: Optional[str] = None,
) -> int:
    if not isinstance(entries, list):
        raise DSATrackerError("Progress payload must be a list of topic progress objects.")

    updated_count = 0
    for item in entries:
        if not isinstance(item, dict):
            raise DSATrackerError("Each topic entry must be an object.")
        upsert_topic_progress(
            user_id=user_id,
            topic_id=item.get("topic_id", ""),
            easy_solved=item.get("easy_solved", 0),
            medium_solved=item.get("medium_solved", 0),
            hard_solved=item.get("hard_solved", 0),
            db_path=db_path,
            weights_path=weights_path,
        )
        updated_count += 1
    return updated_count


def compute_company_oa_readiness(
    user_id: str,
    company_name: str = "General SDE",
    db_path: Optional[str] = None,
    weights_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Computes:
      1. Per-topic mastery percentage (capped at 100%) using difficulty-weighted points
         (Easy=1.0, Medium=2.5, Hard=4.5) against target benchmarks.
      2. Overall Company-Weighted OA Readiness Score (%) across all DSA topics.
      3. Priority gap flags (`is_under_practiced_high_weight = True`) whenever a topic has
         company weight >= 14% and student mastery < 60%.
    """
    catalog = load_dsa_weights_catalog(weights_path)
    diff_pts = catalog.get("difficulty_points", {"easy": 1.0, "medium": 2.5, "hard": 4.5})
    e_pt = float(diff_pts.get("easy", 1.0))
    m_pt = float(diff_pts.get("medium", 2.5))
    h_pt = float(diff_pts.get("hard", 4.5))

    company_weights_map: Dict[str, Dict[str, float]] = catalog.get("company_weights", {})
    selected_company = (company_name or "General SDE").strip()
    if selected_company not in company_weights_map:
        selected_company = "General SDE"

    weights = company_weights_map[selected_company]

    conn = get_dsa_db_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT topic_id, easy_solved, medium_solved, hard_solved FROM dsa_topic_progress WHERE user_id = ?",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    progress_by_topic: Dict[str, Dict[str, int]] = {
        r["topic_id"]: {
            "easy_solved": int(r["easy_solved"]),
            "medium_solved": int(r["medium_solved"]),
            "hard_solved": int(r["hard_solved"]),
        }
        for r in rows
    }

    topic_rows: List[Dict[str, Any]] = []
    under_practiced_high_weight: List[Dict[str, Any]] = []

    total_weight_sum = 0.0
    weighted_mastery_sum = 0.0
    total_easy = 0
    total_medium = 0
    total_hard = 0

    for topic in catalog.get("topics", []):
        tid = topic["id"]
        counts = progress_by_topic.get(
            tid, {"easy_solved": 0, "medium_solved": 0, "hard_solved": 0}
        )
        easy = counts["easy_solved"]
        medium = counts["medium_solved"]
        hard = counts["hard_solved"]

        total_easy += easy
        total_medium += medium
        total_hard += hard

        t_easy = int(topic.get("target_easy", 10))
        t_med = int(topic.get("target_medium", 10))
        t_hard = int(topic.get("target_hard", 3))

        earned_points = (easy * e_pt) + (medium * m_pt) + (hard * h_pt)
        target_points = max(1.0, (t_easy * e_pt) + (t_med * m_pt) + (t_hard * h_pt))

        mastery_pct = round(min(100.0, (earned_points / target_points) * 100.0), 1)
        weight_pct = float(weights.get(tid, 0.0))

        total_weight_sum += weight_pct
        weighted_mastery_sum += mastery_pct * weight_pct

        is_high_weight = weight_pct >= HIGH_WEIGHT_THRESHOLD_PCT
        is_under_practiced = mastery_pct < UNDER_PRACTICED_MASTERY_THRESHOLD_PCT
        is_priority_gap = is_high_weight and is_under_practiced

        row_data = {
            "topic_id": tid,
            "name": topic["name"],
            "sample_patterns": topic.get("sample_patterns", ""),
            "company_weight_pct": round(weight_pct, 1),
            "easy_solved": easy,
            "medium_solved": medium,
            "hard_solved": hard,
            "total_solved": easy + medium + hard,
            "targets": {
                "easy": t_easy,
                "medium": t_med,
                "hard": t_hard,
            },
            "mastery_pct": mastery_pct,
            "weighted_contribution": round((mastery_pct * weight_pct) / 100.0, 2),
            "is_high_weight": is_high_weight,
            "is_under_practiced_high_weight": is_priority_gap,
        }
        topic_rows.append(row_data)
        if is_priority_gap:
            under_practiced_high_weight.append(row_data)

    overall_readiness_pct = (
        round(weighted_mastery_sum / total_weight_sum, 1) if total_weight_sum > 0 else 0.0
    )

    if overall_readiness_pct >= 80.0:
        readiness_band = "Interview / OA Ready"
    elif overall_readiness_pct >= 55.0:
        readiness_band = "Moderate Readiness — Close High-Weight Gaps"
    else:
        readiness_band = "Foundational Stage — Focus on High-Weight Patterns"

    # Sort priority gaps by highest company weight first
    under_practiced_high_weight.sort(
        key=lambda x: (-x["company_weight_pct"], x["mastery_pct"])
    )

    return {
        "company": selected_company,
        "available_companies": list(company_weights_map.keys()),
        "overall_readiness_pct": overall_readiness_pct,
        "readiness_band": readiness_band,
        "totals": {
            "easy": total_easy,
            "medium": total_medium,
            "hard": total_hard,
            "all": total_easy + total_medium + total_hard,
        },
        "high_weight_threshold_pct": HIGH_WEIGHT_THRESHOLD_PCT,
        "under_practiced_threshold_pct": UNDER_PRACTICED_MASTERY_THRESHOLD_PCT,
        "under_practiced_high_weight_topics": under_practiced_high_weight,
        "topics": topic_rows,
    }
