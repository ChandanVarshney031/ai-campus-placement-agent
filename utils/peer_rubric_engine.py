import json
import os
import sqlite3
import uuid
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from config import Config
from db.connection import open_sqlite_connection

RUBRIC_DIMENSIONS: List[Dict[str, Any]] = [
    {
        "id": "problem_clarification",
        "label": "Problem Clarification & Constraints",
        "anchor_low": "Jumped straight into coding without asking about input bounds, duplicates, or empty inputs.",
        "anchor_high": "Proactively clarified constraints, edge inputs, and confirmed expected I/O examples before coding.",
    },
    {
        "id": "algorithmic_approach",
        "label": "Algorithmic Design & Trade-Offs",
        "anchor_low": "Struggled to formulate a working brute-force or optimal strategy.",
        "anchor_high": "Compared brute-force vs. optimal approaches cleanly and justified data structure choices.",
    },
    {
        "id": "edge_cases_testing",
        "label": "Edge-Case Handling & Dry Runs",
        "anchor_low": "Missed boundary conditions (null/empty, single element, overflow) and skipped dry runs.",
        "anchor_high": "Systematically walked through normal and boundary test cases, catching bugs proactively.",
    },
    {
        "id": "code_cleanliness",
        "label": "Code Cleanliness & Modularity",
        "anchor_low": "Cryptic variable names, duplicated logic, or syntax/control-flow errors.",
        "anchor_high": "Idiomatic, modular, readable code with clear helper functions and clean control flow.",
    },
    {
        "id": "complexity_analysis",
        "label": "Time & Space Complexity Analysis",
        "anchor_low": "Unable to state Big-O runtime or auxiliary memory accurately.",
        "anchor_high": "Derived exact worst/average-case time and auxiliary space complexity (including recursion stack).",
    },
    {
        "id": "communication_collaboration",
        "label": "Communication & Hint Receptiveness",
        "anchor_low": "Coded silently for long stretches or ignored interviewer hints.",
        "anchor_high": "Thought aloud clearly at every step and incorporated hints smoothly into the design.",
    },
]

MIN_RATING = 1
MAX_RATING = 5


