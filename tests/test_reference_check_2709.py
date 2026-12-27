import ast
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

from utils.reference_check_service import (
    ReferenceCheckError,
    delete_private_referee,
    generate_referee_briefing_note,
    get_reference_check_state,
    load_reference_check_guide,
    save_private_referee,
    save_reference_checklist_progress,
    update_private_referee_status,
)


class ReferenceCheckServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "ref_check_test.db")

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_guide_covers_three_topics_and_company_variation_disclaimer(self):
        guide = load_reference_check_guide()
        sections = guide["guide_sections"]
        self.assertIn("choosing_referees", sections)
        self.assertIn("asking_permission", sections)
        self.assertIn("what_employers_ask", sections)
        disclaimer = guide["company_variation_disclaimer"].lower()
        self.assertIn("vary", disclaimer)
        self.assertIn("company", disclaimer)
        self.assertGreaterEqual(len(guide["default_checklist"]), 4)

    def test_briefing_note_includes_role_referee_key_points_and_deadline(self):
        res = generate_referee_briefing_note(
            {
                "referee_name": "Dr. Ananya Kulkarni",
                "referee_title": "Associate Professor",
                "relationship": "Capstone Project Guide",
                "target_role": "Backend Engineer",
                "target_company": "Acme Cloud",
                "key_points": "Built distributed task queue\nImproved test coverage by 30%",
                "deadline": "2026-06-18",
                "student_name": "Rohan Verma",
            }
        )
        self.assertIn("Dr. Ananya Kulkarni", res["note"])
        self.assertIn("Backend Engineer", res["note"])
        self.assertIn("Acme Cloud", res["note"])
        self.assertIn("June 18, 2026", res["note"])
        self.assertIn("Built distributed task queue", res["note"])
        self.assertIn("Improved test coverage by 30%", res["note"])
        self.assertIn("vary by company", res["note"].lower())

        with self.assertRaises(ReferenceCheckError):
            generate_referee_briefing_note({"target_role": "SDE", "deadline": "2026-06-18"})
        with self.assertRaises(ReferenceCheckError):
            generate_referee_briefing_note({"referee_name": "Prof", "deadline": "2026-06-18"})
        with self.assertRaises(ReferenceCheckError):
            generate_referee_briefing_note({"referee_name": "Prof", "target_role": "SDE"})

    def test_checklist_items_can_be_ticked_and_saved_per_student_and_session(self):
        saved = save_reference_checklist_progress(
            checked_ids=["shortlist_referees", "ask_permission", "invalid_id"],
            student_id="student_1",
            db_path=self.db_path,
        )
        self.assertEqual(saved["checked_ids"], ["ask_permission", "shortlist_referees"])
        self.assertEqual(saved["checked_count"], 2)

        reloaded = get_reference_check_state(student_id="student_1", db_path=self.db_path)
        self.assertEqual(reloaded["checked_ids"], ["ask_permission", "shortlist_referees"])

        other_student = get_reference_check_state(student_id="student_2", db_path=self.db_path)
        self.assertEqual(other_student["checked_ids"], [])

        # Guest session store isolation
        sess = {}
        save_reference_checklist_progress(checked_ids=["send_briefing_note"], session_store=sess)
        self.assertEqual(
            get_reference_check_state(session_store=sess)["checked_ids"],
            ["send_briefing_note"],
        )

    def test_private_referee_details_are_strictly_scoped_to_student(self):
        created = save_private_referee(
            payload={
                "referee_name": "Suresh Menon",
                "referee_title": "Engineering Manager",
                "relationship": "Internship Manager / Team Lead",
                "contact_note": "suresh@example.internal / +91-90000-00001",
                "target_role": "Platform Engineer",
                "target_company": "Orbit Systems",
                "key_points": "Owned CI optimization\nMentored 2 junior interns",
                "deadline": "2026-07-02",
            },
            student_id="student_alpha",
            db_path=self.db_path,
        )
        ref_id = created["entry"]["id"]

        alpha_state = get_reference_check_state(student_id="student_alpha", db_path=self.db_path)
        self.assertEqual(len(alpha_state["referees"]), 1)
        self.assertEqual(alpha_state["referees"][0]["referee_name"], "Suresh Menon")

        # Student Beta must never see Student Alpha's private referee details
        beta_state = get_reference_check_state(student_id="student_beta", db_path=self.db_path)
        self.assertEqual(beta_state["referees"], [])

        # Cross-student update/delete must fail with 404
        with self.assertRaises(ReferenceCheckError) as upd_err:
            update_private_referee_status(
                referee_id=ref_id,
                updates={"permission_confirmed": True},
                student_id="student_beta",
                db_path=self.db_path,
            )
        self.assertEqual(upd_err.exception.status_code, 404)

        with self.assertRaises(ReferenceCheckError) as del_err:
            delete_private_referee(
                referee_id=ref_id,
                student_id="student_beta",
                db_path=self.db_path,
            )
        self.assertEqual(del_err.exception.status_code, 404)

        # Owner can update and delete
        updated = update_private_referee_status(
            referee_id=ref_id,
            updates={"permission_confirmed": True, "briefing_sent": True},
            student_id="student_alpha",
            db_path=self.db_path,
        )
        self.assertTrue(updated["referees"][0]["permission_confirmed"])
        self.assertTrue(updated["referees"][0]["briefing_sent"])

        after_delete = delete_private_referee(
            referee_id=ref_id,
            student_id="student_alpha",
            db_path=self.db_path,
        )
        self.assertEqual(after_delete["referees"], [])


