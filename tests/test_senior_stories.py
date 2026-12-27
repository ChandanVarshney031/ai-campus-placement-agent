"""
Tests for Issue #2430: Placed Senior Placement Stories & Moderation.
"""

from __future__ import annotations

import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from scripts.audit_blueprint_wiring import inspect_template_wiring
from utils.senior_stories_service import (
    SeniorStoryError,
    delete_own_senior_story,
    list_author_senior_stories,
    list_moderation_queue,
    list_published_senior_stories,
    moderate_senior_story,
    submit_senior_story,
    update_own_senior_story,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_HAS_FLASK = (
    importlib.util.find_spec("flask") is not None
    and importlib.util.find_spec("dotenv") is not None
)


class TestSeniorStories2430(unittest.TestCase):
    def test_stories_publish_only_after_consent_and_admin_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "stories_mod.db")

            # Missing explicit consent is rejected
            with self.assertRaises(SeniorStoryError) as ctx:
                submit_senior_story(
                    author_id="stu_sen_1",
                    company="Google",
                    role="SWE",
                    branch="CSE",
                    graduation_year=2025,
                    prep_timeline="6 months DSA + system design",
                    mistakes_made="Ignored mock behavioral prep early",
                    advice="Practice explaining tradeoffs aloud",
                    consent_given=False,
                    db_path=db_path,
                )
            self.assertEqual(ctx.exception.status_code, 400)

            # Submitted with consent -> pending moderation, NOT published yet
            created = submit_senior_story(
                author_id="stu_sen_1",
                company="Google",
                role="SWE",
                branch="CSE",
                graduation_year=2025,
                prep_timeline="6 months DSA + system design",
                mistakes_made="Ignored mock behavioral prep early",
                advice="Practice explaining tradeoffs aloud",
                consent_given=True,
                author_name="Raghav Menon",
                db_path=db_path,
            )
            self.assertEqual(created["moderation_status"], "pending")
            self.assertEqual(list_published_senior_stories(db_path=db_path)["total_published"], 0)
            self.assertEqual(len(list_moderation_queue(actor_role="admin", db_path=db_path)), 1)

            # Non-admin cannot approve
            with self.assertRaises(SeniorStoryError) as auth_ctx:
                moderate_senior_story(
                    story_id=created["id"],
                    action="approve",
                    moderator_id="stu_2",
                    actor_role="student",
                    db_path=db_path,
                )
            self.assertEqual(auth_ctx.exception.status_code, 403)

            # Admin rejects -> stays unpublished
            rejected = moderate_senior_story(
                story_id=created["id"],
                action="reject",
                moderator_id="admin_1",
                actor_role="admin",
                notes="Please expand timeline",
                db_path=db_path,
            )
            self.assertEqual(rejected["moderation_status"], "rejected")
            self.assertEqual(list_published_senior_stories(db_path=db_path)["total_published"], 0)

            # Admin approves -> published
            approved = moderate_senior_story(
                story_id=created["id"],
                action="approve",
                moderator_id="admin_1",
                actor_role="admin",
                db_path=db_path,
            )
            self.assertEqual(approved["moderation_status"], "approved")
            pub = list_published_senior_stories(db_path=db_path)
            self.assertEqual(pub["total_published"], 1)
            self.assertEqual(pub["stories"][0]["display_author"], "Raghav Menon")

    def test_anonymous_stories_hide_name_and_contact_and_filters_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "stories_anon_filter.db")

            s_anon = submit_senior_story(
                author_id="stu_hidden_9",
                company="Microsoft",
                role="SWE-1",
                branch="IT",
                graduation_year=2025,
                prep_timeline="4 months core CS + graphs",
                mistakes_made="Applied too late to internships",
                advice="Keep a concise revision sheet",
                consent_given=True,
                is_anonymous=True,
                author_name="Secret Senior Name",
                author_contact="secret@example.edu",
                db_path=db_path,
            )
            s_named = submit_senior_story(
                author_id="stu_named_2",
                company="Razorpay",
                role="Backend Engineer",
                branch="CSE",
                graduation_year=2024,
                prep_timeline="Built 2 backend REST services + SQL tuning",
                mistakes_made="Memorized solutions instead of debugging",
                advice="Read error logs carefully",
                consent_given=True,
                is_anonymous=False,
                author_name="Anjali Nair",
                author_contact="linkedin.com/in/anjali",
                db_path=db_path,
            )
            moderate_senior_story(story_id=s_anon["id"], action="approve", moderator_id="admin", actor_role="admin", db_path=db_path)
            moderate_senior_story(story_id=s_named["id"], action="approve", moderator_id="admin", actor_role="admin", db_path=db_path)

            all_pub = list_published_senior_stories(db_path=db_path)
            self.assertEqual(all_pub["total_published"], 2)

            anon_pub = [s for s in all_pub["stories"] if s["id"] == s_anon["id"]][0]
            self.assertEqual(anon_pub["display_author"], "Anonymous Senior")
            self.assertIsNone(anon_pub["author_name"])
            self.assertIsNone(anon_pub["author_contact"])
            self.assertNotIn("author_id", anon_pub)
            self.assertNotIn("Secret Senior Name", str(anon_pub))
            self.assertNotIn("secret@example.edu", str(anon_pub))
            self.assertNotIn("stu_hidden_9", str(anon_pub))

            # Filter by company
            by_company = list_published_senior_stories(company="Microsoft", db_path=db_path)
            self.assertEqual([s["id"] for s in by_company["stories"]], [s_anon["id"]])

            # Filter by branch
            by_branch = list_published_senior_stories(branch="CSE", db_path=db_path)
            self.assertEqual([s["id"] for s in by_branch["stories"]], [s_named["id"]])

            # Filter by graduation year
            by_year = list_published_senior_stories(graduation_year=2024, db_path=db_path)
            self.assertEqual([s["id"] for s in by_year["stories"]], [s_named["id"]])

            # Combined filters
            combo = list_published_senior_stories(company="Microsoft", graduation_year=2025, db_path=db_path)
            self.assertEqual(combo["filtered_count"], 1)

    def test_authors_can_edit_or_remove_own_story_at_any_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "stories_author.db")
            story = submit_senior_story(
                author_id="author_1",
                company="Flipkart",
                role="SDE",
                branch="ECE",
                graduation_year=2025,
                prep_timeline="3 months prep",
                mistakes_made="Skipped SQL practice",
                advice="Revise DBMS joins",
                consent_given=True,
                is_anonymous=False,
                author_name="Dev",
                db_path=db_path,
            )
            moderate_senior_story(story_id=story["id"], action="approve", moderator_id="admin", actor_role="admin", db_path=db_path)
            self.assertEqual(list_published_senior_stories(db_path=db_path)["total_published"], 1)

            # Different student cannot edit or delete
            with self.assertRaises(SeniorStoryError) as e_ctx:
                update_own_senior_story(
                    story_id=story["id"],
                    author_id="other_student",
                    updates={"advice": "Hacked"},
                    db_path=db_path,
                )
            self.assertEqual(e_ctx.exception.status_code, 403)

            with self.assertRaises(SeniorStoryError) as d_ctx:
                delete_own_senior_story(
                    story_id=story["id"],
                    author_id="other_student",
                    db_path=db_path,
                )
            self.assertEqual(d_ctx.exception.status_code, 403)

            # Author edits story -> updated & moves back to pending re-review
            edited = update_own_senior_story(
                story_id=story["id"],
                author_id="author_1",
                updates={"advice": "Revise DBMS joins and indexing", "is_anonymous": True},
                db_path=db_path,
            )
            self.assertEqual(edited["advice"], "Revise DBMS joins and indexing")
            self.assertTrue(edited["is_anonymous"])
            self.assertEqual(edited["moderation_status"], "pending")

            # Author deletes story -> removed completely (and moderation logs cascade)
            del_res = delete_own_senior_story(story_id=story["id"], author_id="author_1", db_path=db_path)
            self.assertTrue(del_res["deleted"])
            self.assertEqual(list_author_senior_stories(author_id="author_1", db_path=db_path), [])

            conn = sqlite3.connect(db_path)
            log_cnt = conn.execute("SELECT COUNT(*) FROM senior_story_moderation_logs").fetchone()[0]
            conn.close()
            self.assertEqual(log_cnt, 0)

    def test_template_renders_and_passes_wiring_audit(self):
        wiring = inspect_template_wiring(
            REPO_ROOT,
            REPO_ROOT / "templates" / "senior_stories.html",
        )
        self.assertEqual(wiring["missing_scripts"], [])
        self.assertEqual(wiring["unlabeled_controls"], [])

        env = Environment(loader=FileSystemLoader(str(REPO_ROOT / "templates")), autoescape=True)
        env.globals["url_for"] = lambda endpoint, **kw: f"/static/{kw.get('filename', '')}"
        env.globals["csrf_token"] = lambda: "test-csrf"
        rendered = env.get_template("senior_stories.html").render(
            data={
                "stories": [],
                "total_published": 0,
                "filtered_count": 0,
                "filters": {"companies": [], "branches": ["CSE"], "years": [2026]},
            },
            my_stories=[],
            moderation_queue=[],
            is_admin=True,
            signed_in=True,
            selected_company="",
            selected_branch="",
            selected_year="",
            selected_query="",
            request=type("Req", (), {"path": "/senior-stories"})(),
            session={"user_id": "stu_1"},
        )
        self.assertIn("Placed Senior Placement Stories", rendered)
        self.assertIn("storyConsentCheck", rendered)
        self.assertIn("Admin Moderation Queue", rendered)

    @unittest.skipUnless(_HAS_FLASK, "Flask app dependencies not installed")
    def test_flask_endpoints_work_when_flask_installed(self):
        import config
        from routes import create_app

        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "flask_stories.db")
            orig_db = config.Config.DATABASE_PATH
            config.Config.DATABASE_PATH = db_path
            try:
                app = create_app()
                app.config["TESTING"] = True
                app.config["WTF_CSRF_ENABLED"] = False
                with app.test_client() as stu:
                    with stu.session_transaction() as sess:
                        sess["user_id"] = "stu_a"
                    r_sub = stu.post(
                        "/api/senior-stories",
                        json={
                            "company": "TCS",
                            "role": "Prime",
                            "branch": "CSE",
                            "graduation_year": 2026,
                            "prep_timeline": "3 months",
                            "mistakes_made": "None",
                            "advice": "Stay consistent",
                            "consent_given": True,
                            "is_anonymous": True,
                        },
                    )
                    self.assertEqual(r_sub.status_code, 201)
                    self.assertEqual(stu.get("/api/admin/senior-stories/queue").status_code, 403)
            finally:
                config.Config.DATABASE_PATH = orig_db


if __name__ == "__main__":
    unittest.main()
