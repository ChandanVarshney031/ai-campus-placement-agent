"""
Tests for Issue #2432: Offer Announcement Post Generator.
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from scripts.audit_blueprint_wiring import inspect_template_wiring
from utils.offer_announcement_service import (
    CONFIDENTIALITY_CHECKLIST,
    CONFIDENTIALITY_REMINDER,
    OfferAnnouncementError,
    generate_offer_announcement_posts,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_HAS_FLASK = (
    importlib.util.find_spec("flask") is not None
    and importlib.util.find_spec("dotenv") is not None
)


class TestOfferAnnouncement2432(unittest.TestCase):
    def test_generates_both_versions_with_entered_fields_and_no_placeholders(self):
        result = generate_offer_announcement_posts(
            {
                "company": "Stripe",
                "role": "Backend Software Engineer",
                "thanks": "Prof. Rao and seniors at the Coding Club",
                "lesson_learned": "writing thorough unit tests before optimizing queries saved hours",
                "tags": "@CampusPlacementCell",
            }
        )

        self.assertEqual(result["confidentiality_reminder"], CONFIDENTIALITY_REMINDER)
        self.assertGreaterEqual(len(result["confidentiality_checklist"]), 4)
        self.assertEqual(result["warnings"], [])

        campus = result["campus_group"]["draft"]
        linkedin = result["linkedin"]["draft"]

        for draft in (campus, linkedin):
            self.assertIn("Stripe", draft)
            self.assertIn("Backend Software Engineer", draft)
            self.assertIn("Prof. Rao", draft)
            self.assertIn("unit tests", draft)
            self.assertNotIn("[", draft)
            self.assertNotIn("]", draft)

        self.assertIn("@CampusPlacementCell", linkedin)
        self.assertIn("#CareerMilestone", linkedin)
        self.assertIn("anyone preparing next", campus.lower())
        self.assertNotEqual(campus, linkedin)

    def test_ctc_and_package_amounts_are_never_inserted_automatically_and_flagged(self):
        # Even if compensation fields are passed in payload, they must NEVER appear
        res = generate_offer_announcement_posts(
            {
                "company": "Atlassian",
                "role": "Associate Engineer",
                "thanks": "my mentors",
                "lesson_learned": "practising system design consistently",
                "ctc": "42 LPA",
                "package": "4500000",
                "salary": "35,00,000 INR",
                "stipend": "90000",
                "joining_bonus": "5 LPA",
            }
        )
        combined = res["campus_group"]["draft"] + "\n" + res["linkedin"]["draft"]
        for sensitive in ("42 LPA", "4500000", "35,00,000", "90000", "5 LPA", "LPA", "CTC"):
            self.assertNotIn(sensitive, combined)

        # Free-text mentions of CTC or NDA cues emit clear confidentiality warnings
        warned = generate_offer_announcement_posts(
            {
                "company": "FinTech Co",
                "role": "SDE-1",
                "thanks": "my peers",
                "lesson_learned": "got a 24 LPA package while working on stealth project",
            }
        )
        self.assertEqual(len(warned["warnings"]), 2)
        self.assertIn("confidentiality_reminder", warned)

    def test_missing_required_fields_rejected(self):
        with self.assertRaises(OfferAnnouncementError) as c1:
            generate_offer_announcement_posts({"company": "", "role": "SDE"})
        self.assertEqual(c1.exception.status_code, 400)

        with self.assertRaises(OfferAnnouncementError) as c2:
            generate_offer_announcement_posts({"company": "Acme", "role": ""})
        self.assertEqual(c2.exception.status_code, 400)

    def test_template_renders_reminder_editable_drafts_and_passes_wiring_audit(self):
        wiring = inspect_template_wiring(
            REPO_ROOT,
            REPO_ROOT / "templates" / "offer_announcement.html",
        )
        self.assertEqual(wiring["missing_scripts"], [])
        self.assertEqual(wiring["unlabeled_controls"], [])

        env = Environment(loader=FileSystemLoader(str(REPO_ROOT / "templates")), autoescape=True)
        env.globals["url_for"] = lambda endpoint, **kw: f"/static/{kw.get('filename', '')}"
        env.globals["csrf_token"] = lambda: "test-csrf"
        rendered = env.get_template("offer_announcement.html").render(
            confidentiality_reminder=CONFIDENTIALITY_REMINDER,
            confidentiality_checklist=CONFIDENTIALITY_CHECKLIST,
            prefill_company="",
            prefill_role="",
            request=type("Req", (), {"path": "/offer-announcement"})(),
            session={},
        )
        self.assertIn("Confidentiality &amp; Tagging Reminder", rendered)
        self.assertIn('id="campusGroupDraft"', rendered)
        self.assertIn('id="linkedinDraft"', rendered)
        self.assertIn('id="btnCopyCampusDraft"', rendered)
        self.assertIn('id="btnCopyLinkedinDraft"', rendered)
        self.assertIn("execCommand", rendered)

    @unittest.skipUnless(_HAS_FLASK, "Flask app dependencies not installed")
    def test_flask_endpoints_work_when_flask_installed(self):
        from routes import create_app

        app = create_app()
        app.config["TESTING"] = True
        app.config["WTF_CSRF_ENABLED"] = False
        with app.test_client() as client:
            r_page = client.get("/offer-announcement")
            self.assertEqual(r_page.status_code, 200)
            self.assertIn("Confidentiality", r_page.get_data(as_text=True))

            r_gen = client.post(
                "/api/offer-announcement/generate",
                json={
                    "company": "Acme",
                    "role": "SWE",
                    "thanks": "Mentors",
                    "lesson_learned": "Consistency matters",
                },
            )
            self.assertEqual(r_gen.status_code, 200)
            data = r_gen.get_json()
            self.assertIn("campus_group", data)
            self.assertIn("linkedin", data)


if __name__ == "__main__":
    unittest.main()
