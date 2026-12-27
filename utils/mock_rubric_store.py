import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from config import Config
from db.connection import open_sqlite_connection

RUBRIC_DIMENSIONS: Tuple[Dict[str, Any], ...] = (
    {
        "key": "problem_clarification",
        "label": "Problem Clarification & Constraints",
        "weight": 0.15,
        "weight_pct": 15,
        "anchor_1": "Jumps straight into coding without confirming input bounds, nulls, or return formats.",
        "anchor_5": "Clarifies edge cases, data scale (N), invariants, and sample I/O before writing code.",
    },
    {
        "key": "algorithmic_progression",
        "label": "Brute-Force to Optimal Progression",
        "weight": 0.30,
        "weight_pct": 30,
        "anchor_1": "Gets stuck without a working baseline or cannot optimize beyond naive exponential/O(N^2).",
        "anchor_5": "States naive baseline clearly, identifies bottleneck, and derives optimal algorithm cleanly.",
    },
    {
        "key": "edge_case_verification",
        "label": "Edge-Case & Dry-Run Verification",
        "weight": 0.20,
        "weight_pct": 20,
        "anchor_1": "Declares 'done' immediately without tracing empty, single-element, or boundary inputs.",
        "anchor_5": "Proactively dry-runs boundary inputs line-by-line and catches off-by-one bugs before prompt.",
    },
    {
        "key": "complexity_analysis",
        "label": "Time & Space Complexity Analysis",
        "weight": 0.20,
        "weight_pct": 20,
        "anchor_1": "Guesses Big-O incorrectly or ignores recursion stack / auxiliary data structure memory.",
        "anchor_5": "Derives exact tight Time & Auxiliary Space Big-O bounds and discusses trade-offs.",
    },
    {
        "key": "code_modularity",
        "label": "Code Cleanliness, Naming & Modularity",
        "weight": 0.15,
        "weight_pct": 15,
        "anchor_1": "Cryptic single-letter variables, deeply nested blocks, and unhandled null/index guards.",
        "anchor_5": "Idiomatic helper decomposition, descriptive variable names, and clean early-return guards.",
    },
)


class MockRubricError(Exception):
    """Raised when mock interview scorecard inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def get_mock_rubric_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS mock_interview_scorecards (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            problem_title TEXT NOT NULL,
            topic_tag TEXT NOT NULL DEFAULT 'DSA & Algorithms',
            evaluator_mode TEXT NOT NULL DEFAULT 'Self-Evaluation',
            evaluator_name TEXT NOT NULL DEFAULT 'Candidate',
            scores_json TEXT NOT NULL,
            weighted_score_5 REAL NOT NULL,
            readiness_pct REAL NOT NULL,
            verdict_label TEXT NOT NULL,
            weakest_dimension TEXT NOT NULL,
            strengths_note TEXT NOT NULL DEFAULT '',
            action_items TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_mock_rubric_user ON mock_interview_scorecards(user_id, created_at DESC)"
    )
    return conn


def _parse_dimension_score(raw: Any, label: str) -> int:
    try:
        val = int(raw)
    except (TypeError, ValueError) as exc:
        raise MockRubricError(f"Score for '{label}' must be an integer between 1 and 5.") from exc
    if not (1 <= val <= 5):
        raise MockRubricError(f"Score for '{label}' must be between 1 and 5.")
    return val


def compute_weighted_rubric_metrics(raw_scores: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(raw_scores, dict):
        raise MockRubricError("Dimension scores must be provided as an object.")

    parsed_scores: Dict[str, int] = {}
    weighted_sum = 0.0

    for dim in RUBRIC_DIMENSIONS:
        key = dim["key"]
        score_val = _parse_dimension_score(raw_scores.get(key, 3), dim["label"])
        parsed_scores[key] = score_val
        weighted_sum += score_val * float(dim["weight"])

    weighted_score_5 = round(weighted_sum, 2)
    readiness_pct = round((weighted_score_5 / 5.0) * 100.0, 1)

    if weighted_score_5 >= 4.25:
        verdict_label = "Strong Hire / Day-0 Ready"
    elif weighted_score_5 >= 3.5:
        verdict_label = "Hire / Solid Interview Performance"
    elif weighted_score_5 >= 2.75:
        verdict_label = "Leaning Hire — Tighten Edge Cases & Complexity"
    else:
        verdict_label = "Needs Focused Practice Before Live Drives"

    weakest_dim = min(
        RUBRIC_DIMENSIONS,
        key=lambda d: (parsed_scores[d["key"]], -d["weight_pct"]),
    )

    return {
        "scores": parsed_scores,
        "weighted_score_5": weighted_score_5,
        "readiness_pct": readiness_pct,
        "verdict_label": verdict_label,
        "weakest_dimension": weakest_dim["label"],
    }


def _serialize_scorecard_row(row: sqlite3.Row) -> Dict[str, Any]:
    item = dict(row)
    item["scores"] = json.loads(item.pop("scores_json", "{}"))
    return item


def create_mock_interview_scorecard(
    user_id: str,
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise MockRubricError("Invalid mock interview scorecard payload.")

    problem_title = str(payload.get("problem_title") or "").strip()
    if not problem_title:
        raise MockRubricError("Mock interview problem or round title is required.")

    topic_tag = str(payload.get("topic_tag") or "DSA & Algorithms").strip()[:80]
    evaluator_mode = str(payload.get("evaluator_mode") or "Self-Evaluation").strip()[:50]
    evaluator_name = str(payload.get("evaluator_name") or "Candidate").strip()[:80]

    raw_scores = payload.get("scores") if isinstance(payload.get("scores"), dict) else payload
    metrics = compute_weighted_rubric_metrics(raw_scores)

    strengths_note = str(payload.get("strengths_note") or "").strip()[:1000]
    action_items = str(payload.get("action_items") or "").strip()[:1000]

    scorecard_id = f"sc-{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = get_mock_rubric_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO mock_interview_scorecards (
                id, user_id, problem_title, topic_tag, evaluator_mode,
                evaluator_name, scores_json, weighted_score_5, readiness_pct,
                verdict_label, weakest_dimension, strengths_note,
                action_items, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                scorecard_id,
                user_id,
                problem_title[:160],
                topic_tag,
                evaluator_mode,
                evaluator_name,
                json.dumps(metrics["scores"]),
                metrics["weighted_score_5"],
                metrics["readiness_pct"],
                metrics["verdict_label"],
                metrics["weakest_dimension"],
                strengths_note,
                action_items,
                now_iso,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM mock_interview_scorecards WHERE id = ? AND user_id = ?",
            (scorecard_id, user_id),
        ).fetchone()
        return _serialize_scorecard_row(row)
    finally:
        conn.close()


def get_mock_interview_history(
    user_id: str,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    conn = get_mock_rubric_db_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM mock_interview_scorecards
            WHERE user_id = ?
            ORDER BY created_at DESC, rowid DESC
            """,
            (user_id,),
        ).fetchall()
        scorecards = [_serialize_scorecard_row(r) for r in rows]
    finally:
        conn.close()

    total = len(scorecards)
    if total > 0:
        avg_weighted = round(sum(float(s["weighted_score_5"]) for s in scorecards) / total, 2)
        avg_readiness = round(sum(float(s["readiness_pct"]) for s in scorecards) / total, 1)
        best_score = max(float(s["weighted_score_5"]) for s in scorecards)
        latest_verdict = scorecards[0]["verdict_label"]
        latest_focus = scorecards[0]["weakest_dimension"]
    else:
        avg_weighted = 0.0
        avg_readiness = 0.0
        best_score = 0.0
        latest_verdict = "No Sessions Logged Yet"
        latest_focus = "Complete your first 5-dimension rubric evaluation"

    return {
        "summary": {
            "total_sessions": total,
            "avg_weighted_score_5": avg_weighted,
            "avg_readiness_pct": avg_readiness,
            "best_weighted_score_5": best_score,
            "latest_verdict": latest_verdict,
            "latest_focus_area": latest_focus,
        },
        "dimensions": list(RUBRIC_DIMENSIONS),
        "scorecards": scorecards,
    }


