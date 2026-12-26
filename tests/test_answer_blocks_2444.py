import json
import os
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from utils.answer_blocks_service import (
    AnswerBlockError,
    build_prefill_blocks_from_context,
    create_answer_block,
    delete_answer_block,
    ensure_answer_blocks_table,
    list_answer_blocks,
    load_student_resume_context,
    mark_answer_block_reviewed,
    regenerate_answer_block,
    update_answer_block,
)

REPO_ROOT = Path(__file__).resolve().parent.parent

try:
    from routes import create_app  # type: ignore

    _HAS_FLASK_APP = True
except Exception:
    create_app = None
    _HAS_FLASK_APP = False

try:
    import jinja2  # type: ignore

    _HAS_JINJA2 = True
except Exception:
    jinja2 = None
    _HAS_JINJA2 = False

try:
    from utils.student_data_exporter import (
        build_student_data_export_manifest,
        generate_student_data_zip_package,
        stream_student_data_json_chunks,
    )

    _HAS_EXPORTER = True
except Exception:
    build_student_data_export_manifest = None
    generate_student_data_zip_package = None
    stream_student_data_json_chunks = None
    _HAS_EXPORTER = False


SAMPLE_RESUME_TEXT = """Priya Nair
priya@example.edu | +91 9876543210 | linkedin.com/in/priyanair

SUMMARY
Final-year Computer Science student specializing in Python backend services and SQL analytics.

SKILLS
Python, Flask, PostgreSQL, Docker, PyTest, REST APIs

PROJECTS
Campus Placement Copilot — Built an ATS scoring engine with Python and SQLite serving 300+ students.
Distributed Queue Monitor — Added Redis worker health dashboards cutting triage time by 35%.

EDUCATION
B.Tech Computer Science, NIT Calicut (2022 - 2026) | CGPA: 8.8
"""


