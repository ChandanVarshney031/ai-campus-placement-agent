#!/usr/bin/env python3
"""Audit EXPLAIN QUERY PLAN and benchmark user-scoped SQLite queries (#3401).

Seeds a representative temporary SQLite database with multi-user rows across all
user-scoped tables, runs ``EXPLAIN QUERY PLAN`` for the main application and
cleanup/export queries, and reports any query whose execution plan performs a
full table scan (``SCAN <table>`` without an index). Also measures query execution
timings for before/after index comparisons.
"""

from __future__ import annotations

import argparse
import dataclasses
import importlib.util
import json
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import time
import types
from typing import Any, Iterable, Sequence

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Allow standalone execution without python-dotenv installed.
if "dotenv" not in sys.modules and importlib.util.find_spec("dotenv") is None:
    _dotenv_stub = types.ModuleType("dotenv")
    _dotenv_stub.load_dotenv = lambda *args, **kwargs: False
    sys.modules["dotenv"] = _dotenv_stub

from db.migrations import run_migrations  # noqa: E402

DEFAULT_ROWS_PER_USER = 50
DEFAULT_USER_COUNT = 40  # 2,000 rows per seeded table -> deterministic SCAN vs SEARCH divergence
TARGET_STUDENT = "user_0001"
TARGET_ANALYSIS = "ana_0001"
TARGET_APP = "app_0001"
TARGET_COMPANY = "CompanyA"
TARGET_GROUP = "grp_0001"

_SCAN_RE = re.compile(r"^SCAN\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s|$)")


@dataclasses.dataclass(frozen=True)
class AuditedQuery:
    """Definition of a user-scoped query audited with EXPLAIN QUERY PLAN."""

    name: str
    table: str
    sql: str
    params: tuple[Any, ...]