def delete_mock_interview_scorecard(
    user_id: str,
    scorecard_id: str,
    db_path: Optional[str] = None,
) -> bool:
    conn = get_mock_rubric_db_connection(db_path)
    try:
        cursor = conn.execute(
            "DELETE FROM mock_interview_scorecards WHERE id = ? AND user_id = ?",
            (scorecard_id, user_id),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def render_mock_rubric_markdown_report(history: Dict[str, Any]) -> str:
    s = history["summary"]
    lines: List[str] = [
        "# Technical Mock Interview Readiness & Peer Feedback Report",
        "",
        f"- **Generated At:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- **Total Mock Sessions Logged:** {s['total_sessions']}",
        f"- **Average Weighted Readiness Score:** **{s['avg_weighted_score_5']} / 5.00 ({s['avg_readiness_pct']}%)**",
        f"- **Best Session Score:** {s['best_weighted_score_5']} / 5.00",
        f"- **Primary Coaching Focus Area:** {s['latest_focus_area']}",
        "",
        "## Weighted 5-Dimension Rubric Weights",
        "",
        "| Dimension | Weight |",
        "| :--- | :---: |",
    ]

    for dim in RUBRIC_DIMENSIONS:
        lines.append(f"| {dim['label']} | {dim['weight_pct']}% |")

    lines.extend(["", "## Session-by-Session Feedback Archive", ""])
    if not history["scorecards"]:
        lines.append("_No mock interview scorecards logged yet._")
        lines.append("")
    else:
        for idx, sc in enumerate(history["scorecards"], start=1):
            scores = sc.get("scores", {})
            lines.extend(
                [
                    "---",
                    "",
                    f"### {idx}. {sc['problem_title']} (`{sc['topic_tag']}`)",
                    f"- **Weighted Score:** **{sc['weighted_score_5']} / 5.00 ({sc['readiness_pct']}%)** — _{sc['verdict_label']}_",
                    f"- **Mode / Evaluator:** {sc['evaluator_mode']} ({sc['evaluator_name']}) | **Date:** {sc['created_at'][:10]}",
                    f"- **Dimension Ratings (1–5):** Clarification `{scores.get('problem_clarification')}/5`, Optimal Progression `{scores.get('algorithmic_progression')}/5`, Edge Cases `{scores.get('edge_case_verification')}/5`, Complexity `{scores.get('complexity_analysis')}/5`, Modularity `{scores.get('code_modularity')}/5`",
                    f"- **Lowest-Scoring Focus Area:** {sc['weakest_dimension']}",
                ]
            )
            if sc.get("strengths_note"):
                lines.append(f"- **What Went Well:** {sc['strengths_note']}")
            if sc.get("action_items"):
                lines.append(f"- **Action Items for Next Mock:** {sc['action_items']}")
            lines.append("")

    return "\n".join(lines)
