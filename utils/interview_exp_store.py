import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from config import Config
from db.connection import open_sqlite_connection

VALID_DIFFICULTIES: Tuple[str, ...] = ("Easy", "Medium", "Hard")
VALID_VERDICTS: Tuple[str, ...] = ("Selected", "Waitlisted", "Not Selected")

DEFAULT_SEED_EXPERIENCES: List[Dict[str, Any]] = [
    {
        "company_name": "Atlassian",
        "role_title": "SDE-1 (Backend)",
        "drive_year": 2026,
        "difficulty": "Hard",
        "verdict": "Selected",
        "ctc_lpa": 48.0,
        "rounds_summary": "Round 1: 90m HackerRank OA (2 Graph/DP + 1 Rate-Limiter LLD). Round 2: Data Structures & Concurrency (Thread-safe LRU + Token Bucket). Round 3: System Design (Distributed Notification Service). Round 4: Values & Managerial.",
        "questions_asked": [
            "Design a thread-safe sliding-window rate limiter in Python/Java with O(1) amortized cleanup.",
            "Find minimum cost to connect weighted service nodes with K-edge budget constraints.",
            "How do you handle idempotency and dead-letter queues when downstream SMS providers time out?"
        ],
        "prep_tips": "Write clean, modular classes during the LLD round and proactively discuss race conditions and edge cases before coding.",
        "contributor_alias": "CSE Batch '26"
    },
    {
        "company_name": "Barclays",
        "role_title": "Graduate Analyst (BA3)",
        "drive_year": 2026,
        "difficulty": "Medium",
        "verdict": "Selected",
        "ctc_lpa": 14.5,
        "rounds_summary": "Round 1: Aptitude + SQL + 2 Medium Array/String Coding Problems. Round 2: Technical + Resume Deep-Dive (45 mins). Round 3: HR & Situational Behavioral.",
        "questions_asked": [
            "Write a SQL query using DENSE_RANK() to find top 2 earners per department.",
            "Explain ACID properties, database indexing (B+ Trees), and JWT vs. session cookies.",
            "STAR behavioral prompt: Describe a time you resolved a tight project deadline conflict."
        ],
        "prep_tips": "Know every single bullet and architecture trade-off on your resume cold; interviewers spend 20 minutes probing your primary project.",
        "contributor_alias": "IT Batch '26"
    },
    {
        "company_name": "PubMatic",
        "role_title": "Associate Software Engineer",
        "drive_year": 2026,
        "difficulty": "Medium",
        "verdict": "Waitlisted",
        "ctc_lpa": 12.0,
        "rounds_summary": "Round 1: Core CS MCQs (OS, CN, DBMS) + 2 DSA Problems. Round 2: Technical Interview (Trees, Bit Manipulation, HTTP caching).",
        "questions_asked": [
            "Lowest Common Ancestor in a Binary Search Tree and iterative level-order traversal.",
            "Difference between HTTP 301 vs. 302 redirects and ETag conditional caching."
        ],
        "prep_tips": "Revise Computer Networks (HTTP/HTTPS handshake, DNS, TCP congestion control) alongside standard tree/graph traversals.",
        "contributor_alias": "AI&DS Batch '26"
    }
]


class InterviewExperienceError(Exception):
    """Raised when interview experience inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def get_interview_exp_db_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    target_db = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS campus_interview_experiences (
            id TEXT PRIMARY KEY,
            company_name TEXT NOT NULL,
            role_title TEXT NOT NULL,
            drive_year INTEGER NOT NULL,
            difficulty TEXT NOT NULL,
            verdict TEXT NOT NULL,
            ctc_lpa REAL NOT NULL DEFAULT 0.0,
            rounds_summary TEXT NOT NULL,
            questions_json TEXT NOT NULL,
            prep_tips TEXT NOT NULL DEFAULT '',
            contributor_alias TEXT NOT NULL DEFAULT 'Anonymous Candidate',
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_campus_exp_company ON campus_interview_experiences(company_name)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_campus_exp_verdict ON campus_interview_experiences(verdict)"
    )
    return conn


def ensure_seed_experiences(db_path: Optional[str] = None) -> None:
    conn = get_interview_exp_db_connection(db_path)
    try:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM campus_interview_experiences").fetchone()
        if row and int(row["cnt"]) > 0:
            return

        now_iso = datetime.now(timezone.utc).isoformat()
        for item in DEFAULT_SEED_EXPERIENCES:
            conn.execute(
                """
                INSERT INTO campus_interview_experiences (
                    id, company_name, role_title, drive_year, difficulty, verdict,
                    ctc_lpa, rounds_summary, questions_json, prep_tips,
                    contributor_alias, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"exp-{uuid.uuid4().hex[:12]}",
                    item["company_name"],
                    item["role_title"],
                    item["drive_year"],
                    item["difficulty"],
                    item["verdict"],
                    item["ctc_lpa"],
                    item["rounds_summary"],
                    json.dumps(item["questions_asked"]),
                    item["prep_tips"],
                    item["contributor_alias"],
                    now_iso,
                ),
            )
        conn.commit()
    finally:
        conn.close()


