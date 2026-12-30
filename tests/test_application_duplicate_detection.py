"""Tests for duplicate job/internship application detection and confirmation flow."""

from __future__ import annotations

import ast
import datetime
import sqlite3
import time
import uuid
from pathlib import Path

import pytest
from flask import Flask, jsonify, request, session as flask_session

from db.tracker import (
    get_application_stage_counts,
    get_job_application_by_id,
    get_job_applications,
    save_job_application,
)
from utils.application_duplicate_service import (
    clear_consumed_confirmation_nonces,
    evaluate_application_duplicate_gate,
    find_possible_duplicate_applications,
    issue_duplicate_confirmation_token,
    normalize_application_date,
    normalize_company_name,
    normalize_role_title,
    parse_application_date,
    verify_duplicate_confirmation_token,
)
from utils.persistent_db import translate_sql_for_postgres

SECRET_KEY = "test-duplicate-guard-secret-key"


def _init_temp_db(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS job_applications (
                id TEXT PRIMARY KEY,
                student_id TEXT NOT NULL,
                company_name TEXT NOT NULL,
                role_title TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Applied',
                application_date TEXT NOT NULL,
                job_url TEXT,
                job_description TEXT,
                notes TEXT,
                location TEXT DEFAULT 'Remote',
                job_type TEXT DEFAULT 'Full-Time',
                experience_level TEXT DEFAULT 'Entry-Level',
                deadline_date TEXT,
                resume_analysis_id TEXT,
                resume_filename TEXT,
                resume_version INTEGER,
                job_description_snapshot TEXT,
                tags TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS saved_internships (
                id TEXT PRIMARY KEY,
                student_id TEXT NOT NULL,
                internship_id TEXT,
                company_name TEXT NOT NULL,
                title TEXT NOT NULL,
                location TEXT,
                stipend TEXT,
                deadline TEXT,
                url TEXT,
                notes TEXT,
                saved_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


@pytest.fixture()
def temp_db(tmp_path: Path) -> str:
    clear_consumed_confirmation_nonces()
    db_file = tmp_path / "tracker_dup.db"
    _init_temp_db(db_file)
    return str(db_file)


@pytest.fixture()
def api_app(temp_db: str) -> Flask:
    """Isolated Flask app mirroring POST /api/applications and stats endpoints."""
    app = Flask(__name__)
    app.config["SECRET_KEY"] = SECRET_KEY
    app.config["TESTING"] = True

    @app.route("/api/applications", methods=["POST"])
    def create_app_route():
        student_id = (flask_session.get("user_id") or flask_session.get("student_id") or "").strip()
        if not student_id:
            return jsonify({"success": False, "error": "Authentication required."}), 401

        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            payload = request.form

        supplied_student_id = str(payload.get("student_id") or request.args.get("student_id") or "").strip()
        if supplied_student_id and supplied_student_id != student_id:
            return jsonify({
                "success": False,
                "error": "You cannot create applications for another student account.",
            }), 403

        company = (payload.get("company_name") or payload.get("company") or "").strip()
        role = (payload.get("role_title") or payload.get("role") or "").strip()
        status = (payload.get("status") or "Applied").strip() or "Applied"
        app_date = (payload.get("application_date") or "").strip()
        token = (
            payload.get("duplicate_confirmation_token")
            or payload.get("confirmation_token")
            or ""
        ).strip()

        if not company or not role:
            return jsonify({"success": False, "error": "Company name and job role are required."}), 400

        gate = evaluate_application_duplicate_gate(
            student_id=student_id,
            company_name=company,
            role_title=role,
            application_date=app_date or None,
            confirmation_token=token or None,
            secret_key=app.config["SECRET_KEY"],
            db_path=temp_db,
        )
        if gate["action"] == "reject":
            return jsonify({
                "success": False,
                "error": gate["message"],
                "message": gate["message"],
                "code": gate.get("error_code"),
            }), gate["status_code"]
        if gate["action"] == "warn":
            return jsonify(gate["payload"]), gate["status_code"]

        app_id = f"app-{uuid.uuid4().hex[:12]}"
        save_job_application(
            app_id=app_id,
            student_id=student_id,
            company_name=company,
            role_title=role,
            status=status,
            application_date=gate.get("canonical_date") or app_date or None,
            db_path=temp_db,
        )
        return jsonify({
            "success": True,
            "app_id": app_id,
            "application": get_job_application_by_id(app_id, student_id, db_path=temp_db),
        }), 201

    @app.route("/api/applications/stats", methods=["GET"])
    def stats_route():
        student_id = (flask_session.get("user_id") or flask_session.get("student_id") or "").strip()
        if not student_id:
            return jsonify({"success": False, "error": "Authentication required."}), 401
        return jsonify({"success": True, "counts": get_application_stage_counts(student_id, db_path=temp_db)}), 200

    return app


def test_normalization_helpers():
    assert normalize_company_name("  GOOGLE  ") == "google"
    assert normalize_company_name("Google, Inc.") == "google inc"
    assert normalize_company_name("Google   Cloud") == "google cloud"
    assert normalize_company_name("AT&T") == "at&t"

    assert normalize_role_title("  Software   Engineer (Intern) ") == "software engineer intern"
    assert normalize_role_title("Frontend Developer") != normalize_role_title("Backend Developer")
    assert normalize_role_title("C++ Developer") != normalize_role_title("C Developer")
    assert normalize_role_title("SDE-1") != normalize_role_title("SDE-2")

    assert normalize_application_date("2026-12-28") == "2026-12-28"
    assert normalize_application_date("2026-1-5") == "2026-01-05"
    assert normalize_application_date("28/12/2026") == "2026-12-28"
    assert normalize_application_date("28 Dec 2026") == "2026-12-28"
    assert normalize_application_date("2026-12-28T10:30:00Z") == "2026-12-28"

    assert parse_application_date("") == (None, False)
    assert parse_application_date("   ") == (None, False)
    assert parse_application_date("not-a-date") == (None, True)
    assert parse_application_date("2026-02-30") == (None, True)


def test_duplicate_detection_matrix(temp_db: str):
    save_job_application(
        app_id="existing-1",
        student_id="stu_a",
        company_name="Google",
        role_title="Software Engineer Intern",
        status="Applied",
        application_date="2026-12-28",
        notes="Private recruiter referral note",
        db_path=temp_db,
    )

    # 1. Exact same company, role, date -> high confidence
    res = find_possible_duplicate_applications(
        "stu_a", "Google", "Software Engineer Intern", "2026-12-28", db_path=temp_db
    )
    assert res["has_duplicate"] is True
    assert res["match_level"] == "high"
    assert res["matched_fields"] == ["company", "role", "application_date"]
    assert "notes" not in res["matches"][0]

    # 2. Company capitalization & extra spaces
    res = find_possible_duplicate_applications(
        "stu_a", "  GOOGLE  ", "Software Engineer Intern", "2026-12-28", db_path=temp_db
    )
    assert res["has_duplicate"] is True
    assert res["match_level"] == "high"

    # 3. Role capitalization & harmless punctuation
    res = find_possible_duplicate_applications(
        "stu_a", "Google", "software-engineer  intern", "28/12/2026", db_path=temp_db
    )
    assert res["has_duplicate"] is True
    assert res["match_level"] == "high"

    # 4. Same company & role, clearly different date -> NOT a duplicate
    res = find_possible_duplicate_applications(
        "stu_a", "Google", "Software Engineer Intern", "2026-12-15", db_path=temp_db
    )
    assert res["has_duplicate"] is False

    # 5. Different company, same role & date -> NOT a duplicate
    res = find_possible_duplicate_applications(
        "stu_a", "Microsoft", "Software Engineer Intern", "2026-12-28", db_path=temp_db
    )
    assert res["has_duplicate"] is False

    # 6. Same company, different role (Frontend vs Backend) -> NOT a duplicate
    save_job_application(
        app_id="existing-fe",
        student_id="stu_a",
        company_name="Acme",
        role_title="Frontend Developer",
        status="Applied",
        application_date="2026-12-28",
        db_path=temp_db,
    )
    res = find_possible_duplicate_applications(
        "stu_a", "Acme", "Backend Developer", "2026-12-28", db_path=temp_db
    )
    assert res["has_duplicate"] is False

    # 7. Missing application date -> possible duplicate (never falsely high)
    res = find_possible_duplicate_applications(
        "stu_a", "Google", "Software Engineer Intern", None, db_path=temp_db
    )
    assert res["has_duplicate"] is True
    assert res["match_level"] == "possible"
    assert res["matched_fields"] == ["company", "role"]

    # 8. Invalid application date -> possible duplicate with date_invalid flag
    res = find_possible_duplicate_applications(
        "stu_a", "Google", "Software Engineer Intern", "invalid-date", db_path=temp_db
    )
    assert res["has_duplicate"] is True
    assert res["match_level"] == "possible"
    assert res["matched_fields"] == ["company", "role"]
    assert res["normalized"]["date_invalid"] is True


def test_student_privacy_isolation(temp_db: str):
    save_job_application(
        app_id="stu-b-app",
        student_id="student_b",
        company_name="Google",
        role_title="Software Engineer Intern",
        status="Interview",
        application_date="2026-12-28",
        db_path=temp_db,
    )
    res = find_possible_duplicate_applications(
        "student_a", "Google", "Software Engineer Intern", "2026-12-28", db_path=temp_db
    )
    assert res["has_duplicate"] is False
    assert res["matches"] == []


def test_confirmation_token_security_and_single_use():
    now = time.time()
    token = issue_duplicate_confirmation_token(
        student_id="student_a",
        company_name="Google",
        role_title="SWE Intern",
        application_date="2026-12-28",
        matched_ids=["app-1"],
        secret_key=SECRET_KEY,
        ttl_seconds=60,
        now=now,
    )

    # Wrong student rejected
    ok, code = verify_duplicate_confirmation_token(
        token,
        student_id="student_b",
        company_name="Google",
        role_title="SWE Intern",
        application_date="2026-12-28",
        secret_key=SECRET_KEY,
        consume=False,
        now=now,
    )
    assert (ok, code) == (False, "student_mismatch")

    # Payload tampered after warning rejected
    ok, code = verify_duplicate_confirmation_token(
        token,
        student_id="student_a",
        company_name="Amazon",
        role_title="SWE Intern",
        application_date="2026-12-28",
        secret_key=SECRET_KEY,
        consume=False,
        now=now,
    )
    assert (ok, code) == (False, "payload_mismatch")

    # Expired token rejected
    ok, code = verify_duplicate_confirmation_token(
        token,
        student_id="student_a",
        company_name="Google",
        role_title="SWE Intern",
        application_date="2026-12-28",
        secret_key=SECRET_KEY,
        consume=False,
        now=now + 120,
    )
    assert (ok, code) == (False, "expired")

    # Forged signature rejected
    ok, code = verify_duplicate_confirmation_token(
        token[:-4] + "AAAA",
        student_id="student_a",
        company_name="Google",
        role_title="SWE Intern",
        application_date="2026-12-28",
        secret_key=SECRET_KEY,
        consume=False,
        now=now,
    )
    assert (ok, code) == (False, "invalid_signature")

    # First valid consume succeeds, replay fails
    ok, code = verify_duplicate_confirmation_token(
        token,
        student_id="student_a",
        company_name="  google ",
        role_title="swe intern",
        application_date="28/12/2026",
        secret_key=SECRET_KEY,
        consume=True,
        now=now,
    )
    assert (ok, code) == (True, None)

    ok, code = verify_duplicate_confirmation_token(
        token,
        student_id="student_a",
        company_name="Google",
        role_title="SWE Intern",
        application_date="2026-12-28",
        secret_key=SECRET_KEY,
        consume=True,
        now=now,
    )
    assert (ok, code) == (False, "already_used")


def test_confirmation_workflow_and_dashboard_counts(api_app: Flask, temp_db: str):
    client = api_app.test_client()

    # Unauthenticated blocked
    unauth = client.post("/api/applications", json={
        "company_name": "Google",
        "role_title": "SDE Intern",
        "application_date": "2026-12-28",
    })
    assert unauth.status_code == 401

    with client.session_transaction() as sess:
        sess["user_id"] = "student_a"

    # Client-supplied student_id mismatch rejected
    spoof = client.post("/api/applications", json={
        "student_id": "student_b",
        "company_name": "Google",
        "role_title": "SDE Intern",
        "application_date": "2026-12-28",
    })
    assert spoof.status_code == 403

    # First legitimate application succeeds immediately
    first = client.post("/api/applications", json={
        "company_name": "Google",
        "role_title": "Software Engineer Intern",
        "application_date": "2026-12-28",
        "status": "Applied",
    })
    assert first.status_code == 201
    first_id = first.get_json()["app_id"]

    # Second identical submission returns 409 warning and does NOT save
    warn = client.post("/api/applications", json={
        "company_name": " google ",
        "role_title": "SOFTWARE ENGINEER INTERN",
        "application_date": "2026-12-28",
        "status": "Interview",
    })
    assert warn.status_code == 409
    warn_data = warn.get_json()
    assert warn_data["success"] is False
    assert warn_data["possible_duplicate"] is True
    assert warn_data["requires_confirmation"] is True
    assert warn_data["match_level"] == "high"
    assert warn_data["matched_fields"] == ["company", "role", "application_date"]
    assert warn_data["existing_application"]["id"] == first_id
    assert warn_data["existing_application"]["status"] == "Applied"

    # Cancel (no confirm sent) -> dashboard count remains 1
    stats_after_cancel = client.get("/api/applications/stats").get_json()["counts"]
    assert stats_after_cancel["Total"] == 1
    assert stats_after_cancel["Applied"] == 1

    # Revalidation runs even with a confirmation token
    token = warn_data["confirmation_token"]
    bad_reval = client.post("/api/applications", json={
        "company_name": "",
        "role_title": "SOFTWARE ENGINEER INTERN",
        "application_date": "2026-12-28",
        "duplicate_confirmation_token": token,
    })
    assert bad_reval.status_code == 400

    # Continue Anyway with valid token creates a separate record
    confirmed = client.post("/api/applications", json={
        "company_name": " google ",
        "role_title": "SOFTWARE ENGINEER INTERN",
        "application_date": "2026-12-28",
        "status": "Interview",
        "duplicate_confirmation_token": token,
    })
    assert confirmed.status_code == 201
    second_id = confirmed.get_json()["app_id"]
    assert second_id != first_id

    # Repeated confirmation with same token creates NO third record
    replay = client.post("/api/applications", json={
        "company_name": " google ",
        "role_title": "SOFTWARE ENGINEER INTERN",
        "application_date": "2026-12-28",
        "status": "Interview",
        "duplicate_confirmation_token": token,
    })
    assert replay.status_code == 409

    # Existing record untouched and counts accurate (1 Applied + 1 Interview = 2 Total)
    apps = get_job_applications("student_a", db_path=temp_db)
    assert len(apps) == 2
    first_record = get_job_application_by_id(first_id, "student_a", db_path=temp_db)
    assert first_record["status"] == "Applied"

    stats_after_confirm = client.get("/api/applications/stats").get_json()["counts"]
    assert stats_after_confirm["Total"] == 2
    assert stats_after_confirm["Applied"] == 1
    assert stats_after_confirm["Interview"] == 1


def test_different_date_does_not_warn(api_app: Flask, temp_db: str):
    client = api_app.test_client()
    with client.session_transaction() as sess:
        sess["user_id"] = "student_a"

    save_job_application(
        app_id="old-app",
        student_id="student_a",
        company_name="Amazon",
        role_title="SDE Intern",
        status="Rejected",
        application_date="2026-01-10",
        db_path=temp_db,
    )
    res = client.post("/api/applications", json={
        "company_name": "Amazon",
        "role_title": "SDE Intern",
        "application_date": "2026-12-28",
    })
    assert res.status_code == 201


def test_postgres_sql_translation_smoke():
    sqlite_sql = (
        "SELECT id, company_name, role_title, status, application_date "
        "FROM job_applications "
        "WHERE student_id = ? AND LOWER(company_name) LIKE ? ESCAPE '\\' "
        "ORDER BY application_date DESC, created_at DESC LIMIT ?"
    )
    pg_sql = translate_sql_for_postgres(sqlite_sql)
    assert "?" not in pg_sql
    assert pg_sql.count("%s") == 3
    assert "ESCAPE '\\'" in pg_sql


def test_jobs_py_syntax_and_saved_internship_convert_date():
    """Verify edited routes/jobs.py parses cleanly and today's ISO date matches duplicate check."""
    jobs_src = Path("routes/jobs.py").read_text(encoding="utf-8")
    ast.parse(jobs_src)
    today = datetime.date.today().isoformat()
    assert normalize_application_date(today) == today
