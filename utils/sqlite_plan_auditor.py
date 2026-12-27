import sqlite3
from typing import Any, Dict, List, Optional, Sequence
from db.connection import open_sqlite_connection

PERSISTENT_TABLE_SCHEMAS: Dict[str, List[str]] = {
    "weekly_study_blocks": [
        """
        CREATE TABLE IF NOT EXISTS weekly_study_blocks (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            day_index INTEGER NOT NULL,
            day_name TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            duration_minutes INTEGER NOT NULL,
            track_key TEXT NOT NULL,
            track_label TEXT NOT NULL,
            topic_title TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_weekly_study_user ON weekly_study_blocks(user_id, day_index, start_time)",
    ],
    "onboarding_milestones": [
        """
        CREATE TABLE IF NOT EXISTS onboarding_milestones (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            phase_key TEXT NOT NULL,
            phase_label TEXT NOT NULL,
            title TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Execution',
            completed INTEGER NOT NULL DEFAULT 0,
            impact_note TEXT NOT NULL DEFAULT '',
            is_custom INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_onboarding_user ON onboarding_milestones(user_id, phase_key, created_at)",
    ],
    "mock_interview_scorecards": [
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
        """,
        "CREATE INDEX IF NOT EXISTS idx_mock_rubric_user ON mock_interview_scorecards(user_id, created_at DESC)",
    ],
    "company_eligibility_rules": [
        """
        CREATE TABLE IF NOT EXISTS company_eligibility_rules (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            company_name TEXT NOT NULL,
            role_title TEXT NOT NULL,
            ctc_lpa REAL NOT NULL,
            min_cgpa REAL NOT NULL,
            min_tenth_pct REAL NOT NULL,
            min_twelfth_pct REAL NOT NULL,
            max_active_backlogs INTEGER NOT NULL,
            allowed_branches_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_eligibility_rules_user ON company_eligibility_rules(user_id, created_at DESC)",
    ],
}

PRODUCTION_QUERY_CONTRACTS: List[Dict[str, Any]] = [
    {
        "id": "study_planner_fetch_ordered_timetable",
        "table": "weekly_study_blocks",
        "description": "Fetch user's weekly study blocks ordered by day_index and start_time",
        "sql": "SELECT * FROM weekly_study_blocks WHERE user_id = ? ORDER BY day_index ASC, start_time ASC",
        "params": ("user-audit-01",),
    },
    {
        "id": "study_planner_lookup_single_block",
        "table": "weekly_study_blocks",
        "description": "Lookup single study block by primary key id and session user_id",
        "sql": "SELECT * FROM weekly_study_blocks WHERE id = ? AND user_id = ?",
        "params": ("blk-001", "user-audit-01"),
    },
    {
        "id": "onboarding_fetch_phase_milestones",
        "table": "onboarding_milestones",
        "description": "Fetch user's 30/60/90-day onboarding milestones ordered by phase_key and created_at",
        "sql": "SELECT * FROM onboarding_milestones WHERE user_id = ? ORDER BY phase_key ASC, created_at ASC",
        "params": ("user-audit-01",),
    },
    {
        "id": "onboarding_lookup_single_milestone",
        "table": "onboarding_milestones",
        "description": "Lookup single onboarding milestone by id and user_id",
        "sql": "SELECT * FROM onboarding_milestones WHERE id = ? AND user_id = ?",
        "params": ("ms-001", "user-audit-01"),
    },
    {
        "id": "mock_rubric_fetch_history_desc",
        "table": "mock_interview_scorecards",
        "description": "Fetch user's mock interview scorecards ordered by created_at DESC",
        "sql": "SELECT * FROM mock_interview_scorecards WHERE user_id = ? ORDER BY created_at DESC",
        "params": ("user-audit-01",),
    },
    {
        "id": "mock_rubric_lookup_single_scorecard",
        "table": "mock_interview_scorecards",
        "description": "Lookup single mock interview scorecard by id and user_id",
        "sql": "SELECT * FROM mock_interview_scorecards WHERE id = ? AND user_id = ?",
        "params": ("sc-001", "user-audit-01"),
    },
    {
        "id": "eligibility_fetch_user_rules",
        "table": "company_eligibility_rules",
        "description": "Fetch user-defined campus eligibility rules ordered by created_at DESC",
        "sql": "SELECT * FROM company_eligibility_rules WHERE user_id = ? ORDER BY created_at DESC",
        "params": ("user-audit-01",),
    },
]


class SqlitePlanAuditorError(Exception):
    """Raised when SQLite query-plan auditor inputs are invalid."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _seed_minimal_statistics_rows(conn: sqlite3.Connection) -> None:
    """
    Seeds representative rows and runs ANALYZE so SQLite's query planner
    evaluates realistic index selectivity rather than empty-table shortcuts.
    """
    if _table_exists(conn, "weekly_study_blocks"):
        rows = [
            (
                f"blk-{i:03d}",
                f"user-audit-{(i % 5) + 1:02d}",
                i % 7,
                "Monday",
                f"{10 + (i % 8):02d}:00",
                f"{11 + (i % 8):02d}:00",
                60,
                "dsa",
                "DSA & Coding Patterns",
                "Sliding Window",
                0,
                f"2026-12-0{(i % 9) + 1}T10:00:00Z",
            )
            for i in range(1, 101)
        ]
        conn.executemany(
            "INSERT OR IGNORE INTO weekly_study_blocks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )

    if _table_exists(conn, "onboarding_milestones"):
        rows = [
            (
                f"ms-{i:03d}",
                f"user-audit-{(i % 5) + 1:02d}",
                f"days_{(i % 3) * 30 + 1}_{(i % 3 + 1) * 30}",
                "Days 1-30",
                f"Milestone {i}",
                "Setup",
                0,
                "",
                0,
                f"2026-12-0{(i % 9) + 1}T10:00:00Z",
            )
            for i in range(1, 101)
        ]
        conn.executemany(
            "INSERT OR IGNORE INTO onboarding_milestones VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )

    if _table_exists(conn, "mock_interview_scorecards"):
        rows = [
            (
                f"sc-{i:03d}",
                f"user-audit-{(i % 5) + 1:02d}",
                f"Problem {i}",
                "DSA",
                "Self",
                "Candidate",
                "{}",
                4.0,
                80.0,
                "Hire",
                "Edge Cases",
                "",
                "",
                f"2026-12-0{(i % 9) + 1}T10:00:00Z",
            )
            for i in range(1, 101)
        ]
        conn.executemany(
            "INSERT OR IGNORE INTO mock_interview_scorecards VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )

    if _table_exists(conn, "company_eligibility_rules"):
        rows = [
            (
                f"el-{i:03d}",
                f"user-audit-{(i % 5) + 1:02d}",
                f"Company {i}",
                "SDE-1",
                12.0,
                7.5,
                70.0,
                70.0,
                0,
                '["CSE"]',
                f"2026-12-0{(i % 9) + 1}T10:00:00Z",
            )
            for i in range(1, 101)
        ]
        conn.executemany(
            "INSERT OR IGNORE INTO company_eligibility_rules VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )

    conn.commit()
    conn.execute("ANALYZE;")


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def explain_single_query(
    conn: sqlite3.Connection,
    query_contract: Dict[str, Any],
    forbid_temp_btree: bool = True,
) -> Dict[str, Any]:
    """
    Runs `EXPLAIN QUERY PLAN` for a single production SQL statement and checks
    whether any step triggers a full table `SCAN` or `USE TEMP B-TREE`.
    """
    qid = str(query_contract.get("id") or "unnamed_query")
    table_name = str(query_contract.get("table") or "unknown_table")
    sql = str(query_contract.get("sql") or "").strip()
    params = tuple(query_contract.get("params") or ())

    if not sql:
        raise SqlitePlanAuditorError(f"Query contract '{qid}' has an empty SQL statement.")

    try:
        raw_steps = conn.execute("EXPLAIN QUERY PLAN " + sql, params).fetchall()
    except sqlite3.Error as exc:
        raise SqlitePlanAuditorError(f"Failed to explain query '{qid}': {exc}") from exc

    steps: List[Dict[str, Any]] = []
    has_full_scan = False
    has_temp_btree = False
    uses_index = False

    for row in raw_steps:
        detail = str(row[3])
        upper = detail.upper()

        if "USING COVERING INDEX" in upper:
            op_type = "SEARCH USING COVERING INDEX"
            uses_index = True
        elif "USING INDEX" in upper or "USING PRIMARY KEY" in upper or "USING INTEGER PRIMARY KEY" in upper:
            op_type = "SEARCH USING INDEX"
            uses_index = True
        elif "SEARCH" in upper:
            op_type = "SEARCH"
            uses_index = True
        elif "SCAN" in upper:
            op_type = "SCAN"
            has_full_scan = True
        elif "TEMP B-TREE" in upper:
            op_type = "USE TEMP B-TREE"
            has_temp_btree = True
        else:
            op_type = "OTHER"

        steps.append(
            {
                "id": int(row[0]),
                "parent": int(row[1]),
                "detail": detail,
                "operation_type": op_type,
            }
        )

    violations: List[str] = []
    if has_full_scan:
        violations.append(
            f"Query '{qid}' on table '{table_name}' triggers a full table SCAN without an index."
        )
    if forbid_temp_btree and has_temp_btree:
        violations.append(
            f"Query '{qid}' on table '{table_name}' allocates a temporary B-Tree (USE TEMP B-TREE)."
        )

    return {
        "id": qid,
        "table": table_name,
        "description": str(query_contract.get("description") or ""),
        "sql": sql,
        "passed": len(violations) == 0,
        "has_full_scan": has_full_scan,
        "has_temp_btree": has_temp_btree,
        "uses_index": uses_index,
        "steps": steps,
        "violations": violations,
    }


def audit_persistent_sqlite_query_plans(
    schemas: Optional[Dict[str, Sequence[str]]] = None,
    query_contracts: Optional[Sequence[Dict[str, Any]]] = None,
    forbid_temp_btree: bool = True,
    seed_stats_rows: bool = True,
) -> Dict[str, Any]:
    """
    Provisions an isolated `:memory:` SQLite instance with all persistent table
    DDLs and indexes, inspects every production query via `EXPLAIN QUERY PLAN`,
    and returns a structured CI pass/fail audit report.
    """
    active_schemas = schemas if schemas is not None else PERSISTENT_TABLE_SCHEMAS
    active_queries = list(
        query_contracts if query_contracts is not None else PRODUCTION_QUERY_CONTRACTS
    )

    if not active_schemas:
        raise SqlitePlanAuditorError("At least one persistent table schema must be provided.")
    if not active_queries:
        raise SqlitePlanAuditorError("At least one production query contract must be provided.")

    conn = open_sqlite_connection(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        for table_name, ddl_list in active_schemas.items():
            for ddl in ddl_list:
                try:
                    conn.execute(ddl)
                except sqlite3.Error as exc:
                    raise SqlitePlanAuditorError(
                        f"Failed to execute DDL for table '{table_name}': {exc}"
                    ) from exc
        conn.commit()

        if seed_stats_rows:
            _seed_minimal_statistics_rows(conn)

        query_reports: List[Dict[str, Any]] = []
        all_violations: List[Dict[str, Any]] = []

        for qc in active_queries:
            q_rep = explain_single_query(
                conn=conn,
                query_contract=qc,
                forbid_temp_btree=forbid_temp_btree,
            )
            query_reports.append(q_rep)
            for msg in q_rep["violations"]:
                all_violations.append(
                    {
                        "query_id": q_rep["id"],
                        "table": q_rep["table"],
                        "detail": msg,
                    }
                )
    finally:
        conn.close()

    return {
        "tables_audited": sorted(active_schemas.keys()),
        "tables_count": len(active_schemas),
        "queries_audited": len(query_reports),
        "violations_count": len(all_violations),
        "passed": len(all_violations) == 0,
        "violations": all_violations,
        "queries": query_reports,
    }


def render_sqlite_plan_audit_text(report: Dict[str, Any]) -> str:
    badge = "PASS" if report["passed"] else "FAIL"
    lines: List[str] = [
        f"=== Persistent SQLite EXPLAIN QUERY PLAN Audit [{badge}] ===",
        f"Tables Audited   : {report['tables_count']} ({', '.join(report['tables_audited'])})",
        f"Queries Audited  : {report['queries_audited']}",
        f"Violations Found : {report['violations_count']}",
        "",
        "Query Plan Summary:",
    ]

    for q in report["queries"]:
        mark = "[OK]  " if q["passed"] else "[FAIL]"
        plan_summary = " -> ".join(s["detail"] for s in q["steps"])
        lines.append(f"  {mark} {q['id']} ({q['table']}): {plan_summary}")

    if report["violations"]:
        lines.extend(["", "Violations:"])
        for v in report["violations"]:
            lines.append(f"  - [{v['table']}] {v['detail']}")

    return "\n".join(lines)