class ReferenceCheckWiringAndTemplateTests(unittest.TestCase):
    def test_blueprint_registered_in_routes_init(self):
        routes_init_path = os.path.join(ROOT, "routes", "__init__.py")
        with open(routes_init_path, "r", encoding="utf-8") as fh:
            source = fh.read()
        tree = ast.parse(source, filename=routes_init_path)
        imported = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        }
        self.assertIn("blueprints.reference_check", imported)
        self.assertIn("app.register_blueprint(reference_check_bp)", source)

    def test_template_elements_and_links(self):
        tpl_path = os.path.join(ROOT, "templates", "reference_check.html")
        with open(tpl_path, "r", encoding="utf-8") as fh:
            html = fh.read()
        soup = BeautifulSoup(html, "html.parser")
        self.assertIsNone(soup.find("main"), "base.html already provides main landmark")

        for el_id in (
            "companyVariationNotice",
            "refereePrivacyNotice",
            "refBriefingForm",
            "rcBriefingSubject",
            "rcBriefingOutput",
            "rcChecklistContainer",
            "rcPrivateRefereesList",
            "btnSavePrivateReferee",
        ):
            self.assertIsNotNone(soup.find(id=el_id), msg=f"Missing #{el_id}")

        for rel_path in (
            os.path.join("templates", "index.html"),
            os.path.join("templates", "reference_letter.html"),
        ):
            with open(os.path.join(ROOT, rel_path), "r", encoding="utf-8") as fh:
                self.assertIn('href="/reference-check"', fh.read(), msg=f"Missing link in {rel_path}")


@unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
class ReferenceCheckRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False
        self.client = self.app.test_client()

    def test_routes_no_store_and_persistence(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = "student_route_test"

        page = self.client.get("/reference-check")
        self.assertEqual(page.status_code, 200)
        self.assertIn("no-store", page.headers.get("Cache-Control", ""))
        self.assertIn("Practices Vary by Company", page.get_data(as_text=True))

        br = self.client.post(
            "/api/reference-check/briefing",
            json={
                "referee_name": "Meera Nair",
                "target_role": "SDE Intern",
                "target_company": "Nova Tech",
                "deadline": "2026-08-01",
            },
        )
        self.assertEqual(br.status_code, 200)
        self.assertIn("August 1, 2026", br.get_json()["briefing"]["note"])

        chk = self.client.post(
            "/api/reference-check/checklist",
            json={"checked_ids": ["shortlist_referees", "ask_permission"]},
        )
        self.assertEqual(chk.status_code, 200)
        self.assertEqual(chk.get_json()["checked_count"], 2)


if __name__ == "__main__":
    unittest.main()