class TestAnswerBlocksService2444(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self.db_path = self._tmp.name
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE users (
                    id TEXT PRIMARY KEY,
                    name TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE student_profiles (
                    student_id TEXT PRIMARY KEY,
                    full_name TEXT,
                    department TEXT,
                    college TEXT,
                    grad_year INTEGER,
                    target_role TEXT,
                    target_company TEXT,
                    skills_json TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE analyses (
                    id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL,
                    company_name TEXT,
                    target_role TEXT,
                    resume_text TEXT,
                    results_json TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute("INSERT INTO users (id, name) VALUES ('stu_a', 'Priya Nair')")
            conn.execute("INSERT INTO users (id, name) VALUES ('stu_b', 'Rohan Verma')")
            conn.execute(
                """
                INSERT INTO student_profiles (
                    student_id, full_name, department, college, grad_year, target_role, skills_json
                ) VALUES ('stu_a', 'Priya Nair', 'CSE', 'NIT Calicut', 2026, 'Backend Engineer', ?)
                """,
                (json.dumps(["Python", "SQL", "Docker"]),),
            )
            results_payload = {
                "summary": "Backend-focused CS undergrad with production Python API experience.",
                "strengths": [
                    "Quantified latency reduction (35%) across queue monitoring project",
                    "Strong relational SQL and automated testing discipline",
                ],
                "matched_skills": ["Python", "SQL", "PyTest"],
                "extracted_resume_text": SAMPLE_RESUME_TEXT,
            }
            conn.execute(
                """
                INSERT INTO analyses (id, student_id, company_name, target_role, resume_text, results_json, created_at)
                VALUES ('an_a1', 'stu_a', 'Stripe', 'Backend Engineer', ?, ?, '2026-12-20T10:00:00+00:00')
                """,
                (SAMPLE_RESUME_TEXT, json.dumps(results_payload)),
            )
            conn.commit()

    def tearDown(self):
        if os.path.exists(self.db_path):
            os.unlink(self.db_path)

    def test_prefill_and_regenerate_from_resume_data(self):
        blocks = list_answer_blocks("stu_a", auto_prefill=True, db_path=self.db_path)
        by_key = {b["template_key"]: b for b in blocks}
        self.assertEqual(set(by_key.keys()), {"about_me", "strengths", "projects", "notice_period"})
        self.assertIn("Python", by_key["about_me"]["content"])
        self.assertIn("35%", by_key["strengths"]["content"])
        self.assertIn("Campus Placement Copilot", by_key["projects"]["content"])
        self.assertIn("Class of 2026", by_key["notice_period"]["content"])

        # Student edits Projects block and adds a custom block
        updated = update_answer_block(
            "stu_a",
            by_key["projects"]["id"],
            {"content": "Temporary manual note"},
            db_path=self.db_path,
        )
        self.assertEqual(updated["content"], "Temporary manual note")

        custom = create_answer_block(
            "stu_a",
            {
                "title": "Why Open Source",
                "category": "general",
                "content": "I enjoy collaborating on reproducible tools.",
            },
            db_path=self.db_path,
        )

        # Update resume analysis to v2 and regenerate pre-filled blocks
        new_resume = SAMPLE_RESUME_TEXT.replace(
            "Distributed Queue Monitor — Added Redis worker health dashboards cutting triage time by 35%.",
            "Placement Webhook Relay — Shipped resilient retries in Go & Redis handling 10k events/day.",
        )
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO analyses (id, student_id, company_name, target_role, resume_text, results_json, created_at)
                VALUES ('an_a2', 'stu_a', 'Razorpay', 'SDE-1', ?, ?, '2026-12-24T09:00:00+00:00')
                """,
                (new_resume, json.dumps({"extracted_resume_text": new_resume})),
            )
            conn.commit()

        regen_single = regenerate_answer_block("stu_a", by_key["projects"]["id"], db_path=self.db_path)
        self.assertIn("Placement Webhook Relay", regen_single["block"]["content"])

        # Bulk regenerate refreshes templates while keeping custom blocks intact
        regen_all = regenerate_answer_block("stu_a", db_path=self.db_path)
        self.assertEqual(regen_all["updated_count"], 4)
        all_titles = {b["title"]: b for b in regen_all["blocks"]}
        self.assertIn("Why Open Source", all_titles)
        self.assertEqual(all_titles["Why Open Source"]["id"], custom["id"])

    def test_create_edit_review_and_delete_lifecycle_with_strict_privacy(self):
        created = create_answer_block(
            "stu_a",
            {
                "title": "Expected CTC Note",
                "category": "general",
                "content": "Flexible as per campus policy.",
            },
            db_path=self.db_path,
        )
        self.assertRegex(created["last_reviewed_date"], r"^\d{4}-\d{2}-\d{2}$")

        # Mark reviewed manually & edit
        reviewed = mark_answer_block_reviewed("stu_a", created["id"], db_path=self.db_path)
        self.assertEqual(reviewed["id"], created["id"])

        edited = update_answer_block(
            "stu_a",
            created["id"],
            {"title": "Compensation Expectation", "content": "Open to standard entry-level package."},
            db_path=self.db_path,
        )
        self.assertEqual(edited["title"], "Compensation Expectation")
        self.assertEqual(edited["content"], "Open to standard entry-level package.")

        # Student B cannot view, edit, review, regenerate, or delete Student A's blocks
        blocks_b = list_answer_blocks("stu_b", auto_prefill=False, db_path=self.db_path)
        self.assertEqual(blocks_b, [])

        with self.assertRaises(AnswerBlockError) as ctx_edit:
            update_answer_block("stu_b", created["id"], {"content": "Hijacked"}, db_path=self.db_path)
        self.assertEqual(ctx_edit.exception.status_code, 404)

        with self.assertRaises(AnswerBlockError) as ctx_rev:
            mark_answer_block_reviewed("stu_b", created["id"], db_path=self.db_path)
        self.assertEqual(ctx_rev.exception.status_code, 404)

        with self.assertRaises(AnswerBlockError) as ctx_regen:
            regenerate_answer_block("stu_b", created["id"], db_path=self.db_path)
        self.assertEqual(ctx_regen.exception.status_code, 404)

        with self.assertRaises(AnswerBlockError) as ctx_del:
            delete_answer_block("stu_b", created["id"], db_path=self.db_path)
        self.assertEqual(ctx_del.exception.status_code, 404)

        # Student A can delete own block cleanly
        self.assertTrue(delete_answer_block("stu_a", created["id"], db_path=self.db_path))
        with self.assertRaises(AnswerBlockError):
            delete_answer_block("stu_a", created["id"], db_path=self.db_path)

    def test_validation_rejects_blank_or_invalid_inputs(self):
        with self.assertRaises(AnswerBlockError):
            create_answer_block("stu_a", {"title": "A", "content": "ok"}, db_path=self.db_path)
        with self.assertRaises(AnswerBlockError):
            create_answer_block("stu_a", {"title": "Valid", "content": "   "}, db_path=self.db_path)
        with self.assertRaises(AnswerBlockError):
            create_answer_block(
                "stu_a",
                {"title": "Valid", "content": "ok", "category": "invalid_cat"},
                db_path=self.db_path,
            )

    def test_template_and_navigation_wiring(self):
        tpl = (REPO_ROOT / "templates" / "answer_blocks.html").read_text(encoding="utf-8")
        for required_marker in (
            "btn-copy-block",
            "btn-edit-block",
            "btn-delete-block",
            "btn-review-block",
            "btn-regen-block",
            "btnRegenerateAllBlocks",
            "Last reviewed:",
            "/api/answer-blocks",
        ):
            self.assertIn(required_marker, tpl)

        base_tpl = (REPO_ROOT / "templates" / "base.html").read_text(encoding="utf-8")
        self.assertIn('href="/answer-blocks"', base_tpl)

        if _HAS_JINJA2:
            env = jinja2.Environment()
            env.parse(tpl, filename="templates/answer_blocks.html")


@unittest.skipUnless(_HAS_EXPORTER, "Exporter dependencies not installed")
class TestAnswerBlocksDataExport2444(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self.db_path = self._tmp.name
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "CREATE TABLE users (id TEXT PRIMARY KEY, name TEXT, email TEXT)"
            )
            conn.execute(
                "INSERT INTO users (id, name, email) VALUES ('exp_a', 'Alice', 'alice@example.edu')"
            )
            conn.execute(
                "INSERT INTO users (id, name, email) VALUES ('exp_b', 'Bob', 'bob@example.edu')"
            )
            ensure_answer_blocks_table(conn)
            conn.commit()

        create_answer_block(
            "exp_a",
            {"title": "Alice Bio", "category": "about_me", "content": "Alice reusable bio"},
            db_path=self.db_path,
        )
        create_answer_block(
            "exp_b",
            {"title": "Bob Secret", "category": "about_me", "content": "Bob private answer"},
            db_path=self.db_path,
        )

    def tearDown(self):
        if os.path.exists(self.db_path):
            os.unlink(self.db_path)

    @contextmanager
    def _conn_ctx(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def test_answer_blocks_included_and_scoped_in_manifest_stream_and_zip(self):
        with patch("utils.student_data_exporter.get_db_connection", side_effect=self._conn_ctx):
            manifest = build_student_data_export_manifest("exp_a")
            streamed = json.loads("".join(stream_student_data_json_chunks("exp_a")))
            zip_buf = generate_student_data_zip_package("exp_a")

        self.assertEqual(manifest["summary_counts"]["answer_blocks_count"], 1)
        self.assertEqual(len(manifest["answer_blocks"]), 1)
        self.assertEqual(manifest["answer_blocks"][0]["title"], "Alice Bio")
        self.assertEqual(manifest["answer_blocks"][0]["content"], "Alice reusable bio")
        self.assertIn("last_reviewed_date", manifest["answer_blocks"][0])

        self.assertEqual(streamed["summary_counts"]["answer_blocks_count"], 1)
        self.assertEqual(len(streamed["answer_blocks"]), 1)

        with zipfile.ZipFile(zip_buf, "r") as zf:
            names = set(zf.namelist())
            self.assertIn("answer_blocks.json", names)
            exported_blocks = json.loads(zf.read("answer_blocks.json").decode("utf-8"))
            self.assertEqual(len(exported_blocks), 1)
            self.assertEqual(exported_blocks[0]["title"], "Alice Bio")
            self.assertNotIn("Bob Secret", zf.read("student_placement_data_complete.json").decode("utf-8"))


@unittest.skipUnless(_HAS_FLASK_APP, "Flask app dependencies not installed")
class TestAnswerBlocksRoutes2444(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self._tmp.close()
        self.app = create_app(
            {"TESTING": True, "DATABASE_PATH": self._tmp.name, "WTF_CSRF_ENABLED": False}
        )
        self.client_a = self.app.test_client()
        self.client_b = self.app.test_client()

    def tearDown(self):
        if os.path.exists(self._tmp.name):
            os.unlink(self._tmp.name)

    def test_private_api_crud_and_cross_student_isolation(self):
        with self.client_a.session_transaction() as sess:
            sess["user_id"] = "flask_stu_a"
        with self.client_b.session_transaction() as sess:
            sess["user_id"] = "flask_stu_b"

        page = self.client_a.get("/answer-blocks")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Portal Answer Blocks Library", page.data)

        res_create = self.client_a.post(
            "/api/answer-blocks",
            json={"title": "Portal Bio", "category": "about_me", "content": "A's private bio"},
        )
        self.assertEqual(res_create.status_code, 201)
        block_id = res_create.get_json()["block"]["id"]

        res_b_get = self.client_b.get("/api/answer-blocks")
        b_ids = [b["id"] for b in res_b_get.get_json()["blocks"]]
        self.assertNotIn(block_id, b_ids)

        res_b_edit = self.client_b.put(f"/api/answer-blocks/{block_id}", json={"content": "Hack"})
        self.assertEqual(res_b_edit.status_code, 404)

        res_a_del = self.client_a.delete(f"/api/answer-blocks/{block_id}")
        self.assertEqual(res_a_del.status_code, 200)


if __name__ == "__main__":
    unittest.main()
