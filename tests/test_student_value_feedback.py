"""Tests for Student Value Feedback & Platform Improvement System."""

from __future__ import annotations

import sqlite3
from pathlib import Path
import sys
import types

from flask import Flask

from db.migrations import (
    _migration_027_student_value_feedback,
    rollback_027_student_value_feedback,
)
from utils.csrf import CSRFError, csrf
from utils.persistent_db import translate_sql_for_postgres
from utils.student_value_feedback_service import (
    get_admin_feedback_overview,
    get_admin_feedback_themes,
)


def _init_temp_db(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE users (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE
        );
        CREATE TABLE analyses (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            results_json TEXT NOT NULL
        );
        CREATE TABLE job_applications (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL
        );
        CREATE TABLE interviews (
            id TEXT PRIMARY KEY,
            analysis_id TEXT NOT NULL
        );
        INSERT INTO users (id, name, email) VALUES
            ('stu_a', 'Alice', 'alice@example.edu'),
            ('stu_b', 'Bob', 'bob@example.edu'),
            ('stu_c', 'Cara', 'cara@example.edu');
        INSERT INTO analyses (id, student_id, results_json) VALUES
            ('an_a1', 'stu_a', '{"secret":"private resume text"}'),
            ('an_b1', 'stu_b', '{"secret":"bob private text"}');
        """
    )
    _migration_027_student_value_feedback(conn.cursor())
    conn.commit()
    conn.close()


def _make_app(db_path: Path, monkeypatch) -> Flask:
    # Stub routes.admin._is_admin_request_authorized to avoid importing unrelated broken routes
    routes_mod = sys.modules.get("routes.admin")
    if routes_mod is None:
        routes_pkg = sys.modules.setdefault("routes", types.ModuleType("routes"))
        fake_admin = types.ModuleType("routes.admin")

        def _check_admin():
            from flask import request, session as fs

            return bool(fs.get("is_admin") or request.headers.get("X-Admin-Key") == "test-admin-key")

        fake_admin._is_admin_request_authorized = _check_admin
        monkeypatch.setitem(sys.modules, "routes.admin", fake_admin)
        setattr(routes_pkg, "admin", fake_admin)
    else:
        monkeypatch.setattr(
            routes_mod,
            "_is_admin_request_authorized",
            lambda: False,
            raising=False,
        )

    from blueprints.student_value_feedback import student_value_feedback_bp

    app = Flask(
        __name__,
        template_folder=str(Path(__file__).resolve().parent.parent / "templates"),
    )
    app.config.update(
        SECRET_KEY="test-secret-key",
        TESTING=True,
        DATABASE_PATH=str(db_path),
        USE_APP_DB_PATH=True,
        WTF_CSRF_ENABLED=True,
    )
    csrf.init_app(app)

    @app.errorhandler(CSRFError)
    def handle_csrf_error(exc):
        return {"ok": False, "error": {"code": "csrf_error", "message": str(exc)}}, 400

    app.add_url_rule("/login", endpoint="login", view_func=lambda: "login")

    @app.route("/api/test-csrf", methods=["GET"])
    def _get_csrf():
        from utils.csrf import generate_csrf

        return {"token": generate_csrf()}

    app.register_blueprint(student_value_feedback_bp)
    return app


def _csrf_token(client) -> str:
    return client.get("/api/test-csrf").get_json()["token"]


def _login(client, user_id: str, is_admin: bool = False) -> dict:
    with client.session_transaction() as sess:
        sess["user"] = {"id": user_id, "role": "admin" if is_admin else "student"}
        sess["user_id"] = user_id
        sess["is_admin"] = is_admin
    return {"X-CSRFToken": _csrf_token(client)}


def test_migration_upgrade_indexes_fk_cascade_and_rollback(tmp_path):
    db_path = tmp_path / "mig.db"
    _init_temp_db(db_path)

    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON")
    tables = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    assert "student_value_feedback" in tables
    assert "recommendation_issue_reports" in tables

    indexes = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
    }
    assert "idx_svf_student_created" in indexes
    assert "idx_rir_status_created" in indexes

    # FK cascade deletes feedback & reports when user is deleted
    conn.execute(
        """
        INSERT INTO student_value_feedback
            (id, student_id, activity_type, activity_id, rating, created_at, updated_at)
        VALUES ('svf_1', 'stu_c', 'resume_analysis', 'an_c', 'up', '2026-12-01T00:00:00+00:00', '2026-12-01T00:00:00+00:00')
        """
    )
    conn.execute("DELETE FROM users WHERE id = 'stu_c'")
    assert conn.execute("SELECT COUNT(*) FROM student_value_feedback WHERE id='svf_1'").fetchone()[0] == 0

    # Explicit rollback drops both tables cleanly
    rollback_027_student_value_feedback(conn.cursor())
    remaining = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    assert "student_value_feedback" not in remaining
    assert "recommendation_issue_reports" not in remaining
    conn.close()


def test_student_feedback_lifecycle_privacy_and_isolation(tmp_path, monkeypatch):
    db_path = tmp_path / "fb.db"
    _init_temp_db(db_path)
    app = _make_app(db_path, monkeypatch)
    client = app.test_client()

    # Unauthenticated blocked
    assert client.get("/api/v1/feedback/mine").status_code == 401

    # CSRF enforced on state-changing POST
    _login(client, "stu_a")
    csrf_resp = client.post(
        "/api/v1/feedback",
        json={"activity_type": "resume_analysis", "activity_id": "an_a1", "rating": "up"},
    )
    assert csrf_resp.status_code == 400

    # Valid thumbs-up without comment; extra resume/prompt/student_id rejected or ignored
    headers = _login(client, "stu_a")
    cross_attempt = client.post(
        "/api/v1/feedback",
        headers=headers,
        json={
            "student_id": "stu_b",
            "activity_type": "resume_analysis",
            "activity_id": "an_a1",
            "rating": "up",
        },
    )
    assert cross_attempt.status_code == 403

    # Cannot reference Student B's analysis
    other_act = client.post(
        "/api/v1/feedback",
        headers=headers,
        json={"activity_type": "resume_analysis", "activity_id": "an_b1", "rating": "up"},
    )
    assert other_act.status_code == 403

    # Submit with disallowed privacy fields -> ignored, never persisted
    create_resp = client.post(
        "/api/v1/feedback",
        headers=headers,
        json={
            "activity_type": "resume_analysis",
            "activity_id": "an_a1",
            "rating": "up",
            "resume_text": "TOP_SECRET_RESUME_DATA",
            "ai_prompt": "TOP_SECRET_SYSTEM_PROMPT",
            "resume_file": "cv.pdf",
        },
    )
    assert create_resp.status_code == 201
    fb_id = create_resp.get_json()["feedback"]["id"]

    # Duplicate submission updates existing row (no duplicate rows)
    dup_resp = client.post(
        "/api/v1/feedback",
        headers=headers,
        json={
            "activity_type": "resume_analysis",
            "activity_id": "an_a1",
            "rating": "down",
            "follow_up_category": "confusing",
            "follow_up_text": "Very confusing, contact me at alice@example.edu or 9876543210",
        },
    )
    assert dup_resp.status_code == 200
    assert dup_resp.get_json()["created"] is False
    updated = dup_resp.get_json()["feedback"]
    assert updated["id"] == fb_id
    assert updated["rating"] == "down"
    assert "[REDACTED_EMAIL]" in updated["follow_up_text"]
    assert "[REDACTED_PHONE]" in updated["follow_up_text"]
    assert "alice@example.edu" not in updated["follow_up_text"]

    # Raw DB has zero resume text or AI prompts
    conn = sqlite3.connect(str(db_path))
    cols = {r[1] for r in conn.execute("PRAGMA table_info(student_value_feedback)").fetchall()}
    assert "resume_text" not in cols
    assert "ai_prompt" not in cols
    assert conn.execute("SELECT COUNT(*) FROM student_value_feedback").fetchone()[0] == 1
    conn.close()

    # Student B cannot read/update/delete Student A's record
    b_headers = _login(client, "stu_b")
    assert client.get("/api/v1/feedback/mine").get_json()["total"] == 0
    assert client.put(f"/api/v1/feedback/{fb_id}", headers=b_headers, json={"rating": "up"}).status_code == 404
    assert client.delete(f"/api/v1/feedback/{fb_id}", headers=b_headers).status_code == 404

    # Student A edits and deletes own feedback -> scrubbed & excluded from mine + analytics
    a_headers = _login(client, "stu_a")
    edit_resp = client.put(
        f"/api/v1/feedback/{fb_id}",
        headers=a_headers,
        json={"rating": "up", "follow_up_category": "clear_useful", "follow_up_text": "Much clearer"},
    )
    assert edit_resp.status_code == 200
    assert edit_resp.get_json()["feedback"]["rating"] == "up"

    del_resp = client.delete(f"/api/v1/feedback/{fb_id}", headers=a_headers)
    assert del_resp.status_code == 200
    assert client.get("/api/v1/feedback/mine").get_json()["total"] == 0

    conn = sqlite3.connect(str(db_path))
    row = conn.execute(
        "SELECT deleted_at, follow_up_text, follow_up_category FROM student_value_feedback WHERE id=?",
        (fb_id,),
    ).fetchone()
    assert row[0] is not None
    assert row[1] is None
    assert row[2] is None
    conn.close()


def test_recommendation_report_workflow_and_admin_controls(tmp_path, monkeypatch):
    db_path = tmp_path / "rpt.db"
    _init_temp_db(db_path)
    app = _make_app(db_path, monkeypatch)
    client = app.test_client()

    a_headers = _login(client, "stu_a")
    # Invalid category rejected
    bad = client.post(
        "/api/v1/feedback/recommendation-report",
        headers=a_headers,
        json={
            "activity_type": "job_recommendation",
            "activity_id": "an_a1",
            "recommendation_reference": "job_card_1",
            "issue_category": "not_a_real_reason",
        },
    )
    assert bad.status_code == 400

    # Valid report
    ok = client.post(
        "/api/v1/feedback/recommendation-report",
        headers=a_headers,
        json={
            "activity_type": "job_recommendation",
            "activity_id": "an_a1",
            "recommendation_reference": "job_card_1",
            "issue_category": "confusing",
            "explanation": "Unclear why this role matched",
        },
    )
    assert ok.status_code == 201
    report_id = ok.get_json()["report"]["id"]
    assert "internal_admin_note" not in ok.get_json()["report"]

    # Student cannot hit admin endpoints or modify status
    assert client.get("/api/v1/admin/feedback/overview").status_code == 403
    assert client.patch(
        f"/api/v1/admin/feedback/reports/{report_id}",
        headers=a_headers,
        json={"status": "resolved"},
    ).status_code == 403

    # Admin updates status + adds internal note
    admin_headers = {**a_headers, "X-Admin-Key": "test-admin-key"}
    patch_resp = client.patch(
        f"/api/v1/admin/feedback/reports/{report_id}",
        headers=admin_headers,
        json={"status": "resolved", "internal_admin_note": "Clarified weighting text"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.get_json()["report"]["status"] == "resolved"
    assert patch_resp.get_json()["report"]["resolved_at"] is not None

    # Student sees status 'resolved', but NOT internal_admin_note
    mine = client.get("/api/v1/feedback/reports/mine").get_json()["items"]
    assert len(mine) == 1
    assert mine[0]["status"] == "resolved"
    assert "internal_admin_note" not in mine[0]

    # Student deletes report
    assert client.delete(f"/api/v1/feedback/reports/{report_id}", headers=a_headers).status_code == 200
    assert client.get("/api/v1/feedback/reports/mine").get_json()["total"] == 0


def test_admin_overview_themes_threshold_and_anonymity(tmp_path):
    db_path = tmp_path / "agg.db"
    _init_temp_db(db_path)

    conn = sqlite3.connect(str(db_path))
    rows = [
        ("svf_1", "stu_a", "resume_analysis", "a1", "up", "clear_useful", "very helpful", "2026-12-28T10:00:00+00:00"),
        ("svf_2", "stu_b", "resume_analysis", "a2", "up", "clear_useful", "great roadmap", "2026-12-28T11:00:00+00:00"),
        ("svf_3", "stu_c", "skill_gap", "a3", "down", "confusing", "very confusing output", "2026-12-28T12:00:00+00:00"),
        ("svf_4", "stu_a", "skill_gap", "a4", "down", "confusing", "confusing explanation", "2026-12-28T13:00:00+00:00"),
        ("svf_5", "stu_b", "skill_gap", "a5", "down", "confusing", "unclear skill gap", "2026-12-28T14:00:00+00:00"),
    ]
    for r in rows:
        conn.execute(
            """
            INSERT INTO student_value_feedback
                (id, student_id, activity_type, activity_id, rating,
                 follow_up_category, follow_up_text, created_at, updated_at, deleted_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
            """,
            (*r, r[7]),
        )
    # Soft-deleted record must be excluded from metrics
    conn.execute(
        """
        INSERT INTO student_value_feedback
            (id, student_id, activity_type, activity_id, rating, created_at, updated_at, deleted_at)
        VALUES ('svf_del', 'stu_c', 'resume_analysis', 'a9', 'up',
                '2026-12-28T15:00:00+00:00', '2026-12-28T15:00:00+00:00', '2026-12-28T16:00:00+00:00')
        """
    )
    conn.commit()
    conn.close()

    ov = get_admin_feedback_overview(db_path=str(db_path))
    assert ov["summary"]["total_feedback"] == 5
    assert ov["summary"]["thumbs_up"] == 2
    assert ov["summary"]["thumbs_down"] == 3
    assert ov["summary"]["satisfaction_pct"] == 40.0

    # Date & activity filter works
    filtered = get_admin_feedback_overview(
        activity_type="resume_analysis",
        start_date="2026-12-28",
        end_date="2026-12-28",
        db_path=str(db_path),
    )
    assert filtered["summary"]["satisfaction_pct"] == 100.0

    themes = get_admin_feedback_themes(days=30, min_threshold=3, db_path=str(db_path))
    assert themes["classification_method"] == "deterministic"
    # 'confusing_recommendations' appears 3 times -> included
    theme_keys = {t["theme_key"] for t in themes["themes"]}
    assert "comment_confusing_recommendations" in theme_keys
    # 'impractical_roadmap' appears once -> suppressed below threshold 3
    assert "comment_impractical_roadmap" not in theme_keys
    assert themes["suppressed_below_threshold"] >= 1

    # No student IDs or raw comments leak in aggregate output
    serialized = str(ov) + str(themes)
    assert "stu_a" not in serialized
    assert "stu_b" not in serialized
    assert "alice@example.edu" not in serialized


def test_demo_mode_cannot_write_feedback(tmp_path, monkeypatch):
    db_path = tmp_path / "demo.db"
    _init_temp_db(db_path)
    app = _make_app(db_path, monkeypatch)
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["is_demo_mode"] = True
        sess["user_id"] = "demo_visitor"

    tok = _csrf_token(client)
    resp = client.post(
        "/api/v1/feedback",
        headers={"X-CSRFToken": tok},
        json={"activity_type": "resume_analysis", "activity_id": "an_a1", "rating": "up"},
    )
    assert resp.status_code == 403


def test_postgres_sql_translation_smoke():
    pg = translate_sql_for_postgres(
        "SELECT * FROM student_value_feedback WHERE student_id = ? AND deleted_at IS NULL",
        has_params=True,
    )
    assert "%s" in pg
    assert "?" not in pg
