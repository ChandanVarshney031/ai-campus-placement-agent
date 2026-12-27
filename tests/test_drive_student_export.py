"""
Tests for Issue #2437: Coordinator Placement Drive Student List Export.
"""

from __future__ import annotations

import csv
import importlib.util
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from scripts.audit_blueprint_wiring import inspect_template_wiring
from utils.drive_student_export_service import (
    DEFAULT_PUBLIC_COLUMNS,
    SENSITIVE_COLUMNS,
    DriveStudentExportError,
    create_drive,
    export_drive_students,
    get_drive_export_audit_logs,
    preview_drive_students,
    upsert_drive_student,
)
from utils.utc_datetime import parse_utc_datetime

REPO_ROOT = Path(__file__).resolve().parents[1]
_HAS_FLASK = (
    importlib.util.find_spec("flask") is not None
    and importlib.util.find_spec("dotenv") is not None
)


class TestDriveStudentExport2437(unittest.TestCase):
    def _seed_sample_drive(self, db_path: str) -> str:
        drive = create_drive(
            company_name="Acme Systems",
            role_title="Software Engineer",
            drive_date="2026-10-12",
            min_cgpa=7.5,
            allowed_departments=["CSE", "IT"],
            allowed_grad_year=2026,
            max_backlogs=0,
            created_by="coord_01",
            db_path=db_path,
        )
        upsert_drive_student(
            drive_id=drive["id"],
            student_id="stu_1",
            roll_number="22CSE001",
            full_name="Ananya Verma",
            department="CSE",
            grad_year=2026,
            cgpa=8.9,
            active_backlogs=0,
            skills=["Python", "SQL"],
            registration_status="registered",
            eligible=True,
            email="ananya@example.edu",
            phone="+919999900001",
            linkedin_url="https://linkedin.com/in/ananya",
            github_url="https://github.com/ananya",
            db_path=db_path,
        )
        upsert_drive_student(
            drive_id=drive["id"],
            student_id="stu_2",
            roll_number="22IT010",
            full_name="Rohan Das",
            department="IT",
            grad_year=2026,
            cgpa=8.2,
            active_backlogs=0,
            skills="Java, Spring",
            registration_status="eligible",
            eligible=True,
            email="rohan@example.edu",
            phone="+919999900002",
            linkedin_url="https://linkedin.com/in/rohan",
            github_url="https://github.com/rohan",
            db_path=db_path,
        )
        upsert_drive_student(
            drive_id=drive["id"],
            student_id="stu_3",
            roll_number="22ME044",
            full_name="Vikram Rao",
            department="MECH",
            grad_year=2026,
            cgpa=6.9,
            active_backlogs=1,
            registration_status="ineligible",
            eligible=False,
            email="vikram@example.edu",
            phone="+919999900003",
            db_path=db_path,
        )
        return drive["id"]

    def test_selected_columns_only_and_sensitive_excluded_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "export_test.db")
            drive_id = self._seed_sample_drive(db_path)

            # Default columns exclude all sensitive contact details
            default_res = export_drive_students(
                drive_id=drive_id,
                actor_id="coord_01",
                actor_role="coordinator",
                audience="registered",
                export_format="json",
                db_path=db_path,
            )
            self.assertEqual(default_res["columns"], list(DEFAULT_PUBLIC_COLUMNS))
            self.assertEqual(default_res["included_sensitive_fields"], [])
            self.assertEqual(default_res["row_count"], 1)
            row0 = default_res["rows"][0]
            for s_col in SENSITIVE_COLUMNS:
                self.assertNotIn(s_col, row0)

            # Explicit column subset exports strictly those columns only
            subset_csv = export_drive_students(
                drive_id=drive_id,
                actor_id="coord_01",
                actor_role="coordinator",
                audience="eligible",
                selected_columns=["roll_number", "full_name", "cgpa"],
                include_contact_details=False,
                export_format="csv",
                db_path=db_path,
            )
            parsed = list(csv.reader(io.StringIO(subset_csv["csv_content"])))
            self.assertEqual(parsed[0], ["Roll Number", "Full Name", "CGPA"])
            self.assertEqual(len(parsed), 3)  # header + stu_1 + stu_2
            names = {r[1] for r in parsed[1:]}
            self.assertEqual(names, {"Ananya Verma", "Rohan Das"})
            self.assertNotIn("ananya@example.edu", subset_csv["csv_content"])
            self.assertNotIn("9999900001", subset_csv["csv_content"])

    def test_sensitive_fields_require_explicit_opt_in_and_respect_column_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "sensitive_test.db")
            drive_id = self._seed_sample_drive(db_path)

            # Selecting email without explicit include_contact_details=True is rejected
            with self.assertRaises(DriveStudentExportError) as ctx:
                export_drive_students(
                    drive_id=drive_id,
                    actor_id="coord_01",
                    actor_role="coordinator",
                    audience="registered",
                    selected_columns=["full_name", "email"],
                    include_contact_details=False,
                    export_format="csv",
                    db_path=db_path,
                )
            self.assertEqual(ctx.exception.status_code, 400)

            # Even when opt-in is True, only explicitly selected columns are exported
            res = export_drive_students(
                drive_id=drive_id,
                actor_id="admin_01",
                actor_role="admin",
                audience="registered",
                selected_columns=["full_name", "email"],
                include_contact_details=True,
                export_format="json",
                db_path=db_path,
            )
            self.assertEqual(res["columns"], ["full_name", "email"])
            self.assertEqual(res["included_sensitive_fields"], ["email"])
            self.assertEqual(
                res["rows"],
                [{"full_name": "Ananya Verma", "email": "ananya@example.edu"}],
            )
            self.assertNotIn("phone", res["rows"][0])

    def test_each_export_creates_audit_log_entry_while_preview_does_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "audit_test.db")
            drive_id = self._seed_sample_drive(db_path)

            preview = preview_drive_students(
                drive_id=drive_id,
                actor_role="coordinator",
                audience="all",
                selected_columns=["roll_number", "full_name"],
                db_path=db_path,
            )
            self.assertEqual(preview["row_count"], 2)
            self.assertEqual(get_drive_export_audit_logs(drive_id=drive_id, db_path=db_path), [])

            first = export_drive_students(
                drive_id=drive_id,
                actor_id="coord_alex",
                actor_role="coordinator",
                audience="registered",
                selected_columns=["roll_number", "full_name"],
                include_contact_details=False,
                export_format="csv",
                reason="Initial shortlist for Acme HR",
                ip_address="10.0.0.15",
                db_path=db_path,
            )
            second = export_drive_students(
                drive_id=drive_id,
                actor_id="admin_priya",
                actor_role="admin",
                audience="eligible",
                selected_columns=["full_name", "email", "phone"],
                include_contact_details=True,
                export_format="json",
                reason="Final interview contact sheet",
                db_path=db_path,
            )

            logs = get_drive_export_audit_logs(drive_id=drive_id, db_path=db_path)
            self.assertEqual(len(logs), 2)
            by_id = {entry["id"]: entry for entry in logs}
            self.assertIn(first["audit_id"], by_id)
            self.assertIn(second["audit_id"], by_id)

            e1 = by_id[first["audit_id"]]
            self.assertEqual(e1["actor_id"], "coord_alex")
            self.assertEqual(e1["actor_role"], "coordinator")
            self.assertEqual(e1["selected_columns"], ["roll_number", "full_name"])
            self.assertEqual(e1["included_sensitive_fields"], [])
            self.assertFalse(e1["include_contact_details"])
            self.assertEqual(e1["row_count"], 1)
            self.assertEqual(e1["reason"], "Initial shortlist for Acme HR")
            dt_parsed, has_time = parse_utc_datetime(e1["created_at"])
            self.assertIsNotNone(dt_parsed)
            self.assertTrue(has_time)

            e2 = by_id[second["audit_id"]]
            self.assertEqual(e2["actor_role"], "admin")
            self.assertEqual(e2["included_sensitive_fields"], ["email", "phone"])
            self.assertTrue(e2["include_contact_details"])
            self.assertEqual(e2["row_count"], 2)

    def test_only_coordinators_and_admins_allowed_and_csv_formulas_escaped(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "rbac_test.db")
            drive_id = self._seed_sample_drive(db_path)

            upsert_drive_student(
                drive_id=drive_id,
                student_id="stu_formula",
                roll_number="22CSE099",
                full_name="=CMD|'/C calc'!A0",
                department="CSE",
                grad_year=2026,
                cgpa=8.5,
                registration_status="registered",
                eligible=True,
                db_path=db_path,
            )

            for bad_role in ("student", "guest", "", None):
                with self.assertRaises(DriveStudentExportError) as ctx:
                    export_drive_students(
                        drive_id=drive_id,
                        actor_id="stu_1",
                        actor_role=bad_role,  # type: ignore[arg-type]
                        audience="registered",
                        db_path=db_path,
                    )
                self.assertEqual(ctx.exception.status_code, 403)
                with self.assertRaises(DriveStudentExportError) as p_ctx:
                    preview_drive_students(
                        drive_id=drive_id,
                        actor_role=bad_role,  # type: ignore[arg-type]
                        db_path=db_path,
                    )
                self.assertEqual(p_ctx.exception.status_code, 403)

            self.assertEqual(get_drive_export_audit_logs(drive_id=drive_id, db_path=db_path), [])

            res = export_drive_students(
                drive_id=drive_id,
                actor_id="coord_01",
                actor_role="placement_coordinator",
                audience="registered",
                selected_columns=["full_name"],
                export_format="csv",
                db_path=db_path,
            )
            self.assertIn("'=CMD|'/C calc'!A0", res["csv_content"])

    def test_eligible_audience_merges_qualifying_student_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "profiles_test.db")
            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                CREATE TABLE student_profiles (
                    student_id TEXT PRIMARY KEY,
                    full_name TEXT,
                    email TEXT,
                    phone TEXT,
                    department TEXT,
                    grad_year INTEGER,
                    cgpa REAL,
                    skills_json TEXT,
                    linkedin_url TEXT,
                    github_url TEXT,
                    college TEXT
                )
                """
            )
            conn.execute(
                """
                INSERT INTO student_profiles VALUES (
                    'stu_prof_1', 'Neha Kulkarni', 'neha@example.edu', '+919000011111',
                    'CSE', 2026, 8.7, '["Python", "Docker"]', '', '', 'ABC Tech'
                )
                """
            )
            conn.execute(
                """
                INSERT INTO student_profiles VALUES (
                    'stu_prof_low', 'Low Cgpa Student', 'low@example.edu', '+919000022222',
                    'CSE', 2026, 6.2, '["C"]', '', '', 'ABC Tech'
                )
                """
            )
            conn.commit()
            conn.close()

            drive = create_drive(
                company_name="CloudNine",
                role_title="Backend Engineer",
                drive_date="2026-11-01",
                min_cgpa=7.5,
                allowed_departments=["CSE", "IT"],
                allowed_grad_year=2026,
                created_by="coord_02",
                db_path=db_path,
            )
            res = export_drive_students(
                drive_id=drive["id"],
                actor_id="coord_02",
                actor_role="coordinator",
                audience="eligible",
                selected_columns=["student_id", "full_name", "cgpa", "skills"],
                export_format="json",
                db_path=db_path,
            )
            self.assertEqual([r["student_id"] for r in res["rows"]], ["stu_prof_1"])
            self.assertEqual(res["rows"][0]["skills"], "Python, Docker")

    def test_template_renders_and_passes_wiring_audit(self):
        wiring = inspect_template_wiring(
            REPO_ROOT,
            REPO_ROOT / "templates" / "drive_student_export.html",
        )
        self.assertEqual(wiring["missing_scripts"], [])
        self.assertEqual(wiring["unlabeled_controls"], [])

        env = Environment(loader=FileSystemLoader(str(REPO_ROOT / "templates")))
        env.globals["url_for"] = lambda endpoint, **kw: f"/static/{kw.get('filename', '')}"
        env.globals["csrf_token"] = lambda: "test-csrf"
        rendered = env.get_template("drive_student_export.html").render(
            drives=[],
            columns_catalog=[],
            default_columns=[],
            sensitive_columns=[],
            audit_logs=[],
            actor_id="coord_01",
            actor_role="coordinator",
            request=type("Req", (), {"path": "/admin/drive-exports"})(),
            session={"user_id": "coord_01", "user_role": "coordinator"},
        )
        self.assertIn("Placement Drive Student List Export", rendered)
        self.assertIn("includeContactDetailsToggle", rendered)

    @unittest.skipUnless(_HAS_FLASK, "Flask app dependencies not installed")
    def test_flask_endpoints_enforce_coordinator_and_admin_auth(self):
        import config
        from routes import create_app

        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "flask_export.db")
            orig_db = config.Config.DATABASE_PATH
            config.Config.DATABASE_PATH = db_path
            try:
                app = create_app()
                app.config["TESTING"] = True
                app.config["WTF_CSRF_ENABLED"] = False
                drive_id = self._seed_sample_drive(db_path)

                with app.test_client() as anon:
                    r_anon = anon.post(
                        f"/api/admin/drive-exports/drives/{drive_id}/export",
                        json={"audience": "registered"},
                    )
                    self.assertEqual(r_anon.status_code, 403)

                with app.test_client() as student_client:
                    with student_client.session_transaction() as sess:
                        sess["user_id"] = "stu_1"
                        sess["user_role"] = "student"
                    r_stu = student_client.post(
                        f"/api/admin/drive-exports/drives/{drive_id}/export",
                        json={"audience": "registered"},
                    )
                    self.assertEqual(r_stu.status_code, 403)
                    self.assertEqual(
                        student_client.get("/admin/drive-exports").status_code,
                        403,
                    )

                with app.test_client() as coord_client:
                    with coord_client.session_transaction() as sess:
                        sess["user_id"] = "coord_99"
                        sess["user_role"] = "coordinator"
                    r_coord = coord_client.post(
                        f"/api/admin/drive-exports/drives/{drive_id}/export",
                        json={
                            "audience": "registered",
                            "columns": ["roll_number", "full_name"],
                            "include_contact_details": False,
                            "format": "csv",
                        },
                    )
                    self.assertEqual(r_coord.status_code, 200)
                    self.assertIn("Roll Number,Full Name", r_coord.get_data(as_text=True))
                    self.assertNotIn("ananya@example.edu", r_coord.get_data(as_text=True))
            finally:
                config.Config.DATABASE_PATH = orig_db


if __name__ == "__main__":
    unittest.main()
