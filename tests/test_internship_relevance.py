"""Comprehensive tests for Internship Relevance Score & Skill Gap Analysis."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from flask import Flask

from blueprints.internship_relevance import internship_relevance_bp
from db.migrations import _migration_026_roadmap_task_progress
from utils.csrf import CSRFError, csrf, generate_csrf
from utils.internship_relevance_service import (
    _MATCH_CACHE,
    DISCLAIMER_TEXT,
    calculate_internship_relevance,
    clear_relevance_cache,
    extract_internship_requirements,
    match_skill_pair,
    normalize_skill,
    resolve_student_skill_profile,
    score_internships_for_student,
)
from utils.persistent_db import translate_sql_for_postgres


def _init_db(db_path: Path) -> None:
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(
        """
        CREATE TABLE analyses (
            id TEXT PRIMARY KEY,
            resume_filename TEXT NOT NULL,
            company_name TEXT NOT NULL,
            job_description TEXT,
            results_json TEXT NOT NULL,
            student_id TEXT NOT NULL,
            version_number INTEGER DEFAULT 1,
            target_role TEXT DEFAULT 'Software Engineer',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    _migration_026_roadmap_task_progress(conn.cursor())
    conn.execute(
        """
        INSERT INTO analyses (id, resume_filename, company_name, target_role, results_json, student_id, version_number)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "an_a_v1",
            "alice_v1.pdf",
            "General",
            "Backend Developer",
            json.dumps(
                {
                    "resume_analysis": {
                        "skills": ["Python", "Flask", "SQL", "Git"],
                        "projects": ["Built a Python Flask REST API with SQLite"],
                    }
                }
            ),
            "stu_a",
            1,
        ),
    )
    conn.execute(
        """
        INSERT INTO analyses (id, resume_filename, company_name, target_role, results_json, student_id, version_number)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "an_a_v2",
            "alice_v2.pdf",
            "General",
            "Backend Developer",
            json.dumps(
                {
                    "resume_analysis": {
                        "skills": ["Python", "Flask", "SQL", "Git", "Docker", "AWS", "REST APIs"],
                        "projects": ["Deployed a Dockerized Python Flask REST API on AWS"],
                    }
                }
            ),
            "stu_a",
            2,
        ),
    )
    conn.execute(
        """
        INSERT INTO analyses (id, resume_filename, company_name, target_role, results_json, student_id, version_number)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "an_b_v1",
            "bob_v1.pdf",
            "General",
            "Frontend Developer",
            json.dumps({"resume_analysis": {"skills": ["React", "TypeScript"]}}),
            "stu_b",
            1,
        ),
    )
    conn.commit()
    conn.close()


def _make_app(db_path: Path) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(Path(__file__).resolve().parent.parent / "templates"),
    )
    app.config.update(
        SECRET_KEY="test-secret-ir",
        TESTING=True,
        DATABASE_PATH=str(db_path),
        USE_APP_DB_PATH=True,
        WTF_CSRF_ENABLED=True,
    )
    csrf.init_app(app)

    @app.errorhandler(CSRFError)
    def handle_csrf(exc):
        return {"ok": False, "error": {"code": "csrf_error", "message": str(exc)}}, 400

    @app.route("/api/test-csrf")
    def get_csrf():
        return {"token": generate_csrf()}

    app.register_blueprint(internship_relevance_bp)
    return app


def test_exact_alias_and_non_equivalence_guardrails():
    # Exact match
    exact = match_skill_pair("Python", "Python")
    assert exact is not None and exact["matched_via"] == "exact"

    # Validated aliases
    for raw, canon in (
        ("JS", "JavaScript"),
        ("Node", "Node.js"),
        ("Postgres", "PostgreSQL"),
        ("ReactJS", "React"),
        ("Mongo", "MongoDB"),
        ("Git Hub", "GitHub"),
    ):
        hit = match_skill_pair(raw, canon)
        assert hit is not None, f"Expected alias match {raw} -> {canon}"
        assert hit["canonical_skill"] == normalize_skill(canon)["canonical"]

    # Unrelated skills must NEVER match
    for a, b in (
        ("Python", "Java"),
        ("Java", "JavaScript"),
        ("MySQL", "MongoDB"),
        ("HTML", "React"),
        ("C", "C++"),
        ("C", "CSS"),
    ):
        assert match_skill_pair(a, b) is None, f"False match {a} vs {b}"


def test_weighted_scoring_redistribution_and_boundaries():
    clear_relevance_cache()
    listing_full = {
        "id": "i1",
        "title": "Python Backend Developer Intern",
        "company": "Example Corp",
        "location": "Bengaluru",
        "work_mode": "On-site",
        "duration": "6 Months",
        "batch_eligibility": "2026 Batch",
        "required_skills": ["Python", "Flask", "SQL", "REST APIs"],
        "preferred_skills": ["Docker", "AWS"],
        "description": "Develop backend APIs and work with databases.",
    }
    profile = {
        "student_id": "s1",
        "analysis_id": "a1",
        "selected_role": "Backend Developer",
        "skills": [
            {"raw": "Python", "canonical": "Python", "category": "programming_languages", "source": "Resume", "verification": "resume_extracted"},
            {"raw": "Flask", "canonical": "Flask", "category": "frameworks_libraries", "source": "Resume", "verification": "resume_extracted"},
            {"raw": "SQL", "canonical": "SQL", "category": "programming_languages", "source": "Resume", "verification": "resume_extracted"},
            {"raw": "REST APIs", "canonical": "REST APIs", "category": "frameworks_libraries", "source": "Resume", "verification": "resume_extracted"},
            {"raw": "Docker", "canonical": "Docker", "category": "dev_tools", "source": "Student declared", "verification": "student_declared"},
        ],
        "projects": ["Built a Python Flask REST API with SQL"],
        "experience": [],
        "has_project_evidence": True,
    }

    res = calculate_internship_relevance(profile, listing_full)
    assert res["disclaimer"] == DISCLAIMER_TEXT
    assert res["can_apply"] is True
    assert 0.0 <= res["relevance_score"] <= 100.0

    # Contribution sum equals final score (within rounding tolerance)
    contrib_sum = sum(c["contribution"] for c in res["score_breakdown"] if c["available"])
    assert abs(contrib_sum - res["relevance_score"]) <= 0.4

    # Insufficient evidence flagged for student_declared matched skill
    assert "Docker" in res["insufficient_evidence_skills"]
    assert any(m["skill"] == "AWS" for m in res["missing_preferred_skills"])

    # Mandatory eligibility warnings remain visible even with high score
    assert any("On-site location" in w for w in res["important_requirements"]["warnings"])

    # No preferred skills -> weight redistributed transparently without penalty
    listing_no_pref = {**listing_full, "id": "i2", "preferred_skills": []}
    res_np = calculate_internship_relevance(profile, listing_no_pref)
    pref_row = next(r for r in res_np["score_breakdown"] if r["key"] == "preferred_skills")
    req_row = next(r for r in res_np["score_breakdown"] if r["key"] == "required_skills")
    assert pref_row["available"] is False
    assert abs(req_row["effective_weight"] - 0.75) < 0.01  # 0.60 / 0.80

    # Empty internship requirements -> no crash, unavailable score
    empty_res = calculate_internship_relevance(profile, {"id": "empty", "title": "TBD", "description": ""})
    assert empty_res["relevance_score"] is None
    assert empty_res["has_sufficient_data"] is False
    assert empty_res["can_apply"] is True

    # Empty student skill profile -> still allowed to apply
    empty_profile = {
        "student_id": "s2",
        "analysis_id": None,
        "selected_role": None,
        "skills": [],
        "projects": [],
        "experience": [],
        "has_project_evidence": False,
    }
    ep_res = calculate_internship_relevance(empty_profile, listing_full)
    assert ep_res["relevance_score"] == 0.0
    assert ep_res["can_apply"] is True
    assert len(ep_res["missing_required_skills"]) == 4


def test_free_text_requirement_extraction_separates_required_and_preferred():
    listing = {
        "id": "custom",
        "title": "Backend Intern",
        "description": (
            "Required skills: Python, Flask, REST APIs, SQL.\n"
            "Preferred skills: Docker, AWS.\n"
            "Responsibilities:\n"
            "- Develop backend APIs.\n"
            "- Work with databases."
        ),
    }
    req = extract_internship_requirements(listing)
    assert "Python" in req["required_skills"]
    assert "Flask" in req["required_skills"]
    assert "Docker" in req["preferred_skills"]
    assert "AWS" in req["preferred_skills"]
    assert "Develop" not in req["required_skills"]
    assert any("Develop backend APIs" in line for line in req["responsibilities"])


def test_cache_invalidation_resume_version_switch_and_isolation(tmp_path):
    db_path = tmp_path / "ir.db"
    _init_db(db_path)
    clear_relevance_cache()

    p_v1 = resolve_student_skill_profile(student_id="stu_a", analysis_id="an_a_v1", db_path=str(db_path))
    p_v2 = resolve_student_skill_profile(student_id="stu_a", analysis_id="an_a_v2", db_path=str(db_path))
    listing = {
        "id": "i-cache",
        "title": "Backend Developer Intern",
        "required_skills": ["Python", "Flask", "REST APIs", "SQL"],
        "preferred_skills": ["Docker", "AWS"],
        "description": "Backend API intern.",
    }
    r_v1 = calculate_internship_relevance(p_v1, listing)
    r_v2 = calculate_internship_relevance(p_v2, listing)
    assert r_v2["relevance_score"] > r_v1["relevance_score"]
    assert len(_MATCH_CACHE) >= 2

    # Cross-student resume access rejected
    try:
        resolve_student_skill_profile(student_id="stu_a", analysis_id="an_b_v1", db_path=str(db_path))
        assert False, "Expected PermissionError for cross-student analysis"
    except PermissionError:
        pass


def test_api_endpoints_low_score_apply_compare_and_save_roadmap(tmp_path):
    db_path = tmp_path / "api.db"
    _init_db(db_path)
    clear_relevance_cache()
    app = _make_app(db_path)
    client = app.test_client()

    with client.session_transaction() as sess:
        sess["user"] = {"id": "stu_a", "role": "student"}
        sess["user_id"] = "stu_a"

    # Cross-student query param blocked
    assert client.get("/api/v1/internships/relevance?student_id=stu_b").status_code == 403

    # Listing returns all internships including low-score ones with can_apply=True
    list_resp = client.get("/api/v1/internships/relevance?analysis_id=an_a_v1")
    assert list_resp.status_code == 200
    items = list_resp.get_json()["internships"]
    assert len(items) >= 2
    assert all(i["can_apply"] is True for i in items)

    # Compare 2 internships
    tok = client.get("/api/test-csrf").get_json()["token"]
    cmp_resp = client.post(
        "/api/v1/internships/compare",
        headers={"X-CSRFToken": tok},
        json={"internship_ids": [items[0]["id"], items[1]["id"]], "analysis_id": "an_a_v1"},
    )
    assert cmp_resp.status_code == 200
    assert len(cmp_resp.get_json()["comparisons"]) == 2

    # Custom JD calculate endpoint
    calc_resp = client.post(
        "/api/v1/internships/relevance/calculate",
        headers={"X-CSRFToken": tok},
        json={
            "title": "Python Backend Intern",
            "required_skills": "Python, Flask, SQL",
            "preferred_skills": "Docker",
            "analysis_id": "an_a_v1",
        },
    )
    assert calc_resp.status_code == 200
    assert calc_resp.get_json()["analysis"]["relevance_score"] > 60

    # Save roadmap tasks into existing roadmap_task_progress table
    save_resp = client.post(
        f"/api/v1/internships/{items[0]['id']}/save-roadmap",
        headers={"X-CSRFToken": tok},
        json={"analysis_id": "an_a_v1", "tasks": ["Week 1: Learn Docker"]},
    )
    assert save_resp.status_code == 201
    assert save_resp.get_json()["saved_count"] == 1

    # Cross-student save rejected
    forbidden_save = client.post(
        f"/api/v1/internships/{items[0]['id']}/save-roadmap",
        headers={"X-CSRFToken": tok},
        json={"analysis_id": "an_b_v1", "tasks": ["Week 1: Learn React"]},
    )
    assert forbidden_save.status_code == 403

    # PostgreSQL SQL translation smoke
    pg_sql = translate_sql_for_postgres(
        "SELECT id FROM roadmap_task_progress WHERE student_id = ? AND analysis_id = ?",
        has_params=True,
    )
    assert "%s" in pg_sql and "?" not in pg_sql

    # Low-score sorting sanity check
    empty_profile = resolve_student_skill_profile(student_id="stu_a", declared_skills=[])
    low_scored = score_internships_for_student(empty_profile)
    assert all(item["can_apply"] is True for item in low_scored)