MAIN_USER_QUERIES: tuple[AuditedQuery, ...] = (
    # Core user & auth tables
    AuditedQuery(
        "users_by_id",
        "users",
        "SELECT * FROM users WHERE id = ?",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "auth_sessions_active",
        "auth_sessions",
        "SELECT * FROM auth_sessions WHERE user_id = ? AND revoked_at IS NULL ORDER BY last_seen_at DESC",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "email_verification_tokens_by_user",
        "email_verification_tokens",
        "SELECT * FROM email_verification_tokens WHERE user_id = ? AND used_at IS NULL ORDER BY created_at DESC LIMIT 1",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "password_reset_tokens_invalidate_user",
        "password_reset_tokens",
        "UPDATE password_reset_tokens SET used_at = CURRENT_TIMESTAMP WHERE user_id = ? AND used_at IS NULL",
        (TARGET_STUDENT,),
    ),
    # Analyses & comparison tables
    AuditedQuery(
        "analyses_by_student_company",
        "analyses",
        "SELECT * FROM analyses WHERE student_id = ? AND company_name = ? ORDER BY version_number ASC, created_at ASC",
        (TARGET_STUDENT, TARGET_COMPANY),
    ),
    AuditedQuery(
        "analyses_by_student_created",
        "analyses",
        "SELECT * FROM analyses WHERE student_id = ? ORDER BY created_at DESC LIMIT 20",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "batch_comparisons_by_student_created",
        "batch_comparisons",
        "SELECT * FROM batch_comparisons WHERE student_id = ? ORDER BY created_at DESC",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "analysis_annotations_owner",
        "analysis_annotations",
        "SELECT * FROM analysis_annotations WHERE student_id = ? AND analysis_id = ? ORDER BY updated_at DESC",
        (TARGET_STUDENT, TARGET_ANALYSIS),
    ),
    AuditedQuery(
        "analysis_cache_by_student",
        "analysis_cache",
        "DELETE FROM analysis_cache WHERE student_id = ?",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "analysis_section_feedback_by_user",
        "analysis_section_feedback",
        "SELECT * FROM analysis_section_feedback WHERE user_id = ?",
        (TARGET_STUDENT,),
    ),
    # Applications & contacts
    AuditedQuery(
        "job_applications_by_student_status",
        "job_applications",
        "SELECT * FROM job_applications WHERE student_id = ? AND status = ? ORDER BY created_at DESC",
        (TARGET_STUDENT, "Applied"),
    ),
    AuditedQuery(
        "job_applications_by_student_date",
        "job_applications",
        "SELECT * FROM job_applications WHERE student_id = ? ORDER BY application_date DESC, created_at DESC",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "job_application_contacts_by_app_student",
        "job_application_contacts",
        "SELECT * FROM job_application_contacts WHERE application_id = ? AND student_id = ? ORDER BY created_at ASC",
        (TARGET_APP, TARGET_STUDENT),
    ),
    AuditedQuery(
        "job_application_contacts_by_student",
        "job_application_contacts",
        "DELETE FROM job_application_contacts WHERE student_id = ?",
        (TARGET_STUDENT,),
    ),
    # Reports & sharing
    AuditedQuery(
        "shared_reports_by_student_analysis_active",
        "shared_reports",
        "SELECT * FROM shared_reports WHERE analysis_id = ? AND student_id = ? AND is_active = 1 ORDER BY created_at DESC",
        (TARGET_ANALYSIS, TARGET_STUDENT),
    ),
    AuditedQuery(
        "secure_shared_reports_by_student_analysis",
        "secure_shared_reports",
        "SELECT * FROM secure_shared_reports WHERE student_id = ? AND analysis_id = ? ORDER BY created_at DESC",
        (TARGET_STUDENT, TARGET_ANALYSIS),
    ),
    # Interviews, coding, practice, streaks, roadmap
    AuditedQuery(
        "bookmarked_interview_questions_practiced",
        "bookmarked_interview_questions",
        "SELECT * FROM bookmarked_interview_questions WHERE student_id = ? AND is_practiced = 1 ORDER BY created_at DESC",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "coding_submissions_by_student",
        "coding_submissions",
        "SELECT * FROM coding_submissions WHERE student_id = ? ORDER BY submitted_at DESC LIMIT 20",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "preparation_calendar_events_upcoming",
        "preparation_calendar_events",
        "SELECT * FROM preparation_calendar_events WHERE student_id = ? AND completed = 0 ORDER BY event_date ASC",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "preparation_activity_log_recent",
        "preparation_activity_log",
        "SELECT * FROM preparation_activity_log WHERE student_id = ? ORDER BY activity_date DESC, created_at DESC LIMIT 30",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "roadmap_task_progress_by_student_analysis",
        "roadmap_task_progress",
        "SELECT * FROM roadmap_task_progress WHERE student_id = ? AND analysis_id = ?",
        (TARGET_STUDENT, TARGET_ANALYSIS),
    ),
    AuditedQuery(
        "student_courses_by_student",
        "student_courses",
        "SELECT * FROM student_courses WHERE student_id = ? ORDER BY updated_at DESC",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "student_learning_resource_progress_by_user",
        "student_learning_resource_progress",
        "SELECT * FROM student_learning_resource_progress WHERE user_id = ?",
        (TARGET_STUDENT,),
    ),
    # Peer accountability & Q&A community tables
    AuditedQuery(
        "peer_group_goals_by_creator",
        "peer_group_goals",
        "SELECT * FROM peer_group_goals WHERE created_by_student_id = ?",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "placement_qa_questions_by_author",
        "placement_qa_questions",
        "SELECT * FROM placement_qa_questions WHERE author_user_id = ? ORDER BY created_at DESC",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "placement_qa_answers_by_author",
        "placement_qa_answers",
        "SELECT * FROM placement_qa_answers WHERE author_user_id = ? ORDER BY created_at DESC",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "placement_qa_votes_by_voter",
        "placement_qa_votes",
        "DELETE FROM placement_qa_votes WHERE voter_user_id = ?",
        (TARGET_STUDENT,),
    ),
    AuditedQuery(
        "placement_qa_reports_by_reporter",
        "placement_qa_reports",
        "DELETE FROM placement_qa_reports WHERE reporter_user_id = ?",
        (TARGET_STUDENT,),
    ),
    # Observability / telemetry user column
    AuditedQuery(
        "deprecated_api_metrics_by_user",
        "deprecated_api_metrics",
        "SELECT * FROM deprecated_api_metrics WHERE user_id = ? ORDER BY timestamp DESC LIMIT 20",
        (TARGET_STUDENT,),
    ),
)


@dataclasses.dataclass(frozen=True)
class QueryPlanFinding:
    """EXPLAIN QUERY PLAN result and optional benchmark timing for one query."""

    name: str
    table: str
    sql: str
    plan_steps: tuple[str, ...]
    scanned_tables: tuple[str, ...]
    elapsed_ms: float | None = None

    @property
    def uses_table_scan(self) -> bool:
        """Return True when the plan performs at least one unindexed SCAN."""
        return bool(self.scanned_tables)


