"""Tests for the Placement Preparation Progress Tracker service and Blueprint.

Uses an isolated temporary SQLite database migrated with `db.migrations.run_migrations`
and a minimal Flask app registering `placement_progress_bp` with real CSRF protection
so all tracker logic, authorization, SQL compatibility, and templates are exercised
without depending on unrelated modules.
"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest
from flask import Flask, jsonify

from blueprints.placement_progress import placement_progress_bp
from db.migrations import run_migrations
from utils.csrf import csrf
from utils.persistent_db import translate_sql_for_postgres
from utils.placement_progress_service import (
    MAX_HISTORY_LIMIT,
    READINESS_WEIGHTS,
    build_placement_progress,
    sync_roadmap_task_progress,
)


def _make_test_app(db_path: Path, *, csrf_enabled: bool = False) -> Flask:
    root = Path(__file__).resolve().parents[1]
    app = Flask(
        "test_placement_progress",
        template_folder=str(root / "templates"),
        static_folder=str(root / "static"),
    )
    app.secret_key = "test-placement-progress-secret"
    app.config["TESTING"] = True
    app.config["DATABASE_PATH"] = str(db_path)
    app.config["USE_APP_DB_PATH"] = True
    app.config["WTF_CSRF_ENABLED"] = csrf_enabled

    csrf.init_app(app)
    app.register_blueprint(placement_progress_bp)

    from utils.csrf import CSRFError

    @app.errorhandler(CSRFError)
    def _handle_csrf_error(err):
        return jsonify({"success": False, "error": "CSRF validation failed", "message": str(err)}), 400

    @app.route("/login", endpoint="login")
    def _login():
        return "login-page", 200

    @app.route("/demo-exit", endpoint="demo_mode_exit")
    def _demo_exit():
        return "demo-exit", 200

    @app.route("/privacy", endpoint="privacy_policy")
    def _privacy():
        return "privacy", 200

    @app.route("/terms", endpoint="terms_of_service")
    def _terms():
        return "terms", 200

    @app.route("/security", endpoint="security_policy")
    def _security():
        return "security", 200

    @app.route("/logout", endpoint="logout")
    def _logout():
        return "logout", 200

    @app.route("/api/test-csrf", methods=["GET"])
    def _get_csrf():
        from utils.csrf import generate_csrf

        return jsonify({"token": generate_csrf()})

    return app


@pytest.fixture
def env(tmp_path: Path):
    db_file = tmp_path / "progress_test.db"
    run_migrations(str(db_file))
    app = _make_test_app(db_file, csrf_enabled=False)
    with app.test_client() as client:
        yield {"app": app, "client": client, "db_path": str(db_file)}


def _conn(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def _insert_analysis(
    db_path: str,
    *,
    analysis_id: str,
    student_id: str,
    company: str = "Google",
    target_role: str = "Software Engineer",
    ats_score=80,
    nested: bool = True,
    roadmap=None,
    created_at: str = "2026-12-28 10:00:00",
    version_number: int = 1,
) -> None:
    payload = {"target_role": target_role}
    if ats_score is not None:
        if nested:
            payload["resume_analysis"] = {"ats_score": ats_score}
        else:
            payload["ats_score"] = ats_score
    if roadmap is not None:
        payload["learning_roadmap"] = roadmap
    with _conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO analyses (
                id, resume_filename, company_name, job_description,
                results_json, student_id, version_number, target_role, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                analysis_id,
                f"{analysis_id}.pdf",
                company,
                "Private job description text",
                json.dumps(payload),
                student_id,
                version_number,
                target_role,
                created_at,
            ),
        )
        conn.commit()


def _insert_interview(
    db_path: str,
    *,
    interview_id: str,
    analysis_id: str,
    completed: int,
    scores=None,
) -> None:
    answers = [
        {"question": f"Q{i}", "answer": "Private transcript", "evaluation": {"score": sc}}
        for i, sc in enumerate(scores or [])
    ]
    with _conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO interviews (
                id, analysis_id, current_question_index, questions_json, answers_json, completed
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                interview_id,
                analysis_id,
                len(answers),
                json.dumps([{"question": "Private question"}]),
                json.dumps(answers),
                completed,
            ),
        )
        conn.commit()


def _insert_coding_sub(
    db_path: str,
    *,
    sub_id: str,
    student_id: str,
    title: str,
    passed: int,
    score: int = 100,
    language: str = "python",
    submitted_at: str = "2026-12-29 12:00:00",
) -> None:
    with _conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO coding_submissions (
                id, student_id, question_title, company_name, language,
                code, passed, score, tests_passed, total_tests, submitted_at
            ) VALUES (?, ?, ?, 'General', ?, 'print(1)', ?, ?, 5, 5, ?)
            """,
            (sub_id, student_id, title, language, passed, score, submitted_at),
        )
        conn.commit()


