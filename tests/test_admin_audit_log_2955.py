import ast
import csv
import io
import os
import sys
import tempfile
import unittest

from bs4 import BeautifulSoup

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

try:
    import flask  # noqa: F401
    from app import create_app  # noqa: F401

    FLASK_AVAILABLE = True
except Exception:
    FLASK_AVAILABLE = False

from utils.admin_audit_log_service import (
    AdminAuditError,
    export_admin_audit_events_csv,
    list_admin_audit_events,
    record_admin_audit_event,
    sanitize_audit_metadata,
    sanitize_audit_text,
)


class AdminAuditLogServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "admin_audit_2955.db")

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_records_who_what_when_and_affected_record_without_secrets_or_resume(self):
        ev = record_admin_audit_event(
            actor_id="admin_alice",
            action="FLAG_ENABLED",
            record_type="feature_flag",
            record_id="adaptive_aptitude",
            summary="Enabled adaptive aptitude with key AIzaSyD_EXAMPLE_SECRET_1234567890",
            metadata={
                "rollout_percentage": 100,
                "gemini_api_key": "AIzaSyD_EXAMPLE_SECRET_9999999999",
                "admin_password": "super-secret-password",
                "bearer_token": "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9",
                "resume_text": "Curriculum Vitae\nWork Experience: Built distributed cache",
                "nested": {
                    "cv_text": "Education: B.Tech Computer Science",
                    "auth_secret": "sk-testsecretvalue1234567890",
                    "note": "Non-sensitive audit note",
                },
            },
            ip_address="203.0.113.5",
            created_at="2026-12-20T10:15:00Z",
            db_path=self.db_path,
        )

        self.assertEqual(ev["actor_id"], "admin_alice")
        self.assertEqual(ev["action"], "FLAG_ENABLED")
        self.assertEqual(ev["record_type"], "feature_flag")
        self.assertEqual(ev["record_id"], "adaptive_aptitude")
        self.assertEqual(ev["created_at"], "2026-12-20T10:15:00Z")

        listed = list_admin_audit_events(db_path=self.db_path)
        self.assertEqual(listed["count"], 1)
        stored = listed["events"][0]
        raw_blob = f"{stored['summary']} {stored['metadata_json']}"

        self.assertNotIn("AIzaSyD_EXAMPLE_SECRET", raw_blob)
        self.assertNotIn("super-secret-password", raw_blob)
        self.assertNotIn("eyJhbGciOi", raw_blob)
        self.assertNotIn("sk-testsecretvalue", raw_blob)
        self.assertNotIn("Built distributed cache", raw_blob)
        self.assertNotIn("B.Tech Computer Science", raw_blob)
        self.assertIn("[REDACTED_SECRET]", raw_blob)
        self.assertIn("[REDACTED_RESUME_CONTENT]", raw_blob)
        self.assertIn("Non-sensitive audit note", raw_blob)

        # Heuristic redaction even outside a named resume key
        sanitized_free = sanitize_audit_text(
            "Jane Doe\nWork Experience: Backend Intern\nTechnical Skills: Python, SQL"
        )
        self.assertEqual(sanitized_free, "[REDACTED_RESUME_CONTENT]")
        self.assertEqual(
            sanitize_audit_metadata({"extracted_text": "long resume text"}),
            {"extracted_text": "[REDACTED_RESUME_CONTENT]"},
        )

    def test_filters_by_user_action_and_date_range(self):
        record_admin_audit_event(
            actor_id="admin_alice",
            action="USER_DEACTIVATED",
            record_type="user",
            record_id="stu_101",
            created_at="2026-12-01T09:00:00Z",
            db_path=self.db_path,
        )
        record_admin_audit_event(
            actor_id="admin_bob",
            action="FLAG_ENABLED",
            record_type="feature_flag",
            record_id="mock_interview",
            created_at="2026-12-10T14:30:00Z",
            db_path=self.db_path,
        )
        record_admin_audit_event(
            actor_id="admin_alice",
            action="DATA_EDITED",
            record_type="company",
            record_id="comp_acme",
            created_at="2026-12-20T18:45:00Z",
            db_path=self.db_path,
        )

        # Filter by admin user OR affected user ID
        by_alice = list_admin_audit_events(user_filter="admin_alice", db_path=self.db_path)
        self.assertEqual(by_alice["count"], 2)

        by_target_student = list_admin_audit_events(user_filter="stu_101", db_path=self.db_path)
        self.assertEqual(by_target_student["count"], 1)
        self.assertEqual(by_target_student["events"][0]["action"], "USER_DEACTIVATED")

        # Filter by action
        by_action = list_admin_audit_events(action_filter="FLAG_ENABLED", db_path=self.db_path)
        self.assertEqual(by_action["count"], 1)
        self.assertEqual(by_action["events"][0]["actor_id"], "admin_bob")

        # Filter by date range inclusive
        by_dates = list_admin_audit_events(
            date_from="2026-12-05", date_to="2026-12-15", db_path=self.db_path
        )
        self.assertEqual(by_dates["count"], 1)
        self.assertEqual(by_dates["events"][0]["record_id"], "mock_interview")

        with self.assertRaises(AdminAuditError):
            list_admin_audit_events(date_from="12/05/2026", db_path=self.db_path)

    def test_csv_export_applies_filters_and_escapes_formulas(self):
        record_admin_audit_event(
            actor_id="admin_csv",
            action="DATA_EDITED",
            record_type="company",
            record_id="comp_1",
            summary="=cmd|' /C calc'!A0 updated",
            created_at="2026-12-18T12:00:00Z",
            db_path=self.db_path,
        )
        record_admin_audit_event(
            actor_id="admin_other",
            action="USER_REACTIVATED",
            record_type="user",
            record_id="stu_9",
            created_at="2026-12-19T12:00:00Z",
            db_path=self.db_path,
        )

        csv_text, count = export_admin_audit_events_csv(
            user_filter="admin_csv", db_path=self.db_path
        )
        self.assertEqual(count, 1)

        rows = list(csv.reader(io.StringIO(csv_text)))
        self.assertEqual(
            rows[0],
            [
                "id",
                "created_at",
                "actor_id",
                "action",
                "record_type",
                "record_id",
                "summary",
                "metadata_json",
                "ip_address",
            ],
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][2], "admin_csv")
        self.assertTrue(rows[1][6].startswith("'="))


