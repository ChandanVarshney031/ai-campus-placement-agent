import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List

from config import Config
from db.connection import open_sqlite_connection

ALLOWED_DEMO_RESET_ENVS = frozenset({"development", "dev", "local", "test", "testing"})

DEMO_USER_ID = "demo-user-alex-chen"
DEMO_USER_EMAIL = "alex.chen.demo@example.edu"
DEMO_USER_NAME = "Alex Chen (Demo Account)"
DEMO_ANALYSIS_PREFIX = "demo-"


class DemoResetEnvironmentError(RuntimeError):
    """Raised when demo reset is invoked outside an allowed development/test environment."""


def get_active_environment() -> str:
    raw_env = (
        os.getenv("APP_ENV")
        or os.getenv("FLASK_ENV")
        or getattr(Config, "APP_ENV", "production")
    )
    return str(raw_env).strip().lower()


def assert_demo_reset_allowed() -> str:
    """
    Refuses to run unless the runtime environment is explicitly an allowed
    development or test environment and ALLOW_DEMO_RESET is not disabled.
    """
    active_env = get_active_environment()
    allow_flag = str(
        os.getenv("ALLOW_DEMO_RESET", getattr(Config, "ALLOW_DEMO_RESET", "true"))
    ).strip().lower()

    if allow_flag in ("false", "0", "no", "off"):
        raise DemoResetEnvironmentError(
            "Demo reset is explicitly disabled via ALLOW_DEMO_RESET=false."
        )

    if active_env not in ALLOWED_DEMO_RESET_ENVS:
        raise DemoResetEnvironmentError(
            f"Refusing to run demo reset in environment '{active_env}'. "
            f"Allowed environments: {', '.join(sorted(ALLOWED_DEMO_RESET_ENVS))}."
        )

    return active_env


def _ensure_demo_schema(conn: sqlite3.Connection) -> None:
    """
    Ensures demo isolation tables/columns exist without altering real user records.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS demo_accounts (
            id TEXT PRIMARY KEY,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL,
            university TEXT,
            degree TEXT,
            graduation_year INTEGER,
            is_demo INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS analyses (
            id TEXT PRIMARY KEY,
            company_name TEXT,
            target_role TEXT,
            resume_text TEXT,
            job_description TEXT,
            result_json TEXT,
            is_demo INTEGER NOT NULL DEFAULT 0,
            created_at TEXT
        )
        """
    )

    existing_cols = {
        row[1] for row in conn.execute("PRAGMA table_info(analyses)").fetchall()
    }
    if "is_demo" not in existing_cols:
        conn.execute(
            "ALTER TABLE analyses ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0"
        )
    if "created_at" not in existing_cols:
        conn.execute("ALTER TABLE analyses ADD COLUMN created_at TEXT")


def build_fresh_demo_account(timestamp_iso: str) -> Dict[str, Any]:
    return {
        "id": DEMO_USER_ID,
        "full_name": DEMO_USER_NAME,
        "email": DEMO_USER_EMAIL,
        "university": "University of California, Berkeley",
        "degree": "B.S. Computer Science",
        "graduation_year": 2026,
        "is_demo": 1,
        "created_at": timestamp_iso,
    }