def _insert_aptitude(
    db_path: str,
    *,
    attempt_id: str,
    student_id: str,
    score_pct: float,
    category: str = "quantitative",
    weak_topics=None,
    created_at: str = "2026-12-29 14:00:00",
) -> None:
    with _conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO aptitude_attempts (
                id, student_id, test_category, total_questions, correct_count,
                score_percentage, time_taken_seconds, time_limit_seconds,
                timed_out, topic_accuracy_json, weak_topics_json, results_json, created_at
            ) VALUES (?, ?, ?, 10, ?, ?, 300, 600, 0, '{}', ?, '{}', ?)
            """,
            (
                attempt_id,
                student_id,
                category,
                int(round(score_pct / 10.0)),
                score_pct,
                json.dumps(weak_topics or []),
                created_at,
            ),
        )
        conn.commit()


def _sample_roadmap():
    return [
        {
            "week": "Week 1",
            "topics": ["Arrays", "Hash Maps"],
            "coding_practice": ["Two Sum"],
            "estimated_hours": 8,
        },
        {
            "week": "Week 2",
            "topics": ["Trees"],
            "coding_practice": ["Lowest Common Ancestor"],
            "estimated_hours": 10,
        },
    ]


# ------------------------------------------------------------------------------
# Authentication, Authorization & Demo Isolation
# ------------------------------------------------------------------------------


def test_unauthenticated_access_blocked(env):
    client = env["client"]
    html_resp = client.get("/placement-progress")
    assert html_resp.status_code == 302
    assert "/login" in html_resp.headers["Location"]

    for path in (
        "/api/v1/placement-progress/overview",
        "/api/v1/placement-progress/history",
        "/api/v1/placement-progress/weekly",
        "/api/v1/placement-progress/insights",
    ):
        resp = client.get(path)
        assert resp.status_code == 401
        assert resp.get_json()["ok"] is False

    sync_resp = client.post(
        "/api/v1/placement-progress/roadmap/sync",
        json={"analysis_id": "a1", "completed_task_ids": ["Week_1_top_1"]},
    )
    assert sync_resp.status_code == 401


def test_authenticated_student_can_access_dashboard_and_apis(env):
    client = env["client"]
    db_path = env["db_path"]
    _insert_analysis(db_path, analysis_id="a-auth-1", student_id="student_a", ats_score=76)

    with client.session_transaction() as sess:
        sess["user_id"] = "student_a"
        sess["user_name"] = "Alice"

    page = client.get("/placement-progress")
    assert page.status_code == 200
    assert b"Placement Progress" in page.data
    assert "no-store" in page.headers.get("Cache-Control", "")

    overview = client.get("/api/v1/placement-progress/overview")
    assert overview.status_code == 200
    data = overview.get_json()
    assert data["success"] is True
    assert data["resume"]["latest_ats_score"] == 76.0
    assert "Private job description" not in overview.get_data(as_text=True)

    assert client.get("/api/v1/placement-progress/history?module=resume").status_code == 200
    assert client.get("/api/v1/placement-progress/weekly?week=last_7_days").status_code == 200
    assert client.get("/api/v1/placement-progress/insights").status_code == 200


def test_student_a_cannot_access_student_b_data(env):
    client = env["client"]
    db_path = env["db_path"]
    _insert_analysis(db_path, analysis_id="a-stu-b", student_id="student_b", ats_score=95)
    _insert_coding_sub(db_path, sub_id="c-b", student_id="student_b", title="Two Sum", passed=1)

    with client.session_transaction() as sess:
        sess["user_id"] = "student_a"

    # Explicit cross-student query parameter is rejected with 403
    probed = client.get("/api/v1/placement-progress/overview?student_id=student_b")
    assert probed.status_code == 403

    # Own overview contains none of student_b's records
    own = client.get("/api/v1/placement-progress/overview").get_json()
    assert own["resume"]["total_analyses"] == 0
    assert own["coding"]["total_attempts"] == 0
    assert own["overall"]["readiness_score"] is None

    # Cross-student roadmap sync returns 404 (analysis not owned by student_a)
    sync_resp = client.post(
        "/api/v1/placement-progress/roadmap/sync",
        json={"analysis_id": "a-stu-b", "completed_task_ids": ["Week_1_top_1"]},
    )
    assert sync_resp.status_code == 404


def test_demo_mode_isolated_from_real_student_records(env):
    client = env["client"]
    db_path = env["db_path"]
    _insert_analysis(db_path, analysis_id="real-a", student_id="real_student", ats_score=99, company="SecretCorp")

    with client.session_transaction() as sess:
        sess["is_demo_mode"] = True
        sess["user_id"] = "demo_visitor"

    resp = client.get("/api/v1/placement-progress/overview")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["is_demo"] is True
    assert "SecretCorp" not in resp.get_data(as_text=True)
    assert body["interviews"]["average_score"] is None
    assert body["coding"]["success_rate"] is None
    assert body["aptitude"]["average_score"] is None

    sync_resp = client.post(
        "/api/v1/placement-progress/roadmap/sync",
        json={"analysis_id": "demo-sample-analysis", "completed_task_ids": ["Week_1_top_1"]},
    )
    assert sync_resp.status_code == 403


# ------------------------------------------------------------------------------
# Metric Calculations & Edge Cases
# ------------------------------------------------------------------------------


def test_resume_interview_coding_aptitude_and_weighted_readiness(env):
    db_path = env["db_path"]
    sid = "student_metrics"

    # Resume ATS: nested 70 -> top-level 84 (+14 delta)
    _insert_analysis(
        db_path,
        analysis_id="r1",
        student_id=sid,
        ats_score=70,
        nested=True,
        created_at="2026-12-20 10:00:00",
        version_number=1,
    )
    _insert_analysis(
        db_path,
        analysis_id="r2",
        student_id=sid,
        ats_score=84,
        nested=False,
        roadmap=_sample_roadmap(),
        created_at="2026-12-28 10:00:00",
        version_number=2,
    )

    # Interviews: 2 completed (80, 90 -> avg 85) + 1 incomplete (20 -> MUST be excluded!)
    _insert_interview(db_path, interview_id="i1", analysis_id="r1", completed=1, scores=[80])
    _insert_interview(db_path, interview_id="i2", analysis_id="r2", completed=1, scores=[90])
    _insert_interview(db_path, interview_id="i3", analysis_id="r2", completed=0, scores=[20])

    # Coding: 3 attempts on 2 unique problems (Two Sum failed then passed, Custom Hard failed)
    _insert_coding_sub(db_path, sub_id="s1", student_id=sid, title="Two Sum", passed=0, score=40)
    _insert_coding_sub(db_path, sub_id="s2", student_id=sid, title="Two Sum", passed=1, score=100)
    _insert_coding_sub(db_path, sub_id="s3", student_id=sid, title="My Custom Problem", passed=0, score=20)

    # Aptitude: 60 and 80 -> avg 70, highest 80, delta +20
    _insert_aptitude(
        db_path,
        attempt_id="ap1",
        student_id=sid,
        score_pct=60.0,
        weak_topics=[{"topic": "Probability", "accuracy_percentage": 40.0}],
        created_at="2026-12-22 10:00:00",
    )
    _insert_aptitude(
        db_path,
        attempt_id="ap2",
        student_id=sid,
        score_pct=80.0,
        created_at="2026-12-29 10:00:00",
    )

    # Private transcripts/code must never appear in serialized payload
    res = build_placement_progress(sid, db_path=db_path, timezone_name="UTC")
    raw_json = json.dumps(res)
    assert "Private transcript" not in raw_json
    assert "print(1)" not in raw_json

    assert res["resume"]["total_analyses"] == 2
    assert res["resume"]["latest_ats_score"] == 84.0
    assert res["resume"]["previous_ats_score"] == 70.0
    assert res["resume"]["ats_score_delta"] == 14.0

    assert res["interviews"]["total_sessions"] == 3
    assert res["interviews"]["completed_sessions"] == 2
    assert res["interviews"]["average_score"] == 85.0
    assert res["interviews"]["highest_score"] == 90.0
    assert res["interviews"]["score_delta"] == 10.0

    assert res["coding"]["total_attempts"] == 3
    assert res["coding"]["unique_attempted_problems"] == 2
    assert res["coding"]["solved_count"] == 1
    assert res["coding"]["passed_submissions"] == 1
    assert res["coding"]["success_rate"] == 33.3
    assert res["coding"]["difficulty_breakdown"]["Easy"] == {"attempted": 1, "solved": 1}
    assert res["coding"]["difficulty_breakdown"]["Unspecified"] == {"attempted": 1, "solved": 0}

    assert res["aptitude"]["total_attempts"] == 2
    assert res["aptitude"]["average_score"] == 70.0
    assert res["aptitude"]["highest_score"] == 80.0
    assert res["aptitude"]["score_delta"] == 20.0

    expected_overall = round(
        84.0 * READINESS_WEIGHTS["resume"]
        + 85.0 * READINESS_WEIGHTS["interviews"]
        + 33.3 * READINESS_WEIGHTS["coding"]
        + 70.0 * READINESS_WEIGHTS["aptitude"],
        1,
    )
    assert res["overall"]["readiness_score"] == expected_overall
    assert res["overall"]["has_sufficient_data"] is True
    assert res["overall"]["dimensions_available"] == 4


def test_null_metrics_never_become_zero_and_weights_normalize(env):
    db_path = env["db_path"]
    sid = "student_resume_only"
    _insert_analysis(db_path, analysis_id="ro-1", student_id=sid, ats_score=80)

    res = build_placement_progress(sid, db_path=db_path, timezone_name="UTC")
    assert res["resume"]["latest_ats_score"] == 80.0
    assert res["interviews"]["average_score"] is None
    assert res["coding"]["success_rate"] is None
    assert res["aptitude"]["average_score"] is None
    assert res["overall"]["dimensions_available"] == 1
    assert res["overall"]["has_sufficient_data"] is False
    assert res["overall"]["readiness_score"] == 80.0


def test_missing_passed_column_in_coding_submissions_handled_safely(tmp_path: Path):
    db_file = tmp_path / "legacy_coding.db"
    with _conn(str(db_file)) as conn:
        conn.execute(
            """
            CREATE TABLE coding_submissions (
                id TEXT PRIMARY KEY,
                student_id TEXT NOT NULL,
                question_title TEXT,
                language TEXT,
                submitted_at TEXT
            )
            """
        )
        conn.execute(
            """
            INSERT INTO coding_submissions (id, student_id, question_title, language, submitted_at)
            VALUES ('leg1', 'stu1', 'Two Sum', 'python', '2026-12-29 10:00:00')
            """
        )
        conn.commit()

    res = build_placement_progress("stu1", db_path=str(db_file), timezone_name="UTC")
    assert res["coding"]["total_attempts"] == 1
    assert res["coding"]["has_reliable_solved_status"] is False
    assert res["coding"]["success_rate"] is None
    assert res["coding"]["status_note"] is not None
    assert res["overall"]["dimensions_available"] == 0


def test_missing_optional_tables_do_not_crash_overview(tmp_path: Path):
    db_file = tmp_path / "minimal.db"
    with _conn(str(db_file)) as conn:
        conn.execute(
            """
            CREATE TABLE analyses (
                id TEXT PRIMARY KEY,
                resume_filename TEXT,
                company_name TEXT,
                results_json TEXT,
                student_id TEXT,
                version_number INTEGER,
                target_role TEXT,
                created_at TEXT
            )
            """
        )
        conn.commit()

    res = build_placement_progress("new_student", db_path=str(db_file), timezone_name="UTC")
    assert res["overall"]["readiness_score"] is None
    assert res["overall"]["total_activities"] == 0
    assert res["coding"]["available"] is False
    assert res["aptitude"]["available"] is False
    assert res["interviews"]["available"] is False
    assert res["insights"][0]["id"] == "no_activity_yet"


def test_roadmap_sync_and_completion_calculation(env):
    db_path = env["db_path"]
    sid = "student_rm"
    _insert_analysis(
        db_path,
        analysis_id="rm-analysis",
        student_id=sid,
        ats_score=75,
        roadmap=_sample_roadmap(),
    )

    # 5 tasks total: Week 1 (3), Week 2 (2)
    sync = sync_roadmap_task_progress(
        student_id=sid,
        analysis_id="rm-analysis",
        completed_task_ids=["Week_1_top_1", "Week_1_top_2", "INVALID_TASK_ID"],
        replace=False,
        db_path=db_path,
    )
    assert sync["total_tasks"] == 5
    assert sync["completed_tasks"] == 2
    assert sync["pending_tasks"] == 3
    assert sync["completion_percentage"] == 40.0

    res = build_placement_progress(sid, db_path=db_path, timeline_category="roadmap", timezone_name="UTC")
    assert res["roadmap"]["sync_source"] == "server_synced"
    assert res["roadmap"]["completed_tasks"] == 2
    assert res["roadmap"]["completion_percentage"] == 40.0
    assert len(res["roadmap"]["week_breakdown"]) == 2
    assert len(res["recent_activities"]) == 2
    assert all(it["category"] == "roadmap" for it in res["recent_activities"])


def test_weekly_summary_boundaries_and_previous_week_comparison(env):
    db_path = env["db_path"]
    sid = "student_weekly"

    # Freeze "now" to Wednesday 2026-12-30 01:00 UTC
    # In Asia/Kolkata (+05:30) that's 2026-12-30 06:30 IST.
    # An event at 2026-12-29 20:00 UTC is 2026-12-30 01:30 IST (falls on Dec 30 IST, Dec 29 UTC!)
    fixed_now = dt.datetime(2026, 12, 30, 1, 0, tzinfo=dt.timezone.utc)
    _insert_coding_sub(
        db_path,
        sub_id="w1",
        student_id=sid,
        title="Two Sum",
        passed=1,
        submitted_at="2026-12-29 20:00:00",
    )
    _insert_coding_sub(
        db_path,
        sub_id="w2",
        student_id=sid,
        title="Group Anagrams",
        passed=1,
        submitted_at="2026-12-28 10:00:00",
    )
    # Previous week (Dec 17–Dec 23 for last_7_days ending Dec 30, wait Dec 24..30 is cur, Dec 17..23 is prev)
    _insert_aptitude(
        db_path,
        attempt_id="pw1",
        student_id=sid,
        score_pct=70.0,
        created_at="2026-12-20 10:00:00",
    )
    # Add duplicate row in preparation_activity_log -> must NOT double-count!
    with _conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO preparation_activity_log (id, student_id, activity_date, activity_type)
            VALUES ('pal1', ?, '2026-12-30', 'coding_practice')
            """,
            (sid,),
        )
        conn.commit()

    with patch("utils.placement_progress_service.utc_now", return_value=fixed_now):
        ist_res = build_placement_progress(sid, week_period="last_7_days", timezone_name="Asia/Kolkata", db_path=db_path)
        assert ist_res["weekly"]["total_activities"] == 2
        assert ist_res["weekly"]["previous_week_total"] == 1
        assert ist_res["weekly"]["change_percentage"] == 100.0
        dec30 = next(d for d in ist_res["weekly"]["daily_breakdown"] if d["date"] == "2026-12-30")
        assert dec30["coding_submissions"] == 1

        prev_res = build_placement_progress(sid, week_period="previous_week", timezone_name="UTC", db_path=db_path)
        assert prev_res["weekly"]["start_date"] == "2026-12-21"
        assert prev_res["weekly"]["end_date"] == "2026-12-27"
        assert prev_res["weekly"]["total_activities"] == 0
        # Prior window (Dec 14-Dec 20) contains pw1 on Dec 20 -> (0 - 1) / 1 = -100.0
        assert prev_res["weekly"]["previous_week_total"] == 1
        assert prev_res["weekly"]["change_percentage"] == -100.0

        empty_res = build_placement_progress("no_data_user", week_period="last_7_days", timezone_name="UTC", db_path=db_path)
        assert empty_res["weekly"]["previous_week_total"] == 0
        assert empty_res["weekly"]["change_percentage"] is None


