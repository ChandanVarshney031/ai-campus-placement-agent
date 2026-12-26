import ast
import os
import sys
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

from utils.rejection_feedback_service import (
    GUIDANCE,
    ROUND_OPTIONS,
    TONES,
    RejectionFeedbackError,
    contains_argumentative_or_accusing_language,
    generate_rejection_feedback_drafts,
    get_rejection_feedback_guidance,
)


class RejectionFeedbackServiceTests(unittest.TestCase):
    def test_generates_both_recruiter_and_interviewer_versions_without_accusing(self):
        for round_key, expected_round in ROUND_OPTIONS.items():
            for tone in TONES:
                res = generate_rejection_feedback_drafts(
                    {
                        "company": "Horizon Systems",
                        "role": "Backend Engineer",
                        "round_key": round_key,
                        "student_name": "Kavya Rao",
                        "recruiter_name": "Sneha",
                        "interviewer_name": "Arjun",
                        "discussion_topic": "distributed caching trade-offs",
                        "tone": tone,
                    }
                )
                self.assertEqual(res["round_label"], expected_round)
                self.assertFalse(res["accuses_or_argues"])
                self.assertTrue(res["reply_not_guaranteed"])

                rec = res["recruiter_version"]
                intr = res["interviewer_version"]

                for draft in (rec, intr):
                    self.assertIn("Horizon Systems", draft["body"])
                    self.assertIn("Backend Engineer", draft["body"])
                    self.assertIn(expected_round, draft["body"])
                    self.assertIn("distributed caching trade-offs", draft["body"])
                    self.assertIn("Kavya Rao", draft["body"])
                    self.assertFalse(contains_argumentative_or_accusing_language(draft["subject"]))
                    self.assertFalse(contains_argumentative_or_accusing_language(draft["body"]))

                self.assertIn("Sneha", rec["body"])
                self.assertIn("Arjun", intr["body"])
                self.assertNotEqual(rec["body"], intr["body"])

    def test_accepts_custom_round_text_and_validates_required_fields(self):
        res = generate_rejection_feedback_drafts(
            {
                "company": "BluePeak AI",
                "role": "ML Intern",
                "round": "Pair Programming Interview",
            }
        )
        self.assertEqual(res["round_label"], "Pair Programming Interview")
        self.assertIn("Pair Programming Interview", res["recruiter_version"]["body"])
        self.assertIn("Pair Programming Interview", res["interviewer_version"]["body"])

        with self.assertRaises(RejectionFeedbackError):
            generate_rejection_feedback_drafts({"role": "SDE", "round": "Technical Round 1"})
        with self.assertRaises(RejectionFeedbackError):
            generate_rejection_feedback_drafts({"company": "Acme", "round": "Technical Round 1"})
        with self.assertRaises(RejectionFeedbackError):
            generate_rejection_feedback_drafts({"company": "Acme", "role": "SDE"})

    def test_rejects_accusing_or_argumentative_inputs(self):
        for bad_topic in (
            "why did you reject me when it was unfair",
            "you made a mistake in grading my code",
            "the interviewer was biased and I should have passed",
        ):
            with self.assertRaises(RejectionFeedbackError):
                generate_rejection_feedback_drafts(
                    {
                        "company": "Acme",
                        "role": "SDE",
                        "round": "Technical Round 1",
                        "discussion_topic": bad_topic,
                    }
                )

    def test_guidance_covers_tone_timing_and_reply_not_guaranteed(self):
        guidance = get_rejection_feedback_guidance()
        reply_notice = guidance["reply_not_guaranteed"]
        combined_notice = f"{reply_notice['headline']} {reply_notice['summary']}".lower()
        self.assertIn("not guaranteed", combined_notice)
        self.assertGreaterEqual(len(GUIDANCE["when_to_send"]), 2)
        self.assertGreaterEqual(len(GUIDANCE["tone_guidance"]), 3)


class RejectionFeedbackTemplateAndWiringTests(unittest.TestCase):
    def test_blueprint_registered_in_routes_init(self):
        routes_init_path = os.path.join(ROOT, "routes", "__init__.py")
        with open(routes_init_path, "r", encoding="utf-8") as fh:
            source = fh.read()
        tree = ast.parse(source, filename=routes_init_path)
        imported_modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)
        self.assertIn("blueprints.rejection_feedback", imported_modules)
        self.assertIn("app.register_blueprint(rejection_feedback_bp)", source)

    def test_template_has_both_editable_copyable_drafts_and_reply_guidance(self):
        tpl_path = os.path.join(ROOT, "templates", "rejection_feedback.html")
        with open(tpl_path, "r", encoding="utf-8") as fh:
            html = fh.read()

        soup = BeautifulSoup(html, "html.parser")
        self.assertIsNone(soup.find("main"), "base.html already supplies main landmark")

        for el_id in (
            "rfRecruiterSubject",
            "rfRecruiterBody",
            "btnCopyRecruiterSubject",
            "btnCopyRecruiterBody",
            "btnCopyRecruiterFull",
            "rfInterviewerSubject",
            "rfInterviewerBody",
            "btnCopyInterviewerSubject",
            "btnCopyInterviewerBody",
            "btnCopyInterviewerFull",
            "replyExpectationBanner",
        ):
            self.assertIsNotNone(soup.find(id=el_id), msg=f"Missing #{el_id}")

    def test_navigation_and_reflection_pages_link_to_rejection_feedback(self):
        for rel_path in (
            os.path.join("templates", "index.html"),
            os.path.join("templates", "interview_journal.html"),
            os.path.join("templates", "rejection_checkin.html"),
            os.path.join("templates", "followup_composer.html"),
        ):
            full_path = os.path.join(ROOT, rel_path)
            with open(full_path, "r", encoding="utf-8") as fh:
                content = fh.read()
            self.assertIn('href="/rejection-feedback"', content, msg=f"Missing link in {rel_path}")


@unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
class RejectionFeedbackRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False
        self.client = self.app.test_client()

    def test_page_guidance_and_generate_endpoint(self):
        resp = self.client.get("/rejection-feedback")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("A Reply Is Not Guaranteed", html)
        self.assertIn("When to Send It", html)
        self.assertIn("Recruiter Version", html)
        self.assertIn("Interviewer Version", html)

        g_resp = self.client.get("/api/rejection-feedback/guidance")
        self.assertEqual(g_resp.status_code, 200)
        self.assertTrue(g_resp.get_json()["success"])

        p_resp = self.client.post(
            "/api/rejection-feedback/generate",
            json={
                "company": "Vertex Labs",
                "role": "Platform Engineer",
                "round_key": "technical_round_2",
                "student_name": "Meera Iyer",
                "recruiter_name": "Nikhil",
                "interviewer_name": "Divya",
            },
        )
        self.assertEqual(p_resp.status_code, 200)
        payload = p_resp.get_json()
        self.assertTrue(payload["success"])
        drafts = payload["drafts"]
        self.assertIn("Vertex Labs", drafts["recruiter_version"]["body"])
        self.assertIn("Vertex Labs", drafts["interviewer_version"]["body"])
        self.assertFalse(drafts["accuses_or_argues"])

        bad_resp = self.client.post(
            "/api/rejection-feedback/generate",
            json={
                "company": "Vertex Labs",
                "role": "Platform Engineer",
                "round": "Technical Round 2",
                "discussion_topic": "why did you reject me unfairly",
            },
        )
        self.assertEqual(bad_resp.status_code, 400)
        self.assertFalse(bad_resp.get_json()["success"])


if __name__ == "__main__":
    unittest.main()