def build_fresh_demo_reports(timestamp_iso: str) -> List[Dict[str, Any]]:
    google_payload = {
        "is_demo": True,
        "demo_banner": "Demo data — simulated placement report for exploration only.",
        "owner_id": DEMO_USER_ID,
        "ats_score": 86,
        "job_match": {
            "match_percentage": 88,
            "matched_keywords": [
                "Python",
                "Distributed Systems",
                "REST APIs",
                "Docker",
                "SQL",
                "Data Structures",
            ],
            "missing_keywords": ["Kubernetes", "gRPC"],
            "resume_changes": [
                "Highlight container orchestration experience alongside Docker deployments.",
                "Quantify p95 latency gains on the distributed task queue project.",
            ],
        },
        "resume_analysis": {
            "summary": "Strong backend and systems foundation with quantified project outcomes.",
            "strengths": [
                "Clear impact metrics across distributed caching and API engineering projects",
                "Well-structured single-column technical resume formatting",
            ],
            "weaknesses": [
                "Limited exposure to Kubernetes production cluster management",
            ],
            "grammar_suggestions": [],
            "formatting_suggestions": [],
        },
        "skill_gaps": [
            {
                "skill": "Kubernetes Orchestration",
                "importance": "High",
                "learning_time": "2 weeks",
                "priority": "High",
                "learning_resource": "Kubernetes Official Interactive Tutorials",
                "project_suggestion": "Deploy a multi-service Flask + Redis app on Minikube with readiness probes.",
            },
            {
                "skill": "gRPC & Protocol Buffers",
                "importance": "Medium",
                "learning_time": "1 week",
                "priority": "Medium",
                "learning_resource": "gRPC Python Quickstart Guide",
                "project_suggestion": "Convert an internal JSON microservice endpoint to Protobuf + gRPC.",
            },
        ],
        "learning_roadmap": [
            {
                "week": "Week 1",
                "estimated_hours": 12,
                "topics": ["Trees, Graphs & Topological Sort", "Time/Space Complexity"],
                "coding_practice": ["LeetCode 207 (Course Schedule)", "LeetCode 208 (Implement Trie)"],
                "mini_projects": ["In-Memory Autocomplete Trie Service"],
                "interview_questions": ["Compare Kahn's algorithm vs DFS cycle detection."],
                "revision_tasks": ["Review graph representation memory trade-offs"],
            },
            {
                "week": "Week 2",
                "estimated_hours": 14,
                "topics": ["Distributed Caching & Consistent Hashing", "Container Orchestration"],
                "coding_practice": ["LeetCode 146 (LRU Cache)", "LeetCode 460 (LFU Cache)"],
                "mini_projects": ["Consistent Hashing Ring Simulator in Python"],
                "interview_questions": ["How do you mitigate cache stampedes under burst traffic?"],
                "revision_tasks": ["Review eviction policies and TTL strategies"],
            },
        ],
        "interview_questions": [
            {
                "category": "Technical",
                "difficulty": "Medium",
                "question": "How does consistent hashing minimize key remapping when scaling cache nodes?",
                "expected_focus": "Virtual nodes, ring topology, and O(K/N) key movement.",
            },
            {
                "category": "Behavioral",
                "difficulty": "Medium",
                "question": "Tell me about a time you debugged a subtle latency bottleneck under load.",
                "expected_focus": "STAR structure with profiling metrics and root-cause verification.",
            },
        ],
        "failed_sections": {},
    }

    amazon_payload = {
        "is_demo": True,
        "demo_banner": "Demo data — simulated placement report for exploration only.",
        "owner_id": DEMO_USER_ID,
        "ats_score": 82,
        "job_match": {
            "match_percentage": 84,
            "matched_keywords": ["Python", "Java", "SQL", "REST APIs", "Git"],
            "missing_keywords": ["AWS DynamoDB", "Event-Driven Architecture"],
            "resume_changes": [
                "Map distributed system reliability bullets to Amazon Leadership Principles (Ownership, Dive Deep).",
            ],
        },
        "resume_analysis": {
            "summary": "Solid full-stack and algorithmic profile aligned with SDE-1 bar.",
            "strengths": [
                "Strong algorithmic problem-solving and clean API design",
            ],
            "weaknesses": [
                "Add cloud-native NoSQL data modeling examples",
            ],
            "grammar_suggestions": [],
            "formatting_suggestions": [],
        },
        "skill_gaps": [
            {
                "skill": "AWS DynamoDB & Single-Table Design",
                "importance": "High",
                "learning_time": "1.5 weeks",
                "priority": "High",
                "learning_resource": "AWS DynamoDB Developer Guide",
                "project_suggestion": "Build an idempotent order-tracking service backed by DynamoDB local.",
            }
        ],
        "learning_roadmap": [
            {
                "week": "Week 1",
                "estimated_hours": 10,
                "topics": ["Amazon Leadership Principles STAR Mapping", "Hash Maps & Heaps"],
                "coding_practice": ["LeetCode 23 (Merge k Sorted Lists)", "LeetCode 295 (Find Median from Data Stream)"],
                "mini_projects": ["Rate-Limited Notification Worker"],
                "interview_questions": ["Describe a situation where you disagreed with a technical design decision."],
                "revision_tasks": ["Prepare 6 crisp STAR stories mapped to Ownership and Bias for Action"],
            }
        ],
        "interview_questions": [
            {
                "category": "Behavioral",
                "difficulty": "Medium",
                "question": "Tell me about a time you took ownership of an issue outside your immediate scope.",
                "expected_focus": "Customer obsession, proactive root-cause fix, and measurable outcome.",
            }
        ],
        "failed_sections": {},
    }

    return [
        {
            "id": "demo-sample-analysis",
            "company_name": "Google",
            "target_role": "Software Development Engineer (SDE-1)",
            "resume_text": (
                "Alex Chen | B.S. Computer Science, UC Berkeley | "
                "Skills: Python, Java, C++, SQL, Docker, Redis, Flask, Git. "
                "Experience: Software Engineering Intern — Built distributed task queue "
                "reducing p95 job latency by 38% across 12,000 jobs/min."
            ),
            "job_description": (
                "Seeking SDE-1 with strong Data Structures, Algorithms, Python/Java, "
                "distributed systems fundamentals, and containerization experience."
            ),
            "result_json": json.dumps(google_payload, ensure_ascii=False),
            "is_demo": 1,
            "created_at": timestamp_iso,
        },
        {
            "id": "demo-sample-analysis-amazon",
            "company_name": "Amazon",
            "target_role": "Software Development Engineer I",
            "resume_text": (
                "Alex Chen | B.S. Computer Science, UC Berkeley | "
                "Skills: Python, Java, SQL, REST APIs, Docker, Redis. "
                "Projects: High-throughput telemetry ingestion pipeline with automated retry handling."
            ),
            "job_description": (
                "Build scalable, fault-tolerant backend microservices on AWS with strong "
                "ownership and customer focus."
            ),
            "result_json": json.dumps(amazon_payload, ensure_ascii=False),
            "is_demo": 1,
            "created_at": timestamp_iso,
        },
    ]