def _normalize_difficulty(raw: str) -> str:
    cleaned = (raw or "Medium").strip().title()
    if cleaned not in VALID_DIFFICULTIES:
        raise InterviewExperienceError(
            f"Unsupported difficulty '{raw}'. Valid options: {', '.join(VALID_DIFFICULTIES)}."
        )
    return cleaned


def _normalize_verdict(raw: str) -> str:
    cleaned = " ".join((raw or "Selected").strip().split()).title()
    if cleaned not in VALID_VERDICTS:
        raise InterviewExperienceError(
            f"Unsupported verdict '{raw}'. Valid options: {', '.join(VALID_VERDICTS)}."
        )
    return cleaned


def _parse_questions_list(raw_questions: Any) -> List[str]:
    if isinstance(raw_questions, list):
        items = [str(q).strip() for q in raw_questions if str(q).strip()]
    else:
        items = [
            ln.lstrip("-•*0123456789.) ").strip()
            for ln in str(raw_questions or "").splitlines()
            if ln.strip()
        ]
    if not items:
        raise InterviewExperienceError(
            "Please include at least one interview question asked during the drive."
        )
    return items[:20]


def _serialize_experience_row(row: sqlite3.Row) -> Dict[str, Any]:
    item = dict(row)
    item["questions_asked"] = json.loads(item.pop("questions_json", "[]"))
    return item


def create_interview_experience(
    payload: Dict[str, Any],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_seed_experiences(db_path=db_path)
    if not isinstance(payload, dict):
        raise InterviewExperienceError("Invalid interview experience payload.")

    company_name = str(payload.get("company_name") or "").strip()
    if not company_name:
        raise InterviewExperienceError("Company name is required.")

    role_title = str(payload.get("role_title") or "").strip()
    if not role_title:
        raise InterviewExperienceError("Role title is required (e.g., 'SDE-1' or 'Graduate Analyst').")

    difficulty = _normalize_difficulty(str(payload.get("difficulty") or "Medium"))
    verdict = _normalize_verdict(str(payload.get("verdict") or "Selected"))

    rounds_summary = str(payload.get("rounds_summary") or "").strip()
    if len(rounds_summary) < 15:
        raise InterviewExperienceError(
            "Please provide a brief round-by-round summary (at least 15 characters)."
        )

    questions = _parse_questions_list(payload.get("questions_asked"))

    try:
        drive_year = int(payload.get("drive_year") or 2026)
    except (TypeError, ValueError) as exc:
        raise InterviewExperienceError("Drive year must be a valid integer.") from exc
    if not (2020 <= drive_year <= 2035):
        raise InterviewExperienceError("Drive year must be between 2020 and 2035.")

    try:
        ctc_lpa = round(float(payload.get("ctc_lpa") or 0.0), 2)
    except (TypeError, ValueError) as exc:
        raise InterviewExperienceError("CTC (LPA) must be a numeric value.") from exc
    if not (0.0 <= ctc_lpa <= 200.0):
        raise InterviewExperienceError("CTC (LPA) must be between 0 and 200.")

    prep_tips = str(payload.get("prep_tips") or "").strip()[:1000]
    contributor_alias = str(payload.get("contributor_alias") or "Anonymous Candidate").strip()[:80]

    exp_id = f"exp-{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = get_interview_exp_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO campus_interview_experiences (
                id, company_name, role_title, drive_year, difficulty, verdict,
                ctc_lpa, rounds_summary, questions_json, prep_tips,
                contributor_alias, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                exp_id,
                company_name[:120],
                role_title[:120],
                drive_year,
                difficulty,
                verdict,
                ctc_lpa,
                rounds_summary[:3000],
                json.dumps(questions),
                prep_tips,
                contributor_alias or "Anonymous Candidate",
                now_iso,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM campus_interview_experiences WHERE id = ?",
            (exp_id,),
        ).fetchone()
        return _serialize_experience_row(row)
    finally:
        conn.close()