class PeerRubricError(Exception):
    """Raised when peer mock interview scorecard inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def get_peer_rubric_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS peer_mock_scorecards (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            interviewee_name TEXT NOT NULL,
            interviewer_name TEXT NOT NULL,
            problem_title TEXT NOT NULL,
            round_type TEXT NOT NULL,
            session_date TEXT NOT NULL,
            ratings_json TEXT NOT NULL,
            strengths TEXT NOT NULL DEFAULT '',
            action_items TEXT NOT NULL DEFAULT '',
            total_score INTEGER NOT NULL,
            max_score INTEGER NOT NULL,
            readiness_band TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_peer_mock_scorecards_user ON peer_mock_scorecards(user_id)"
    )
    return conn


def _classify_readiness_band(percentage_score: float) -> str:
    if percentage_score >= 85.0:
        return "Strong Hire Signal — Interview Ready"
    if percentage_score >= 70.0:
        return "Hire / Solid Performance — Polish Minor Gaps"
    if percentage_score >= 55.0:
        return "Borderline — Practice Timed Dry Runs & Complexity"
    return "Needs Foundational Practice — Focus on Action Items"


def normalize_and_score_rubric(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise PeerRubricError("Invalid peer rubric payload.")

    interviewee = str(payload.get("interviewee_name") or "").strip()
    if not interviewee:
        raise PeerRubricError("Interviewee name is required.")

    interviewer = str(payload.get("interviewer_name") or "Peer Partner").strip()
    problem_title = str(payload.get("problem_title") or "").strip()
    if not problem_title:
        raise PeerRubricError("Problem or topic title is required.")

    round_type = str(payload.get("round_type") or "DSA & Problem Solving").strip()
    raw_date = str(payload.get("session_date") or "").strip()
    if raw_date:
        try:
            session_date = date.fromisoformat(raw_date[:10]).isoformat()
        except ValueError as exc:
            raise PeerRubricError("Session date must be formatted as YYYY-MM-DD.") from exc
    else:
        session_date = datetime.now(timezone.utc).date().isoformat()

    raw_ratings = payload.get("ratings") if isinstance(payload.get("ratings"), dict) else {}
    clean_ratings: Dict[str, int] = {}
    dimension_rows: List[Dict[str, Any]] = []

    for dim in RUBRIC_DIMENSIONS:
        did = dim["id"]
        if did not in raw_ratings:
            raise PeerRubricError(f"Rating (1–5) is required for '{dim['label']}'.")
        try:
            val = int(raw_ratings[did])
        except (TypeError, ValueError) as exc:
            raise PeerRubricError(
                f"Rating for '{dim['label']}' must be an integer between {MIN_RATING} and {MAX_RATING}."
            ) from exc

        if not (MIN_RATING <= val <= MAX_RATING):
            raise PeerRubricError(
                f"Rating for '{dim['label']}' must be between {MIN_RATING} and {MAX_RATING} (got {val})."
            )

        clean_ratings[did] = val
        dimension_rows.append(
            {
                "id": did,
                "label": dim["label"],
                "rating": val,
                "max_rating": MAX_RATING,
                "anchor_low": dim["anchor_low"],
                "anchor_high": dim["anchor_high"],
            }
        )

    total_score = sum(clean_ratings.values())
    max_score = len(RUBRIC_DIMENSIONS) * MAX_RATING
    average_rating = round(total_score / len(RUBRIC_DIMENSIONS), 2)
    percentage_score = round((total_score / max_score) * 100.0, 1)
    readiness_band = _classify_readiness_band(percentage_score)

    strengths = str(payload.get("strengths") or "").strip()[:2500]
    action_items = str(payload.get("action_items") or "").strip()[:2500]

    lowest_dims = [d["label"] for d in dimension_rows if d["rating"] <= 2]

    return {
        "interviewee_name": interviewee[:120],
        "interviewer_name": interviewer[:120],
        "problem_title": problem_title[:180],
        "round_type": round_type[:100],
        "session_date": session_date,
        "ratings": clean_ratings,
        "dimensions": dimension_rows,
        "total_score": total_score,
        "max_score": max_score,
        "average_rating": average_rating,
        "percentage_score": percentage_score,
        "readiness_band": readiness_band,
        "strengths": strengths,
        "action_items": action_items,
        "focus_areas": lowest_dims,
    }


def render_shareable_markdown_feedback(scored: Dict[str, Any]) -> str:
    """
    Renders a clean, copy-ready GitHub Flavored Markdown feedback scorecard
    that the peer interviewer can share directly with the interviewee.
    """
    lines: List[str] = [
        f"# Peer Mock Interview Scorecard — {scored['interviewee_name']}",
        "",
        f"- **Problem / Topic:** {scored['problem_title']} ({scored['round_type']})",
        f"- **Peer Interviewer:** {scored['interviewer_name']}",
        f"- **Date:** {scored['session_date']}",
        f"- **Overall Score:** **{scored['total_score']} / {scored['max_score']}** ({scored['percentage_score']:.1f}% | Avg: {scored['average_rating']:.2f}/5.0)",
        f"- **Readiness Verdict:** {scored['readiness_band']}",
        "",
        "## Dimension Breakdown (1–5 Scale)",
        "",
        "| Engineering Dimension | Score | Rating Bar |",
        "| :--- | :---: | :--- |",
    ]

    for dim in scored["dimensions"]:
        r = int(dim["rating"])
        stars = "★" * r + "☆" * (MAX_RATING - r)
        lines.append(f"| {dim['label']} | **{r} / 5** | `{stars}` |")

    lines.extend(["", "## Key Strengths", ""])
    if scored.get("strengths"):
        for ln in scored["strengths"].splitlines():
            clean_ln = ln.strip().lstrip("-•* ").strip()
            if clean_ln:
                lines.append(f"- {clean_ln}")
    else:
        lines.append("- Clear engagement throughout the mock interview session.")

    lines.extend(["", "## Actionable Next Steps", ""])
    if scored.get("action_items"):
        for ln in scored["action_items"].splitlines():
            clean_ln = ln.strip().lstrip("-•* ").strip()
            if clean_ln:
                lines.append(f"- [ ] {clean_ln}")
    elif scored.get("focus_areas"):
        for area in scored["focus_areas"]:
            lines.append(f"- [ ] Practice targeted drills to strengthen **{area}**.")
    else:
        lines.append("- [ ] Attempt a harder follow-up variant under a strict 35-minute timer.")

    lines.append("")
    return "\n".join(lines)


def _serialize_session_row(row: sqlite3.Row) -> Dict[str, Any]:
    raw = dict(row)
    ratings_map = json.loads(raw.pop("ratings_json", "{}"))
    scored = normalize_and_score_rubric(
        {
            "interviewee_name": raw["interviewee_name"],
            "interviewer_name": raw["interviewer_name"],
            "problem_title": raw["problem_title"],
            "round_type": raw["round_type"],
            "session_date": raw["session_date"],
            "ratings": ratings_map,
            "strengths": raw["strengths"],
            "action_items": raw["action_items"],
        }
    )
    scored["id"] = raw["id"]
    scored["created_at"] = raw["created_at"]
    scored["markdown_summary"] = render_shareable_markdown_feedback(scored)
    return scored


def save_peer_rubric_session(
    user_id: str,
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    scored = normalize_and_score_rubric(payload)
    session_id = f"rubric-{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = get_peer_rubric_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO peer_mock_scorecards (
                id, user_id, interviewee_name, interviewer_name, problem_title,
                round_type, session_date, ratings_json, strengths, action_items,
                total_score, max_score, readiness_band, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                user_id,
                scored["interviewee_name"],
                scored["interviewer_name"],
                scored["problem_title"],
                scored["round_type"],
                scored["session_date"],
                json.dumps(scored["ratings"]),
                scored["strengths"],
                scored["action_items"],
                scored["total_score"],
                scored["max_score"],
                scored["readiness_band"],
                now_iso,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM peer_mock_scorecards WHERE id = ? AND user_id = ?",
            (session_id, user_id),
        ).fetchone()
        return _serialize_session_row(row)
    finally:
        conn.close()


def list_peer_rubric_sessions(
    user_id: str,
    db_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    conn = get_peer_rubric_db_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM peer_mock_scorecards
            WHERE user_id = ?
            ORDER BY session_date DESC, created_at DESC
            """,
            (user_id,),
        ).fetchall()
        return [_serialize_session_row(r) for r in rows]
    finally:
        conn.close()


def get_peer_rubric_session_by_id(
    user_id: str,
    session_id: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    conn = get_peer_rubric_db_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM peer_mock_scorecards WHERE id = ? AND user_id = ?",
            (session_id, user_id),
        ).fetchone()
        if not row:
            raise PeerRubricError("Peer mock scorecard session not found.", status_code=404)
        return _serialize_session_row(row)
    finally:
        conn.close()


def delete_peer_rubric_session(
    user_id: str,
    session_id: str,
    db_path: Optional[str] = None,
) -> bool:
    conn = get_peer_rubric_db_connection(db_path)
    try:
        cursor = conn.execute(
            "DELETE FROM peer_mock_scorecards WHERE id = ? AND user_id = ?",
            (session_id, user_id),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()
