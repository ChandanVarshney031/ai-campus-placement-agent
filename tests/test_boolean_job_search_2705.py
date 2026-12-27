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

from utils.boolean_job_search_service import (
    BooleanSearchError,
    delete_saved_boolean_search,
    generate_boolean_job_searches,
    get_saved_boolean_searches,
    save_boolean_search,
)


class BooleanJobSearchServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "boolean_search_test.db")

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_generates_documented_syntax_for_all_three_boards(self):
        res = generate_boolean_job_searches(
            {
                "target_role": "Software Engineer",
                "skills": "Python, FastAPI, SQL, python",  # deduplicates 'python'
                "location": "Bengaluru",
                "exclusions": "Senior, Staff Engineer, Lead",
                "skills_mode": "any",
            }
        )
        v = res["variants"]

        # LinkedIn: uppercase AND / OR / NOT and exact quotes; never uses '-' prefix
        li_q = v["linkedin"]["query"]
        self.assertEqual(
            li_q,
            '"Software Engineer" AND ("Python" OR "FastAPI" OR "SQL") AND "Bengaluru" NOT ("Senior" OR "Staff Engineer" OR "Lead")',
        )
        self.assertNotIn(" -", li_q)
        self.assertIn("location=Bengaluru", v["linkedin"]["launch_url"])
        self.assertGreaterEqual(len(v["linkedin"]["operators"]), 3)

        # Indeed: title:"...", OR group, location + l= filter, and -exclusions
        ind_q = v["indeed"]["query"]
        self.assertEqual(
            ind_q,
            'title:"Software Engineer" ("Python" OR "FastAPI" OR "SQL") "Bengaluru" -Senior -"Staff Engineer" -Lead',
        )
        self.assertEqual(v["indeed"]["location_filter"], "Bengaluru")
        self.assertIn("&l=Bengaluru", v["indeed"]["launch_url"])

        # Google Jobs: intitle:"...", OR group, location, -exclusions, ibp=htl;jobs
        g_q = v["google_jobs"]["query"]
        self.assertEqual(
            g_q,
            'intitle:"Software Engineer" ("Python" OR "FastAPI" OR "SQL") "Bengaluru" -Senior -"Staff Engineer" -Lead',
        )
        self.assertIn("ibp=htl;jobs", v["google_jobs"]["launch_url"])

    def test_single_skill_single_exclusion_and_no_location(self):
        res = generate_boolean_job_searches(
            {
                "target_role": "Data Analyst",
                "skills": ["SQL"],
                "exclusions": ["Director"],
            }
        )
        self.assertEqual(
            res["variants"]["linkedin"]["query"],
            '"Data Analyst" AND "SQL" NOT "Director"',
        )
        self.assertEqual(
            res["variants"]["indeed"]["query"],
            'title:"Data Analyst" "SQL" -Director',
        )
        self.assertEqual(
            res["variants"]["google_jobs"]["query"],
            'intitle:"Data Analyst" "SQL" -Director',
        )

    def test_invalid_or_empty_inputs_raise_clear_validation_errors(self):
        bad_payloads = [
            {},  # empty role
            {"target_role": "   "},  # whitespace role
            {"target_role": "!!!"},  # punctuation-only role
            {"target_role": 'Software "Engineer'},  # embedded quote
            {"target_role": "A" * 105},  # oversized role
            {"target_role": "Developer", "skills_mode": "invalid"},
            {"target_role": "Backend Engineer", "skills": "Python", "exclusions": "python"},  # conflict
            {"target_role": "Backend Engineer", "exclusions": "Backend Engineer"},  # role conflict
        ]
        for payload in bad_payloads:
            with self.assertRaises(BooleanSearchError) as ctx:
                generate_boolean_job_searches(payload)
            self.assertTrue(ctx.exception.message)

    def test_save_list_and_delete_searches_scoped_to_student_and_session(self):
        created = save_boolean_search(
            payload={
                "target_role": "Frontend Developer",
                "skills": "React, TypeScript",
                "location": "Remote",
                "exclusions": "Senior",
                "label": "Frontend Remote",
            },
            student_id="stu_1",
            db_path=self.db_path,
        )
        rec = created["record"]
        self.assertEqual(rec["label"], "Frontend Remote")
        self.assertEqual(len(get_saved_boolean_searches(student_id="stu_1", db_path=self.db_path)), 1)
        self.assertEqual(get_saved_boolean_searches(student_id="stu_2", db_path=self.db_path), [])

        with self.assertRaises(BooleanSearchError) as del_err:
            delete_saved_boolean_search(search_id=rec["id"], student_id="stu_2", db_path=self.db_path)
        self.assertEqual(del_err.exception.status_code, 404)

        remaining = delete_saved_boolean_search(
            search_id=rec["id"], student_id="stu_1", db_path=self.db_path
        )
        self.assertEqual(remaining, [])

        # Guest session fallback
        sess = {}
        save_boolean_search(
            payload={"target_role": "QA Engineer", "skills": "Pytest"},
            session_store=sess,
        )
        self.assertEqual(len(get_saved_boolean_searches(session_store=sess)), 1)


class BooleanSearchWiringAndTemplateTests(unittest.TestCase):
    def test_blueprint_template_elements_and_links(self):
        routes_init = os.path.join(ROOT, "routes", "__init__.py")
        with open(routes_init, "r", encoding="utf-8") as fh:
            src = fh.read()
        tree = ast.parse(src, filename=routes_init)
        imported = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module
        }
        self.assertIn("blueprints.boolean_search", imported)
        self.assertIn("app.register_blueprint(boolean_search_bp)", src)

        tpl_path = os.path.join(ROOT, "templates", "boolean_job_search.html")
        with open(tpl_path, "r", encoding="utf-8") as fh:
            soup = BeautifulSoup(fh.read(), "html.parser")
        self.assertIsNone(soup.find("main"), "base.html already provides main landmark")

        for el_id in (
            "booleanSearchForm",
            "bsAlertBanner",
            "bsLinkedinQuery",
            "bsIndeedQuery",
            "bsGoogleQuery",
            "btnCopyLinkedin",
            "btnCopyIndeed",
            "btnCopyGoogle",
            "btnSaveBooleanSearch",
            "bsSavedSearchesList",
        ):
            self.assertIsNotNone(soup.find(id=el_id), msg=f"Missing #{el_id}")

        for rel_path in (
            os.path.join("templates", "index.html"),
            os.path.join("templates", "applications.html"),
        ):
            with open(os.path.join(ROOT, rel_path), "r", encoding="utf-8") as fh:
                self.assertIn('href="/boolean-job-search"', fh.read(), msg=f"Missing link in {rel_path}")


@unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
class BooleanSearchRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False
        self.client = self.app.test_client()

    def test_page_generate_validation_and_save_routes(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = "stu_route_2705"

        page = self.client.get("/boolean-job-search")
        self.assertEqual(page.status_code, 200)
        self.assertIn("LinkedIn", page.get_data(as_text=True))

        bad = self.client.post("/api/boolean-search/generate", json={"target_role": ""})
        self.assertEqual(bad.status_code, 400)
        self.assertFalse(bad.get_json()["success"])

        ok = self.client.post(
            "/api/boolean-search/saved",
            json={
                "target_role": "Backend Engineer",
                "skills": "Python, Docker",
                "location": "Hyderabad",
                "exclusions": "Senior",
            },
        )
        self.assertEqual(ok.status_code, 201)
        data = ok.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(len(data["saved"]), 1)


if __name__ == "__main__":
    unittest.main()
