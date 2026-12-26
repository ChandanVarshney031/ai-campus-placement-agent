"""Unit & integration tests for Company Guide Versioning, Two-Admin Review & Rollback (#2723)."""

import ast
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup

import config
from utils.company_guide_versioning import (
    approve_company_guide_version,
    is_company_guide_review_enabled,
    list_company_guide_audit_logs,
    list_company_guide_versions,
    list_pending_company_guide_versions,
    reject_company_guide_version,
    rollback_company_guide,
    set_company_guide_review_required,
)
from utils.company_profile_manager import (
    create_company_profile,
    ensure_company_profiles_table,
    get_company_profile_by_id,
    get_company_profile_by_name,
    list_company_profiles,
    update_company_profile,
)
from db.connection import get_db_connection
from db.migrations import init_db

try:
    from app import app

    FLASK_AVAILABLE = True
except ModuleNotFoundError:
    app = None
    FLASK_AVAILABLE = False

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestCompanyGuideVersioning2723(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmpdir.name) / "test_company_versioning.db")
        self._db_patch = patch.object(config, "DATABASE_PATH", self.db_path)
        self._base_patch = patch.object(config, "BASE_DIR", self._tmpdir.name)
        self._db_patch.start()
        self._base_patch.start()
        if FLASK_AVAILABLE:
            init_db()
        with get_db_connection() as conn:
            ensure_company_profiles_table(conn)

    def tearDown(self):
        self._base_patch.stop()
        self._db_patch.stop()
        self._tmpdir.cleanup()

    def test_every_change_creates_version_with_author_and_reason(self):
        created = create_company_profile(
            company_name="Acme Systems",
            industry="Cloud Software",
            typical_ctc_range="12 - 18 LPA",
            hiring_workflow=["OA", "Technical 1"],
            author_id="admin_alice",
            reason="Initial verified placement guide",
            require_review=False,
        )
        cid = created["id"]

        updated = update_company_profile(
            cid,
            {
                "typical_ctc_range": "15 - 22 LPA",
                "hiring_workflow": ["OA", "Technical 1", "System Design"],
            },
            author_id="admin_bob",
            reason="Updated 2026 CTC band and added System Design round",
            require_review=False,
        )
        self.assertEqual(updated["typical_ctc_range"], "15 - 22 LPA")

        versions = list_company_guide_versions(cid)
        self.assertEqual(len(versions), 2)
        self.assertEqual(versions[0]["version_number"], 2)
        self.assertEqual(versions[0]["author_id"], "admin_bob")
        self.assertEqual(versions[0]["reason"], "Updated 2026 CTC band and added System Design round")
        changed_fields = {d["field"] for d in versions[0]["diff_summary"]}
        self.assertIn("typical_ctc_range", changed_fields)
        self.assertIn("hiring_workflow", changed_fields)

        self.assertEqual(versions[1]["version_number"], 1)
        self.assertEqual(versions[1]["author_id"], "admin_alice")
        self.assertEqual(versions[1]["reason"], "Initial verified placement guide")

    def test_review_enabled_keeps_changes_pending_and_hides_unapproved_from_students(self):
        # 1. Brand new profile created while review is enabled stays hidden from students
        pending_new = create_company_profile(
            company_name="HiddenDraftCorp",
            industry="AI",
            overview="Draft profile awaiting second admin check",
            author_id="admin_one",
            reason="Drafted new company entry",
            require_review=True,
        )
        draft_id = pending_new["id"]
        self.assertTrue(pending_new["pending_review"])
        self.assertEqual(pending_new["approval_status"], "pending")

        # Student-facing queries must exclude unapproved profiles
        self.assertEqual(list_company_profiles(), [])
        self.assertIsNone(get_company_profile_by_id(draft_id))
        self.assertIsNone(get_company_profile_by_name("HiddenDraftCorp"))

        # Same admin cannot self-approve
        pending_v1 = list_company_guide_versions(draft_id, status="pending")[0]
        with self.assertRaises(PermissionError):
            approve_company_guide_version(pending_v1["id"], reviewer_id="admin_one")

        # Second admin approves -> now visible to students
        approved_v1 = approve_company_guide_version(
            pending_v1["id"],
            reviewer_id="admin_two",
            review_notes="Verified against T&P records",
        )
        self.assertEqual(approved_v1["status"], "approved")
        self.assertEqual(approved_v1["reviewer_id"], "admin_two")
        live_profile = get_company_profile_by_id(draft_id)
        self.assertIsNotNone(live_profile)
        self.assertEqual(live_profile["overview"], "Draft profile awaiting second admin check")

        # 2. Subsequent edit while review is enabled stays pending; students still see approved overview
        res_edit = update_company_profile(
            draft_id,
            {"overview": "Unverified edit that should stay pending"},
            author_id="admin_one",
            reason="Proposed overview rewrite",
            require_review=True,
        )
        self.assertTrue(res_edit["pending_review"])
        student_view = get_company_profile_by_id(draft_id)
        self.assertEqual(student_view["overview"], "Draft profile awaiting second admin check")

        pending_queue = list_pending_company_guide_versions()
        self.assertEqual(len(pending_queue), 1)
        self.assertEqual(pending_queue[0]["author_id"], "admin_one")

        # Rejection leaves student view unchanged and logs action
        rejected = reject_company_guide_version(
            pending_queue[0]["id"],
            reviewer_id="admin_two",
            review_notes="Overview inaccurate",
        )
        self.assertEqual(rejected["status"], "rejected")
        self.assertEqual(get_company_profile_by_id(draft_id)["overview"], "Draft profile awaiting second admin check")

    def test_rollback_restores_previous_version_and_logs_action(self):
        created = create_company_profile(
            company_name="Nimbus Data",
            typical_ctc_range="10 LPA",
            overview="Original approved overview",
            author_id="admin_a",
            reason="Initial seed",
            require_review=False,
        )
        cid = created["id"]

        update_company_profile(
            cid,
            {"typical_ctc_range": "99 LPA", "overview": "Erroneous typo overview"},
            author_id="admin_b",
            reason="Mistakenly pasted wrong salary row",
            require_review=False,
        )
        self.assertEqual(get_company_profile_by_id(cid)["typical_ctc_range"], "99 LPA")

        rb = rollback_company_guide(
            company_id=cid,
            target_version=1,
            actor_id="admin_c",
            reason="Revert mistaken CTC edit from wrong spreadsheet",
        )
        self.assertEqual(rb["restored_from_version"], 1)
        self.assertEqual(rb["version"]["change_type"], "rollback")
        self.assertEqual(rb["version"]["version_number"], 3)

        restored = get_company_profile_by_id(cid)
        self.assertEqual(restored["typical_ctc_range"], "10 LPA")
        self.assertEqual(restored["overview"], "Original approved overview")

        logs = list_company_guide_audit_logs(company_id=cid)
        rollback_logs = [entry for entry in logs if entry["action"] == "rollback"]
        self.assertEqual(len(rollback_logs), 1)
        self.assertEqual(rollback_logs[0]["actor_id"], "admin_c")
        self.assertEqual(rollback_logs[0]["version_number"], 3)
        self.assertIn("mistaken CTC", rollback_logs[0]["reason"])
        self.assertEqual(rollback_logs[0]["details"]["rolled_back_from_version"], 1)

    def test_review_setting_env_and_runtime_flag_toggle(self):
        with patch.dict(os.environ, {"COMPANY_GUIDE_REVIEW_REQUIRED": "true"}):
            self.assertTrue(is_company_guide_review_enabled())
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("COMPANY_GUIDE_REVIEW_REQUIRED", None)
            set_company_guide_review_required(True, admin_id="admin_sec")
            self.assertTrue(is_company_guide_review_enabled())
            set_company_guide_review_required(False, admin_id="admin_sec")
            self.assertFalse(is_company_guide_review_enabled())

    def test_template_and_route_wiring(self):
        html = (REPO_ROOT / "templates" / "admin_company_versions.html").read_text(encoding="utf-8")
        soup = BeautifulSoup(html, "html.parser")
        self.assertIsNotNone(soup.find(id="toggleReviewRequired"))
        self.assertIsNotNone(soup.find(id="companyVersionsTable"))
        self.assertIsNotNone(soup.find(id="companyAuditLogList"))

        admin_src = (REPO_ROOT / "routes" / "admin.py").read_text(encoding="utf-8")
        ast.parse(admin_src)
        for route_str in (
            "/admin/companies/versions",
            "/api/admin/companies/<company_id>/versions",
            "/api/admin/companies/<company_id>/edit",
            "/api/admin/companies/versions/<version_id>/approve",
            "/api/admin/companies/<company_id>/rollback",
        ):
            self.assertIn(route_str, admin_src)

        jobs_src = (REPO_ROOT / "routes" / "jobs.py").read_text(encoding="utf-8")
        ast.parse(jobs_src)

    @unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
    def test_flask_two_admin_review_and_rollback_api_flow(self):
        app.config["TESTING"] = True
        app.config["ADMIN_SECRET_KEY"] = "test-admin-secret"
        with patch.object(config, "ADMIN_SECRET_KEY", "test-admin-secret"):
            client = app.test_client()

            # Enable review mode via API
            r_cfg = client.post(
                "/api/admin/companies/review-setting",
                headers={"X-Admin-Key": "test-admin-secret", "X-Admin-Actor": "admin_1"},
                json={"enabled": True},
            )
            self.assertEqual(r_cfg.status_code, 200)

            # Create approved baseline company first directly
            comp = create_company_profile(
                company_name="Vertex Corp",
                typical_ctc_range="14 LPA",
                author_id="admin_1",
                reason="Baseline",
                require_review=False,
            )
            cid = comp["id"]

            # Submit edit by admin_1 while review is enabled -> pending (202)
            r_edit = client.post(
                f"/api/admin/companies/{cid}/edit",
                headers={"X-Admin-Key": "test-admin-secret", "X-Admin-Actor": "admin_1"},
                json={"typical_ctc_range": "20 LPA", "reason": "2027 CTC revision"},
            )
            self.assertEqual(r_edit.status_code, 202)
            ver_id = json.loads(r_edit.data)["version"]["id"]

            # Student GET still sees baseline 14 LPA
            r_stu = client.get(f"/api/companies/{cid}")
            self.assertEqual(r_stu.status_code, 200)
            self.assertEqual(json.loads(r_stu.data)["company"]["typical_ctc_range"], "14 LPA")

            # Same admin cannot approve (403)
            r_self = client.post(
                f"/api/admin/companies/versions/{ver_id}/approve",
                headers={"X-Admin-Key": "test-admin-secret", "X-Admin-Actor": "admin_1"},
                json={},
            )
            self.assertEqual(r_self.status_code, 403)

            # Second admin approves -> students now see 20 LPA
            r_app = client.post(
                f"/api/admin/companies/versions/{ver_id}/approve",
                headers={"X-Admin-Key": "test-admin-secret", "X-Admin-Actor": "admin_2"},
                json={"review_notes": "Confirmed with offer letter"},
            )
            self.assertEqual(r_app.status_code, 200)
            r_stu2 = client.get(f"/api/companies/{cid}")
            self.assertEqual(json.loads(r_stu2.data)["company"]["typical_ctc_range"], "20 LPA")

            # Rollback to v1 -> restores 14 LPA
            r_rb = client.post(
                f"/api/admin/companies/{cid}/rollback",
                headers={"X-Admin-Key": "test-admin-secret", "X-Admin-Actor": "admin_2"},
                json={"target_version": 1, "reason": "Revert premature CTC change"},
            )
            self.assertEqual(r_rb.status_code, 200)
            r_stu3 = client.get(f"/api/companies/{cid}")
            self.assertEqual(json.loads(r_stu3.data)["company"]["typical_ctc_range"], "14 LPA")


if __name__ == "__main__":
    unittest.main()