def reset_demo_data(db_path: str | None = None) -> Dict[str, Any]:
    """
    Safely purges ONLY demo records (`is_demo = 1` or `id LIKE 'demo-%'`)
    and seeds a fresh demo account and sample placement reports.
    Real user records (`is_demo = 0` and non-`demo-` IDs) are never touched.
    """
    active_env = assert_demo_reset_allowed()
    target_db = db_path or Config.DATABASE_PATH

    os.makedirs(os.path.dirname(target_db) or ".", exist_ok=True)
    now_iso = datetime.now(timezone.utc).isoformat()

    conn = open_sqlite_connection(target_db)
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        _ensure_demo_schema(conn)

        # Delete strictly demo-scoped rows only
        deleted_accounts = conn.execute(
            "DELETE FROM demo_accounts WHERE is_demo = 1 OR id LIKE ?",
            (f"{DEMO_ANALYSIS_PREFIX}%",),
        ).rowcount

        deleted_analyses = conn.execute(
            "DELETE FROM analyses WHERE is_demo = 1 OR id LIKE ?",
            (f"{DEMO_ANALYSIS_PREFIX}%",),
        ).rowcount

        # Seed fresh demo account
        demo_account = build_fresh_demo_account(now_iso)
        conn.execute(
            """
            INSERT INTO demo_accounts (
                id, full_name, email, university, degree, graduation_year, is_demo, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                demo_account["id"],
                demo_account["full_name"],
                demo_account["email"],
                demo_account["university"],
                demo_account["degree"],
                demo_account["graduation_year"],
                demo_account["is_demo"],
                demo_account["created_at"],
            ),
        )

        # Seed fresh demo sample reports
        demo_reports = build_fresh_demo_reports(now_iso)
        for report in demo_reports:
            conn.execute(
                """
                INSERT INTO analyses (
                    id, company_name, target_role, resume_text, job_description, result_json, is_demo, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report["id"],
                    report["company_name"],
                    report["target_role"],
                    report["resume_text"],
                    report["job_description"],
                    report["result_json"],
                    report["is_demo"],
                    report["created_at"],
                ),
            )

        conn.commit()

        preserved_real_analyses = conn.execute(
            "SELECT COUNT(*) FROM analyses WHERE COALESCE(is_demo, 0) = 0 AND id NOT LIKE ?",
            (f"{DEMO_ANALYSIS_PREFIX}%",),
        ).fetchone()[0]

        return {
            "success": True,
            "environment": active_env,
            "deleted_demo_accounts": deleted_accounts,
            "deleted_demo_reports": deleted_analyses,
            "created_demo_account": {
                "id": demo_account["id"],
                "full_name": demo_account["full_name"],
                "email": demo_account["email"],
            },
            "created_demo_report_ids": [r["id"] for r in demo_reports],
            "preserved_real_analyses_count": preserved_real_analyses,
            "reset_at": now_iso,
        }
    finally:
        conn.close()


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reset and reload development demo account & sample reports safely."
    )
    parser.add_argument(
        "--db-path",
        default=None,
        help="Optional override path to SQLite database (defaults to Config.DATABASE_PATH).",
    )
    args = parser.parse_args(argv)

    try:
        summary = reset_demo_data(db_path=args.db_path)
    except DemoResetEnvironmentError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
