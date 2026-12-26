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

from utils.offer_extension_service import (
    EXTENSION_LENGTH_TIPS,
    REASON_OPTIONS,
    TONES,
    WHAT_NOT_TO_SAY,
    OfferExtensionError,
    assess_extension_window,
    contains_acceptance_promise,
    generate_offer_extension_draft,
    get_offer_extension_guidance,
)


class OfferExtensionServiceTests(unittest.TestCase):
    def test_draft_includes_proposed_date_and_thank_you_and_never_promises_acceptance(self):
        for reason_key in REASON_OPTIONS:
            for tone in TONES:
                payload = {
                    "student_name": "Aarav Patel",
                    "recipient_name": "Neha",
                    "company": "Zenith Tech",
                    "role": "Backend Engineer",
                    "current_deadline": "2026-06-01",
                    "proposed_new_date": "2026-06-08",
                    "reason_key": reason_key,
                    "custom_reason": "Coordinating relocation logistics with family"
                    if reason_key == "custom"
                    else "",
                    "tone": tone,
                }
                draft = generate_offer_extension_draft(payload)
                self.assertIn("June 8, 2026", draft["body"])
                self.assertIn("thank you", draft["body"].lower())
                self.assertFalse(draft["promises_acceptance"])
                self.assertFalse(contains_acceptance_promise(draft["subject"]))
                self.assertFalse(contains_acceptance_promise(draft["body"]))
                self.assertIn("Zenith Tech", draft["subject"])

    def test_optional_reason_can_be_omitted(self):
        draft = generate_offer_extension_draft(
            {
                "company": "Nova Labs",
                "role": "Data Analyst",
                "proposed_new_date": "2026-07-10",
            }
        )
        self.assertIn("July 10, 2026", draft["body"])
        self.assertIn("thank you", draft["body"].lower())
        self.assertIn("[Your Name]", draft["body"])
        self.assertFalse(contains_acceptance_promise(draft["body"]))

    def test_rejects_missing_required_fields_and_non_increasing_dates(self):
        with self.assertRaises(OfferExtensionError):
            generate_offer_extension_draft({"role": "SDE", "proposed_new_date": "2026-06-10"})
        with self.assertRaises(OfferExtensionError):
            generate_offer_extension_draft({"company": "Acme", "proposed_new_date": "2026-06-10"})
        with self.assertRaises(OfferExtensionError):
            generate_offer_extension_draft({"company": "Acme", "role": "SDE"})
        with self.assertRaises(OfferExtensionError):
            generate_offer_extension_draft(
                {
                    "company": "Acme",
                    "role": "SDE",
                    "current_deadline": "2026-06-10",
                    "proposed_new_date": "2026-06-08",
                }
            )

    def test_rejects_promise_of_acceptance_in_custom_reason(self):
        for bad_phrase in (
            "I will definitely accept the offer on Friday",
            "I promise to accept once my parents review it",
            "I guarantee acceptance if you extend",
        ):
            with self.assertRaises(OfferExtensionError):
                generate_offer_extension_draft(
                    {
                        "company": "Acme",
                        "role": "SDE",
                        "proposed_new_date": "2026-06-15",
                        "reason_key": "custom",
                        "custom_reason": bad_phrase,
                    }
                )

    def test_guidance_and_extension_window_tips(self):
        guidance = get_offer_extension_guidance()
        tips_text = " ".join(
            f"{t['window_label']} {t['summary']}" for t in EXTENSION_LENGTH_TIPS
        ).lower()
        self.assertIn("business days", tips_text)
        self.assertTrue(len(WHAT_NOT_TO_SAY) >= 3)
        urls = {item["url"] for item in guidance["comparison_links"]}
        self.assertIn("/offer-matrix", urls)
        self.assertIn("/offers/compare", urls)

        self.assertEqual(assess_extension_window(5)["level"], "ideal")
        self.assertEqual(assess_extension_window(10)["level"], "moderate")
        self.assertEqual(assess_extension_window(20)["level"], "caution")


