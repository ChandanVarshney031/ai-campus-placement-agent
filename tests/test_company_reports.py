"""Tests for Company Information Issue Reporting and Maintainer Review System."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest
from flask import Flask

import config
from blueprints.company_reports import company_reports_bp
from db.migrations import (
    _migration_029_company_information_reports,
    rollback_029_company_information_reports,
)
from utils.company_reports_service import (
    ISSUE_CATEGORIES,
    CompanyNotFoundError,
    CompanyReportValidationError,
    list_reports_admin,
    list_student_reports,
    submit_company_report,
    update_report_status_admin,
)
from utils.persistent_db import translate_sql_for_postgres
from utils.rate_limiter import limiter


def _init_temp_db(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(
            """
            CREATE TABLE users (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE company_profiles (
                id TEXT PRIMARY KEY,
                company_name TEXT UNIQUE NOT NULL,
                eligibility TEXT,
                careers_url TEXT,
                overview TEXT,
                approval_status TEXT DEFAULT 'approved',
                hiring_workflow_json TEXT DEFAULT '[]'
            )
            """
        )
        conn.execute(
            "INSERT INTO users (id, name, email, password_hash) VALUES ('stu_a', 'Alice', 'a@example.com', 'x')"
        )
        conn.execute(
            "INSERT INTO users (id, name, email, password_hash) VALUES ('stu_b', 'Bob', 'b@example.com', 'x')"
        )
        conn.execute(
            "INSERT INTO users (id, name, email, password_hash) VALUES ('admin_1', 'Admin', 'adm@example.com', 'x')"
        )
        conn.execute(
            """
            INSERT INTO company_profiles (id, company_name, eligibility, careers_url, overview, approval_status)
            VALUES ('comp-google', 'Google', 'CGPA >= 7.5', 'https://careers.google.com', 'Original Google overview.', 'approved')
            """
        )
        conn.execute(
            """
            INSERT INTO company_profiles (id, company_name, eligibility, careers_url, overview, approval_status)
            VALUES ('comp-acme', 'Acme Corp', 'CGPA >= 7.0', 'https://acme.example.com', 'Original Acme overview.', 'approved')
            """
        )
        conn.execute(
            """
            INSERT INTO company_profiles (id, company_name, eligibility, careers_url, overview, approval_status)
            VALUES ('comp-draft', 'Hidden Draft Co', 'N/A', 'https://draft.example.com', 'Unapproved.', 'pending')
            """
        )
        _migration_029_company_information_reports(conn.cursor())
        conn.commit()
    finally:
        conn.close()


@pytest.fixture()
def temp_db(tmp_path: Path) -> str:
    limiter.reset()
    db_file = tmp_path / "company_reports_test.db"
    _init_temp_db(db_file)
    return str(db_file)


@pytest.fixture()
def test_app(temp_db: str) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(Path("templates").resolve()),
    )
    app.config["SECRET_KEY"] = "test-company-reports-secret"
    app.config["TESTING"] = True
    app.config["ADMIN_SECRET_KEY"] = "test-admin-key-123"
    app.jinja_env.globals["csrf_token"] = lambda: "test-csrf"
    app.register_blueprint(company_reports_bp)
    return app


def test_migration_upgrade_and_rollback(tmp_path: Path):
    db_file = tmp_path / "mig029.db"
    conn = sqlite3.connect(str(db_file))
    try:
        conn.execute(
            "CREATE TABLE users (id TEXT PRIMARY KEY, name TEXT, email TEXT, password_hash TEXT)"
        )
        cursor = conn.cursor()
        _migration_029_company_information_reports(cursor)
        tables = {
            r[0] for r in cursor.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert "company_information_reports" in tables
        assert "company_report_status_history" in tables

        # Idempotent re-run
        _migration_029_company_information_reports(cursor)

        rollback_029_company_information_reports(cursor)
        tables_after = {
            r[0] for r in cursor.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert "company_information_reports" not in tables_after
        assert "company_report_status_history" not in tables_after
    finally:
        conn.close()


def test_student_report_validation_and_persistence(temp_db: str):
    # All 10 categories are valid
    assert len(ISSUE_CATEGORIES) == 10

    # Invalid company rejected
    with pytest.raises(CompanyNotFoundError):
        submit_company_report(
            student_id="stu_a",
            company_id="non-existent",
            issue_category="application_link",
            explanation="This link returns a 404 error page.",
            db_path=temp_db,
        )

    # Unapproved company cannot be targeted
    with pytest.raises(CompanyNotFoundError):
        submit_company_report(
            student_id="stu_a",
            company_id="comp-draft",
            issue_category="application_link",
            explanation="Draft company should not be reportable.",
            db_path=temp_db,
        )

    # Invalid category rejected
    with pytest.raises(CompanyReportValidationError):
        submit_company_report(
            student_id="stu_a",
            company_id="comp-google",
            issue_category="made_up_category",
            explanation="Some valid explanation text.",
            db_path=temp_db,
        )

    # Explanation required for 'other'
    with pytest.raises(CompanyReportValidationError):
        submit_company_report(
            student_id="stu_a",
            company_id="comp-google",
            issue_category="other",
            explanation="   ",
            db_path=temp_db,
        )

    # Too short / meaningless explanation rejected
    for bad_text in ("short", "..........", "--- --- ---"):
        with pytest.raises(CompanyReportValidationError):
            submit_company_report(
                student_id="stu_a",
                company_id="comp-google",
                issue_category="eligibility_criteria",
                explanation=bad_text,
                db_path=temp_db,
            )

    # Invalid URL rejected
    for bad_url in ("javascript:alert(1)", "ftp://example.com/file", "not-a-url", "https://bad url.com"):
        with pytest.raises(CompanyReportValidationError):
            submit_company_report(
                student_id="stu_a",
                company_id="comp-google",
                issue_category="application_link",
                explanation="The careers link redirects incorrectly.",
                reference_url=bad_url,
                db_path=temp_db,
            )

    # Optional explanation allowed for non-'other' categories
    res = submit_company_report(
        student_id="stu_a",
        company_id="comp-google",
        issue_category="application_link",
        explanation="",
        reference_url="https://careers.google.com/jobs",
        db_path=temp_db,
    )
    assert res["created"] is True
    assert res["report"]["status"] == "pending"
    assert res["report"]["company_id"] == "comp-google"
    assert "maintainer_notes" not in res["report"]

    # Company profile lookup by name (e.g., from checklist page)
    res_by_name = submit_company_report(
        student_id="stu_a",
        company_name="acme corp",
        issue_category="cgpa_academic_requirements",
        explanation="  Minimum CGPA changed to 7.5 this placement season.  ",
        db_path=temp_db,
    )
    assert res_by_name["created"] is True
    assert res_by_name["report"]["company_id"] == "comp-acme"
    assert res_by_name["report"]["explanation"] == "Minimum CGPA changed to 7.5 this placement season."


def test_duplicate_warning_and_non_blocking_override(temp_db: str):
    first = submit_company_report(
        student_id="stu_a",
        company_id="comp-google",
        issue_category="interview_rounds",
        explanation="There are now 3 technical rounds instead of 2.",
        db_path=temp_db,
    )
    assert first["created"] is True

    warn = submit_company_report(
        student_id="stu_a",
        company_id="comp-google",
        issue_category="interview_rounds",
        explanation="Additional round detail for SRE role.",
        db_path=temp_db,
    )
    assert warn["created"] is False
    assert warn["possible_duplicate"] is True
    assert "recently submitted a similar report" in warn["message"].lower()
    assert "maintainer_notes" not in warn["recent_report"]

    override = submit_company_report(
        student_id="stu_a",
        company_id="comp-google",
        issue_category="interview_rounds",
        explanation="Additional round detail for SRE role.",
        confirm_duplicate=True,
        db_path=temp_db,
    )
    assert override["created"] is True
    assert override["report"]["id"] != first["report"]["id"]
    assert len(list_student_reports("stu_a", db_path=temp_db)) == 2


def test_api_privacy_admin_review_and_content_safety(test_app: Flask, temp_db: str):
    with (
        patch.object(config, "DATABASE_PATH", temp_db),
        patch.object(config, "ADMIN_SECRET_KEY", "test-admin-key-123"),
    ):
        client = test_app.test_client()

        # Unauthenticated student rejected
        unauth = client.post("/api/v1/company-reports", json={
            "company_id": "comp-google",
            "issue_category": "eligibility_criteria",
            "explanation": "CGPA cutoff appears outdated for 2026.",
        })
        assert unauth.status_code == 401

        # Authenticated student A submits report
        with client.session_transaction() as sess:
            sess["user_id"] = "stu_a"

        # Cross-student spoof rejected
        spoof = client.post("/api/v1/company-reports", json={
            "student_id": "stu_b",
            "company_id": "comp-google",
            "issue_category": "eligibility_criteria",
            "explanation": "CGPA cutoff appears outdated for 2026.",
        })
        assert spoof.status_code == 403

        create = client.post("/api/v1/company-reports", json={
            "company_id": "comp-google",
            "issue_category": "salary_package",
            "explanation": "Reported package range is outdated for campus drive.",
        })
        assert create.status_code == 201
        report_id = create.get_json()["report"]["id"]

        # Student A cannot access admin dashboard or APIs even in TESTING mode
        assert client.get("/admin/company-reports").status_code == 403
        assert client.get("/api/v1/admin/company-reports").status_code == 403
        assert client.patch(
            f"/api/v1/admin/company-reports/{report_id}/status",
            json={"status": "resolved"},
        ).status_code == 403

        # Student B cannot see Student A's report
        with client.session_transaction() as sess:
            sess["user_id"] = "stu_b"
        b_reports = client.get("/api/v1/company-reports/mine")
        assert b_reports.status_code == 200
        assert b_reports.get_json()["reports"] == []
        assert client.get("/api/v1/company-reports/mine?student_id=stu_a").status_code == 403

        # Admin reviews report via session
        with client.session_transaction() as sess:
            sess["user_id"] = "admin_1"
            sess["is_admin"] = True

        # Admin list & filters
        listed = client.get("/api/v1/admin/company-reports?status=pending&category=salary_package&company=Google")
        assert listed.status_code == 200
        data = listed.get_json()
        assert data["stats"]["total"] == 1
        assert data["stats"]["pending"] == 1
        assert len(data["reports"]) == 1

        # Admin detail
        detail = client.get(f"/api/v1/admin/company-reports/{report_id}")
        assert detail.status_code == 200
        assert len(detail.get_json()["report"]["status_history"]) == 1

        # Admin saves internal notes
        notes_res = client.patch(
            f"/api/v1/admin/company-reports/{report_id}/notes",
            json={"maintainer_notes": "PRIVATE: Verify with placement cell before updating."},
        )
        assert notes_res.status_code == 200
        assert "PRIVATE:" in notes_res.get_json()["report"]["maintainer_notes"]

        # Admin transitions pending -> under_review -> resolved
        t1 = client.patch(
            f"/api/v1/admin/company-reports/{report_id}/status",
            json={"status": "under_review"},
        )
        assert t1.status_code == 200
        assert t1.get_json()["report"]["status"] == "under_review"

        t2 = client.patch(
            f"/api/v1/admin/company-reports/{report_id}/status",
            json={"status": "resolved"},
        )
        assert t2.status_code == 200
        assert t2.get_json()["report"]["status"] == "resolved"
        assert t2.get_json()["stats"]["resolved"] == 1
        assert len(t2.get_json()["report"]["status_history"]) == 3

        # Invalid direct transition resolved -> dismissed rejected
        bad_t = client.patch(
            f"/api/v1/admin/company-reports/{report_id}/status",
            json={"status": "dismissed"},
        )
        assert bad_t.status_code == 400

        # Same-status transition rejected
        same_t = client.patch(
            f"/api/v1/admin/company-reports/{report_id}/status",
            json={"status": "resolved"},
        )
        assert same_t.status_code == 400

        # Student A sees updated status, NEVER sees maintainer_notes or reviewed_by
        with client.session_transaction() as sess:
            sess.clear()
            sess["user_id"] = "stu_a"
        a_reports = client.get("/api/v1/company-reports/mine").get_json()["reports"]
        assert len(a_reports) == 1
        assert a_reports[0]["status"] == "resolved"
        serialized = json.dumps(a_reports[0])
        assert "maintainer_notes" not in serialized
        assert "PRIVATE:" not in serialized
        assert "reviewed_by" not in serialized

        # Content safety: company_profiles row is 100% untouched
        conn = sqlite3.connect(temp_db)
        try:
            row = conn.execute(
                "SELECT company_name, eligibility, careers_url, overview FROM company_profiles WHERE id='comp-google'"
            ).fetchone()
        finally:
            conn.close()
        assert row == ("Google", "CGPA >= 7.5", "https://careers.google.com", "Original Google overview.")


def test_db_error_returns_500_without_fake_success(test_app: Flask):
    client = test_app.test_client()
    with client.session_transaction() as sess:
        sess["user_id"] = "stu_a"
    with patch("blueprints.company_reports.submit_company_report", side_effect=RuntimeError("db down")):
        res = client.post("/api/v1/company-reports", json={
            "company_id": "comp-google",
            "issue_category": "eligibility_criteria",
            "explanation": "Cutoff mismatch in guide.",
        })
    assert res.status_code == 500
    assert res.get_json()["success"] is False


def test_admin_templates_and_company_buttons_present():
    companies_html = Path("templates/companies.html").read_text(encoding="utf-8")
    checklist_html = Path("templates/company_checklist.html").read_text(encoding="utf-8")
    admin_html = Path("templates/admin_company_reports.html").read_text(encoding="utf-8")
    sugg_html = Path("templates/admin_company_suggestions.html").read_text(encoding="utf-8")
    vers_html = Path("templates/admin_company_versions.html").read_text(encoding="utf-8")

    assert "data-report-company-btn" in companies_html
    assert "Report Incorrect Information" in companies_html
    assert "data-report-company-btn" in checklist_html
    assert "Company Information Reports" in admin_html
    assert "/admin/company-reports" in sugg_html
    assert "/admin/company-reports" in vers_html


def test_postgres_sql_translation_compatibility():
    sqlite_sql = (
        "SELECT id, status FROM company_information_reports "
        "WHERE student_id = ? AND company_id = ? AND issue_category = ? "
        "ORDER BY created_at DESC LIMIT ?"
    )
    pg_sql = translate_sql_for_postgres(sqlite_sql)
    assert "?" not in pg_sql
    assert pg_sql.count("%s") == 4


def test_service_helpers_direct_status_lifecycle(temp_db: str):
    created = submit_company_report(
        student_id="stu_a",
        company_id="comp-acme",
        issue_category="application_deadline",
        explanation="Deadline listed as Oct 2025 instead of Oct 2026.",
        db_path=temp_db,
    )
    rid = created["report"]["id"]
    updated = update_report_status_admin(
        report_id=rid,
        new_status="dismissed",
        reviewer_id="admin_1",
        maintainer_notes="Verified deadline matches campus notice.",
        db_path=temp_db,
    )
    assert updated["status"] == "dismissed"
    listed = list_reports_admin(status="dismissed", db_path=temp_db)
    assert listed["stats"]["dismissed"] == 1
    assert listed["reports"][0]["id"] == rid