@dataclasses.dataclass(frozen=True)
class QueryPlanAuditReport:
    """Aggregate report across all audited user-scoped queries."""

    total_queries: int
    scan_count: int
    indexed_count: int
    total_elapsed_ms: float
    findings: tuple[QueryPlanFinding, ...]

    @property
    def unindexed_findings(self) -> tuple[QueryPlanFinding, ...]:
        """Return only queries that triggered an unindexed SCAN."""
        return tuple(f for f in self.findings if f.uses_table_scan)

    @property
    def exit_code(self) -> int:
        """Return 0 when all audited queries use indexes, else 1."""
        return 1 if self.scan_count > 0 else 0


def seed_database(
    conn: sqlite3.Connection,
    *,
    num_users: int = DEFAULT_USER_COUNT,
    rows_per_user: int = DEFAULT_ROWS_PER_USER,
) -> None:
    """Populate realistic multi-user data across all audited tables for planner fidelity."""
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys = OFF")
    cur.execute("BEGIN")

    user_ids = [f"user_{i:04d}" for i in range(1, num_users + 1)]
    cur.executemany(
        "INSERT OR IGNORE INTO users (id, name, email, password_hash) VALUES (?, ?, ?, ?)",
        [(uid, f"Student {uid}", f"{uid}@example.edu", "hash") for uid in user_ids],
    )

    cur.executemany(
        "INSERT OR IGNORE INTO peer_accountability_groups (id, name, invite_code, creator_student_id) VALUES (?, ?, ?, ?)",
        [(TARGET_GROUP, "DSA Group", "INVITE01", TARGET_STUDENT)],
    )

    analyses_rows = []
    batch_rows = []
    annot_rows = []
    cache_rows = []
    sec_fb_rows = []
    app_rows = []
    contact_rows = []
    shared_rows = []
    secure_rows = []
    bmq_rows = []
    coding_rows = []
    cal_rows = []
    act_rows = []
    roadmap_rows = []
    course_rows = []
    slrp_rows = []
    goal_rows = []
    qa_q_rows = []
    qa_a_rows = []
    qa_v_rows = []
    qa_r_rows = []
    auth_rows = []
    ev_rows = []
    pw_rows = []
    metric_rows = []

    counter = 0
    for u_idx, uid in enumerate(user_ids):
        for r_idx in range(rows_per_user):
            counter += 1
            aid = TARGET_ANALYSIS if (u_idx == 0 and r_idx == 0) else f"ana_{counter:06d}"
            appid = TARGET_APP if (u_idx == 0 and r_idx == 0) else f"app_{counter:06d}"
            ts = f"2026-12-{(r_idx % 28) + 1:02d}T10:{r_idx % 60:02d}:00"
            dstr = f"2026-12-{(r_idx % 28) + 1:02d}"

            analyses_rows.append(
                (aid, f"cv_{counter}.pdf", TARGET_COMPANY if r_idx % 2 == 0 else "CompanyB", "{}", uid, r_idx + 1, ts)
            )
            batch_rows.append((f"bat_{counter:06d}", uid, "cv.pdf", "[]", "{}", ts))
            annot_rows.append((f"ann_{counter:06d}", aid, uid, "note", "Summary", "Good", ts))
            cache_rows.append((f"hash_{counter:06d}", uid, aid, ts, "2027-01-01"))
            sec_fb_rows.append((aid, uid, f"sec_{r_idx % 5}", 5, "Helpful"))
            app_rows.append((appid, uid, TARGET_COMPANY, "SWE", "Applied" if r_idx % 3 == 0 else "Interview", dstr, ts))
            contact_rows.append((f"con_{counter:06d}", appid, uid, "Recruiter", ts))
            shared_rows.append((f"shr_{counter:06d}", aid, uid, ts, 1))
            secure_rows.append((f"sshr_{counter:06d}", f"tok_{counter:06d}", aid, uid, 1, ts))
            bmq_rows.append((f"bmq_{counter:06d}", uid, f"q_{r_idx}", "Explain?", "Tech", 1 if r_idx % 2 == 0 else 0, ts))
            coding_rows.append((f"cod_{counter:06d}", uid, aid, "Two Sum", "print(1)", "python", ts))
            cal_rows.append((f"cal_{counter:06d}", uid, "Prep", "Interview", dstr, 0 if r_idx % 2 == 0 else 1))
            act_rows.append((f"act_{counter:06d}", uid, dstr, f"type_{r_idx}", ts))
            roadmap_rows.append((f"rmp_{counter:06d}", uid, aid, f"task_{r_idx}", 1, ts))
            course_rows.append((f"crs_{counter:06d}", uid, "DSA Course", "Python", ts))
            slrp_rows.append((f"slrp_{counter:06d}", uid, f"res_{r_idx}", "Python", "done", ts))
            goal_rows.append((f"goal_{counter:06d}", TARGET_GROUP, "Solve 50", uid, ts))
            qid = f"qaq_{counter:06d}"
            qa_q_rows.append((qid, uid, "Anon", "Question?", "Body text", ts))
            qa_a_rows.append((f"qaa_{counter:06d}", qid, uid, "Anon", "Answer text", ts))
            qa_v_rows.append((f"qav_{counter:06d}", "question", qid, uid, ts))
            qa_r_rows.append((f"qar_{counter:06d}", "question", qid, uid, "spam", ts))
            auth_rows.append((f"ses_{counter:06d}", uid, f"seshash_{counter:06d}", ts, ts, None))
            ev_rows.append((f"ev_{counter:06d}", uid, f"evhash_{counter:06d}", "2027-01-01", None, ts))
            pw_rows.append((f"pw_{counter:06d}", uid, f"pwhash_{counter:06d}", "2027-01-01", None, ts))
            metric_rows.append(("endpoint", "/api/old", "/api/new", "/api/old", "GET", uid, ts))

    cur.executemany(
        "INSERT OR IGNORE INTO analyses (id, resume_filename, company_name, results_json, student_id, version_number, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        analyses_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO batch_comparisons (id, student_id, resume_filename, companies_json, results_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        batch_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO analysis_annotations (id, analysis_id, student_id, annotation_type, section, content, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        annot_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO analysis_cache (input_hash, student_id, analysis_id, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
        cache_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO analysis_section_feedback (analysis_id, user_id, section, rating, comment) VALUES (?, ?, ?, ?, ?)",
        sec_fb_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO job_applications (id, student_id, company_name, role_title, status, application_date, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        app_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO job_application_contacts (id, application_id, student_id, name, created_at) VALUES (?, ?, ?, ?, ?)",
        contact_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO shared_reports (id, analysis_id, student_id, created_at, is_active) VALUES (?, ?, ?, ?, ?)",
        shared_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO secure_shared_reports (id, token, analysis_id, student_id, is_active, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        secure_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO bookmarked_interview_questions (id, student_id, question_id, question_text, category, is_practiced, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        bmq_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO coding_submissions (id, student_id, analysis_id, question_title, code, language, submitted_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        coding_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO preparation_calendar_events (id, student_id, title, event_type, event_date, completed) VALUES (?, ?, ?, ?, ?, ?)",
        cal_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO preparation_activity_log (id, student_id, activity_date, activity_type, created_at) VALUES (?, ?, ?, ?, ?)",
        act_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO roadmap_task_progress (id, student_id, analysis_id, task_id, completed, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        roadmap_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO student_courses (id, student_id, course_title, target_skill, updated_at) VALUES (?, ?, ?, ?, ?)",
        course_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO student_learning_resource_progress (id, user_id, resource_id, skill_name, status, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        slrp_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO peer_group_goals (id, group_id, title, created_by_student_id, created_at) VALUES (?, ?, ?, ?, ?)",
        goal_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO placement_qa_questions (id, author_user_id, author_label, title, body, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        qa_q_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO placement_qa_answers (id, question_id, author_user_id, author_label, body, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        qa_a_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO placement_qa_votes (id, target_type, target_id, voter_user_id, created_at) VALUES (?, ?, ?, ?, ?)",
        qa_v_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO placement_qa_reports (id, target_type, target_id, reporter_user_id, reason, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        qa_r_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO auth_sessions (id, user_id, token_hash, created_at, last_seen_at, revoked_at) VALUES (?, ?, ?, ?, ?, ?)",
        auth_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO email_verification_tokens (id, user_id, token_hash, expires_at, used_at, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        ev_rows,
    )
    cur.executemany(
        "INSERT OR IGNORE INTO password_reset_tokens (id, user_id, token_hash, expires_at, used_at, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        pw_rows,
    )
    cur.executemany(
        "INSERT INTO deprecated_api_metrics (item_type, item_name, replacement, endpoint, http_method, user_id, timestamp) VALUES (?, ?, ?, ?, ?, ?, ?)",
        metric_rows,
    )

    cur.execute("ANALYZE")
    conn.commit()


def inspect_query_plan(
    conn: sqlite3.Connection,
    query: AuditedQuery,
    *,
    iterations: int = 0,
) -> QueryPlanFinding:
    """Run EXPLAIN QUERY PLAN (and optional timings) for one audited query."""
    cur = conn.cursor()
    cur.execute(f"EXPLAIN QUERY PLAN {query.sql}", query.params)
    details = tuple(str(row[-1]) for row in cur.fetchall())

    scanned: list[str] = []
    for detail in details:
        if "VIRTUAL TABLE INDEX" in detail:
            continue
        match = _SCAN_RE.match(detail)
        if match:
            scanned.append(match.group(1))

    elapsed_ms: float | None = None
    if iterations > 0:
        is_mutating = query.sql.lstrip().upper().startswith(("DELETE", "UPDATE", "INSERT"))
        t0 = time.perf_counter()
        for _ in range(iterations):
            if is_mutating:
                conn.execute("SAVEPOINT eqp_bench")
                cur.execute(query.sql, query.params)
                cur.execute("ROLLBACK TO SAVEPOINT eqp_bench")
                cur.execute("RELEASE SAVEPOINT eqp_bench")
            else:
                cur.execute(query.sql, query.params).fetchall()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

    return QueryPlanFinding(
        name=query.name,
        table=query.table,
        sql=query.sql,
        plan_steps=details,
        scanned_tables=tuple(dict.fromkeys(scanned)),
        elapsed_ms=elapsed_ms,
    )


def audit_queries(
    queries: Sequence[AuditedQuery] = MAIN_USER_QUERIES,
    *,
    num_users: int = DEFAULT_USER_COUNT,
    rows_per_user: int = DEFAULT_ROWS_PER_USER,
    iterations: int = 10,
) -> QueryPlanAuditReport:
    """Create a fresh seeded DB, run EXPLAIN QUERY PLAN for all queries, and time them."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "eqp_audit.db"
        run_migrations(str(db_path))
        conn = sqlite3.connect(str(db_path))
        try:
            seed_database(conn, num_users=num_users, rows_per_user=rows_per_user)
            findings = tuple(
                inspect_query_plan(conn, q, iterations=iterations) for q in queries
            )
        finally:
            conn.close()

    scan_count = sum(1 for f in findings if f.uses_table_scan)
    total_ms = sum((f.elapsed_ms or 0.0) for f in findings)
    return QueryPlanAuditReport(
        total_queries=len(findings),
        scan_count=scan_count,
        indexed_count=len(findings) - scan_count,
        total_elapsed_ms=total_ms,
        findings=findings,
    )


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run EXPLAIN QUERY PLAN across main user-scoped queries and flag table scans."
    )
    parser.add_argument("--users", type=int, default=DEFAULT_USER_COUNT, help="Seeded users count.")
    parser.add_argument("--rows-per-user", type=int, default=DEFAULT_ROWS_PER_USER, help="Rows per user per table.")
    parser.add_argument("--iterations", type=int, default=20, help="Benchmark repetitions per query.")
    parser.add_argument("--json", action="store_true", dest="json_output", help="Emit JSON output.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for EXPLAIN QUERY PLAN audit and timing measurement."""
    args = _parse_args(argv)
    report = audit_queries(
        num_users=args.users,
        rows_per_user=args.rows_per_user,
        iterations=args.iterations,
    )

    if args.json_output:
        print(json.dumps(dataclasses.asdict(report), indent=2))
        return report.exit_code

    print(
        f"EXPLAIN QUERY PLAN audit: {report.indexed_count}/{report.total_queries} indexed "
        f"(unindexed scans={report.scan_count}, total={report.total_elapsed_ms:.2f} ms "
        f"over {args.iterations} iters/query, {args.users * args.rows_per_user} rows/table)"
    )
    for finding in report.findings:
        timing = f"{finding.elapsed_ms:.2f} ms" if finding.elapsed_ms is not None else "-"
        if finding.uses_table_scan:
            print(f"[SCAN] {finding.name} (table={finding.table}, scanned={list(finding.scanned_tables)}, time={timing})")
            print(f"       SQL : {finding.sql}")
            print(f"       PLAN: {' | '.join(finding.plan_steps)}")
        else:
            print(f"[OK]   {finding.name} (table={finding.table}, time={timing})")

    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