class OfferExtensionTemplateAndWiringTests(unittest.TestCase):
    def test_blueprint_registered_in_routes_init(self):
        routes_init_path = os.path.join(ROOT, "routes", "__init__.py")
        with open(routes_init_path, "r", encoding="utf-8") as fh:
            source = fh.read()
        tree = ast.parse(source, filename=routes_init_path)
        imported_modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.add(node.module)
        self.assertIn("blueprints.offer_extension", imported_modules)
        self.assertIn("app.register_blueprint(offer_extension_bp)", source)

    def test_template_contains_editable_copy_tips_and_comparison_links(self):
        tpl_path = os.path.join(ROOT, "templates", "offer_extension.html")
        with open(tpl_path, "r", encoding="utf-8") as fh:
            html = fh.read()

        soup = BeautifulSoup(html, "html.parser")
        self.assertIsNone(soup.find("main"), "base.html already provides the main landmark")
        self.assertIsNotNone(soup.find("textarea", {"id": "extBodyOutput"}))
        self.assertIsNotNone(soup.find("input", {"id": "extSubjectOutput"}))
        self.assertIsNotNone(soup.find("button", {"id": "btnCopyExtBody"}))
        self.assertIsNotNone(soup.find("button", {"id": "btnCopyExtSubject"}))
        self.assertIsNotNone(soup.find("button", {"id": "btnCopyExtFull"}))

        hrefs = {a.get("href") for a in soup.find_all("a", href=True)}
        self.assertIn("/offer-matrix", hrefs)
        self.assertIn("/offers/compare", hrefs)

    def test_offer_comparison_pages_and_nav_link_to_offer_extension(self):
        for rel_path in (
            os.path.join("templates", "index.html"),
            os.path.join("templates", "offer_matrix.html"),
            os.path.join("templates", "offer_comparison.html"),
            os.path.join("templates", "followup_composer.html"),
        ):
            full_path = os.path.join(ROOT, rel_path)
            with open(full_path, "r", encoding="utf-8") as fh:
                content = fh.read()
            self.assertIn('href="/offer-extension"', content, msg=f"Missing link in {rel_path}")


@unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
class OfferExtensionRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.app.config["WTF_CSRF_ENABLED"] = False
        self.client = self.app.test_client()

    def test_offer_extension_page_and_api(self):
        resp = self.client.get("/offer-extension")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertIn("Reasonable Extension Lengths", body)
        self.assertIn("What Not to Say", body)
        self.assertIn("/offer-matrix", body)
        self.assertIn("/offers/compare", body)

        g_resp = self.client.get("/api/offer-extension/guidance")
        self.assertEqual(g_resp.status_code, 200)
        g_data = g_resp.get_json()
        self.assertTrue(g_data["success"])
        self.assertGreaterEqual(len(g_data["extension_tips"]), 3)

        post_resp = self.client.post(
            "/api/offer-extension/generate",
            json={
                "student_name": "Riya Verma",
                "recipient_name": "Vikram",
                "company": "Vertex Labs",
                "role": "Platform Intern",
                "current_deadline": "2026-05-10",
                "proposed_new_date": "2026-05-16",
                "reason_key": "family_relocation",
            },
        )
        self.assertEqual(post_resp.status_code, 200)
        data = post_resp.get_json()
        self.assertTrue(data["success"])
        draft = data["draft"]
        self.assertIn("May 16, 2026", draft["body"])
        self.assertIn("thank you", draft["body"].lower())
        self.assertFalse(contains_acceptance_promise(draft["body"]))

        bad_resp = self.client.post(
            "/api/offer-extension/generate",
            json={
                "company": "Vertex Labs",
                "role": "Platform Intern",
                "proposed_new_date": "2026-05-16",
                "reason_key": "custom",
                "custom_reason": "I promise I will accept next Friday",
            },
        )
        self.assertEqual(bad_resp.status_code, 400)
        self.assertFalse(bad_resp.get_json()["success"])


if __name__ == "__main__":
    unittest.main()