def test_large_history_is_bounded(env):
    db_path = env["db_path"]
    sid = "student_many"
    with _conn(db_path) as conn:
        conn.executemany(
            """
            INSERT INTO coding_submissions (
                id, student_id, question_title, company_name, language,
                code, passed, score, tests_passed, total_tests, submitted_at
            ) VALUES (?, ?, ?, 'General', 'python', 'pass', 1, 100, 1, 1, '2026-12-29 10:00:00')
            """,
            [(f"bulk-{i}", sid, f"Problem {i}") for i in range(MAX_HISTORY_LIMIT + 35)],
        )
        conn.commit()

    res = build_placement_progress(sid, limit=25, db_path=db_path, timezone_name="UTC")
    assert res["coding"]["all_time_total"] == MAX_HISTORY_LIMIT + 35
    assert len(res["coding"]["history"]) == 25


def test_postgres_sql_translation_smoke():
    sample_query = """
        SELECT id, student_id, analysis_id, task_id
        FROM roadmap_task_progress
        WHERE student_id = ? AND analysis_id = ? AND completed = 1
    """
    pg_sql = translate_sql_for_postgres(sample_query, has_params=True)
    assert "?" not in pg_sql
    assert pg_sql.count("%s") == 2


def test_csrf_enforced_on_roadmap_sync(tmp_path: Path):
    db_file = tmp_path / "csrf_test.db"
    run_migrations(str(db_file))
    _insert_analysis(
        str(db_file),
        analysis_id="csrf-a1",
        student_id="student_csrf",
        roadmap=_sample_roadmap(),
    )
    app = _make_test_app(db_file, csrf_enabled=True)
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["user_id"] = "student_csrf"

        blocked = client.post(
            "/api/v1/placement-progress/roadmap/sync",
            json={"analysis_id": "csrf-a1", "completed_task_ids": ["Week_1_top_1"]},
        )
        assert blocked.status_code == 400

        token = client.get("/api/test-csrf").get_json()["token"]
        allowed = client.post(
            "/api/v1/placement-progress/roadmap/sync",
            headers={"X-CSRFToken": token},
            json={"analysis_id": "csrf-a1", "completed_task_ids": ["Week_1_top_1"]},
        )
        assert allowed.status_code == 200
        assert allowed.get_json()["roadmap"]["completed_tasks"] == 1