class AdminAuditLogWiringAndAccessControlTests(unittest.TestCase):
    def test_blueprint_registered_template_filters_and_every_route_checks_admin_auth(self):
        routes_init = os.path.join(ROOT, "routes", "__init__.py")
        with open(routes_init, "r", encoding="utf-8") as fh:
            init_src = fh.read()
        tree = ast.parse(init_src, filename=routes_init)
        imported = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        }
        self.assertIn("blueprints.admin_audit_log", imported)
        self.assertIn("app.register_blueprint(admin_audit_log_bp)", init_src)

        bp_path = os.path.join(ROOT, "blueprints", "admin_audit_log.py")
        with open(bp_path, "r", encoding="utf-8") as fh:
            bp_src = fh.read()
        bp_tree = ast.parse(bp_src, filename=bp_path)
        for node in bp_tree.body:
            if isinstance(node, ast.FunctionDef) and node.decorator_list:
                fn_src = ast.get_source_segment(bp_src, node) or ""
                self.assertIn("_check_admin_authorized()", fn_src, msg=f"Missing admin check in {node.name}")
                self.assertIn("403", fn_src, msg=f"Missing 403 rejection in {node.name}")

        tpl_path = os.path.join(ROOT, "templates", "admin_audit_log.html")
        with open(tpl_path, "r", encoding="utf-8") as fh:
            soup = BeautifulSoup(fh.read(), "html.parser")
        for el_id in (
            "auditLogFilterForm",
            "auditFilterUser",
            "auditFilterAction",
            "auditFilterDateFrom",
            "auditFilterDateTo",
            "btnExportAuditCsv",
        ):
            self.assertIsNotNone(soup.find(id=el_id), msg=f"Missing #{el_id}")

        for rel_path in (
            os.path.join("templates", "admin_moderation.html"),
            os.path.join("templates", "admin_users.html"),
        ):
            with open(os.path.join(ROOT, rel_path), "r", encoding="utf-8") as fh:
                self.assertIn('href="/admin/audit-log"', fh.read(), msg=f"Missing link in {rel_path}")


@unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
class AdminAuditLogRouteAccessControlTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False
        self.client = self.app.test_client()

    def test_audit_log_pages_and_csv_export_strictly_admin_only(self):
        # Unauthenticated requests rejected with 403
        for path in ("/admin/audit-log", "/api/admin/audit-log", "/admin/audit-log/export.csv"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 403, msg=f"Expected 403 for unauthenticated GET {path}")

        # Non-admin student session rejected with 403
        with self.client.session_transaction() as sess:
            sess["user_id"] = "student_non_admin"
            sess["is_admin"] = False
            sess["user"] = {"role": "student"}

        for path in ("/admin/audit-log", "/api/admin/audit-log", "/admin/audit-log/export.csv"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 403, msg=f"Expected 403 for student GET {path}")

        # Admin action logs an event and admin can query & export CSV
        with self.client.session_transaction() as sess:
            sess["user_id"] = "admin_root"
            sess["is_admin"] = True
            sess["user"] = {"role": "admin"}

        flag_res = self.client.post(
            "/api/admin/feature-flags/audit_test_flag",
            json={"is_enabled": True, "rollout_percentage": 50},
        )
        self.assertEqual(flag_res.status_code, 200)

        page_res = self.client.get("/admin/audit-log?action=FLAG_CREATED")
        self.assertEqual(page_res.status_code, 200)
        self.assertIn("audit_test_flag", page_res.get_data(as_text=True))

        csv_res = self.client.get("/admin/audit-log/export.csv?user=admin_root")
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("text/csv", csv_res.content_type)
        self.assertIn("audit_test_flag", csv_res.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