def search_interview_experiences(
    company_query: str = "",
    role_query: str = "",
    difficulty: str = "all",
    verdict: str = "all",
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_seed_experiences(db_path=db_path)

    clean_diff = (difficulty or "all").strip()
    if clean_diff.lower() != "all":
        clean_diff = _normalize_difficulty(clean_diff)
    else:
        clean_diff = "all"

    clean_verdict = (verdict or "all").strip()
    if clean_verdict.lower() != "all":
        clean_verdict = _normalize_verdict(clean_verdict)
    else:
        clean_verdict = "all"

    conn = get_interview_exp_db_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM campus_interview_experiences ORDER BY created_at DESC, rowid DESC"
        ).fetchall()
        all_items = [_serialize_experience_row(r) for r in rows]
    finally:
        conn.close()

    comp_q = (company_query or "").strip().lower()
    role_q = (role_query or "").strip().lower()

    filtered: List[Dict[str, Any]] = []
    for item in all_items:
        if comp_q and comp_q not in item["company_name"].lower():
            continue
        if role_q and role_q not in item["role_title"].lower():
            continue
        if clean_diff != "all" and item["difficulty"] != clean_diff:
            continue
        if clean_verdict != "all" and item["verdict"] != clean_verdict:
            continue
        filtered.append(item)

    return {
        "total_archive_count": len(all_items),
        "matched_count": len(filtered),
        "summary": {
            "selected": sum(1 for x in all_items if x["verdict"] == "Selected"),
            "waitlisted": sum(1 for x in all_items if x["verdict"] == "Waitlisted"),
            "not_selected": sum(1 for x in all_items if x["verdict"] == "Not Selected"),
        },
        "experiences": filtered,
    }


def delete_interview_experience(
    exp_id: str,
    db_path: Optional[str] = None,
) -> bool:
    conn = get_interview_exp_db_connection(db_path)
    try:
        cursor = conn.execute(
            "DELETE FROM campus_interview_experiences WHERE id = ?",
            (exp_id,),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def export_interview_experiences(
    archive_data: Dict[str, Any],
    export_format: str = "markdown",
) -> Tuple[str, str, str]:
    clean_fmt = (export_format or "markdown").strip().lower()
    experiences = archive_data.get("experiences", [])

    if clean_fmt == "json":
        payload = {
            "schema": "campus-interview-experiences-v1",
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "matched_count": len(experiences),
            "experiences": experiences,
        }
        return (
            json.dumps(payload, indent=2, ensure_ascii=False),
            "application/json; charset=utf-8",
            "campus_interview_experiences.json",
        )

    if clean_fmt in ("md", "markdown"):
        lines: List[str] = [
            "# Campus Placement Interview Experience & Question Bank Archive",
            "",
            f"- **Exported At:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
            f"- **Total Records:** {len(experiences)}",
            "",
        ]
        if not experiences:
            lines.append("_No interview experiences matched the selected filters._")
            lines.append("")
        else:
            for idx, exp in enumerate(experiences, start=1):
                ctc_str = f" | CTC: ₹{exp['ctc_lpa']} LPA" if exp.get("ctc_lpa") else ""
                lines.extend(
                    [
                        "---",
                        "",
                        f"## {idx}. {exp['company_name']} — {exp['role_title']} ({exp['drive_year']})",
                        f"- **Difficulty:** `{exp['difficulty']}` | **Verdict:** `{exp['verdict']}`{ctc_str} | **Logged By:** {exp['contributor_alias']}",
                        "",
                        "### Round-by-Round Structure",
                        exp["rounds_summary"],
                        "",
                        "### Exact Questions Asked",
                    ]
                )
                for q in exp["questions_asked"]:
                    lines.append(f"- {q}")
                if exp.get("prep_tips"):
                    lines.extend(["", "### Candidate Preparation Tips", f"> {exp['prep_tips']}"])
                lines.append("")

        return (
            "\n".join(lines),
            "text/markdown; charset=utf-8",
            "campus_interview_experiences.md",
        )

    raise InterviewExperienceError("Export format must be either 'markdown' or 'json'.")
