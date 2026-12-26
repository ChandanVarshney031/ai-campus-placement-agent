import os
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

try:
    import flask  # noqa: F401
    from app import create_app  # noqa: F401
    from utils.saved_data_search_service import highlight_snippet  # noqa: F401

    FLASK_AVAILABLE = True
except Exception:
    FLASK_AVAILABLE = False
    highlight_snippet = None

from utils.fts_search_service import (
    ensure_fts5_search_index,
    format_safe_highlighted_snippet,
    sanitize_fts5_query,
    search_notes_and_saved_questions_fts,
)


def _create_base_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS job_applications (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            company_name TEXT NOT NULL,
            role_title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Applied',
            application_date TEXT NOT NULL,
            location TEXT DEFAULT 'Remote',
            notes TEXT DEFAULT ''
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS bookmarked_interview_questions (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            question_id TEXT NOT NULL,
            question_text TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Technical',
            company_name TEXT NOT NULL DEFAULT 'General',
            notes TEXT DEFAULT '',
            practice_answer TEXT DEFAULT '',
            UNIQUE(student_id, question_id)
        )
        """
    )
    conn.commit()


class FTS5SearchServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "fts5_test.db")
        self.conn = sqlite3.connect(self.db_path)
        _create_base_tables(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmpdir.cleanup()

    def test_backfill_and_triggers_sync_insert_update_delete_for_notes_and_questions(self):
        # Pre-existing rows before ensure_fts5_search_index is called
        self.conn.execute(
            """
            INSERT INTO job_applications (id, student_id, company_name, role_title, application_date, notes)
            VALUES ('app_pre', 'stu_1', 'Databricks', 'Data Engineer', '2026-12-01', 'Optimizing query execution plans')
            """
        )
        self.conn.execute(
            """
            INSERT INTO bookmarked_interview_questions (id, student_id, question_id, question_text, notes)
            VALUES ('q_pre', 'stu_1', 'iq_1', 'Design a distributed rate limiter', 'Compare token bucket algorithms')
            """
        )
        self.conn.commit()

        ensure_fts5_search_index(self.conn)

        # Backfill matches word variants via Porter stemmer ('optimize' matches 'Optimizing')
        hits_opt = search_notes_and_saved_questions_fts(
            self.conn, student_id="stu_1", query="optimize"
        )
        self.assertEqual(len(hits_opt), 1)
        self.assertEqual(hits_opt[0]["id"], "app_pre")
        self.assertEqual(hits_opt[0]["category"], "Application")

        hits_dist = search_notes_and_saved_questions_fts(
            self.conn, student_id="stu_1", query="distribute"
        )
        self.assertEqual(len(hits_dist), 1)
        self.assertEqual(hits_dist[0]["id"], "q_pre")
        self.assertEqual(hits_dist[0]["category"], "Saved Question")

        # Trigger: INSERT keeps FTS5 updated immediately without manual re-index
        self.conn.execute(
            """
            INSERT INTO job_applications (id, student_id, company_name, role_title, application_date, notes)
            VALUES ('app_ins', 'stu_1', 'Stripe', 'Backend SDE', '2026-12-05', 'Idempotent webhooks check')
            """
        )
        self.conn.execute(
            """
            INSERT INTO bookmarked_interview_questions (id, student_id, question_id, question_text, notes)
            VALUES ('q_ins', 'stu_1', 'iq_2', 'Explain webhook signature verification', 'HMAC timing safe compare')
            """
        )
        self.conn.commit()

        hits_wh = search_notes_and_saved_questions_fts(
            self.conn, student_id="stu_1", query="webhook"
        )
        self.assertEqual({h["id"] for h in hits_wh}, {"app_ins", "q_ins"})

        # Trigger: UPDATE replaces old tokens with new tokens cleanly
        self.conn.execute(
            "UPDATE job_applications SET notes = 'GraphQL schema stitching notes' WHERE id = 'app_ins'"
        )
        self.conn.execute(
            "UPDATE bookmarked_interview_questions SET question_text = 'Explain GraphQL federation', notes = 'Subgraph resolvers' WHERE id = 'q_ins'"
        )
        self.conn.commit()

        self.assertEqual(
            search_notes_and_saved_questions_fts(self.conn, student_id="stu_1", query="webhook"),
            [],
        )
        hits_gql = search_notes_and_saved_questions_fts(
            self.conn, student_id="stu_1", query="GraphQL"
        )
        self.assertEqual({h["id"] for h in hits_gql}, {"app_ins", "q_ins"})

        # Trigger: DELETE removes rows from FTS5 immediately
        self.conn.execute("DELETE FROM job_applications WHERE id = 'app_ins'")
        self.conn.execute("DELETE FROM bookmarked_interview_questions WHERE id = 'q_ins'")
        self.conn.commit()

        self.assertEqual(
            search_notes_and_saved_questions_fts(self.conn, student_id="stu_1", query="GraphQL"),
            [],
        )

    def test_ranking_title_match_above_body_match_and_student_isolation(self):
        ensure_fts5_search_index(self.conn)
        self.conn.execute(
            """
            INSERT INTO bookmarked_interview_questions (id, student_id, question_id, question_text, notes)
            VALUES
              ('q_body_hit', 'stu_rank', 'r1', 'General behavioral question', 'Mention caching improvements in project'),
              ('q_title_hit', 'stu_rank', 'r2', 'Caching eviction policy comparison', 'LRU vs LFU'),
              ('q_other_user', 'stu_other', 'r3', 'Caching secret question', 'Should not leak')
            """
        )
        self.conn.commit()

        hits = search_notes_and_saved_questions_fts(
            self.conn, student_id="stu_rank", query="caching"
        )
        self.assertEqual(len(hits), 2)
        self.assertEqual(hits[0]["id"], "q_title_hit")
        self.assertEqual(hits[1]["id"], "q_body_hit")
        self.assertLessEqual(hits[0]["rank_score"], hits[1]["rank_score"])

    def test_safe_escaped_highlighting_prevents_xss(self):
        ensure_fts5_search_index(self.conn)
        self.conn.execute(
            """
            INSERT INTO job_applications (id, student_id, company_name, role_title, application_date, notes)
            VALUES (
                'app_xss',
                'stu_xss',
                'Acme <script>alert(1)</script>',
                'Security Engineer',
                '2026-12-10',
                'Check <img src=x onerror=alert(2)> caching sanitization carefully'
            )
            """
        )
        self.conn.commit()

        hits = search_notes_and_saved_questions_fts(
            self.conn, student_id="stu_xss", query="caching"
        )
        self.assertEqual(len(hits), 1)
        snippet = hits[0]["snippet"]
        self.assertIn("<mark>caching</mark>", snippet)
        self.assertNotIn("<img", snippet)
        self.assertNotIn("<script>", hits[0]["highlighted_title"])
        self.assertIn("&lt;img", snippet)
        self.assertIn("&lt;script&gt;", hits[0]["highlighted_title"])

        # highlight_snippet fallback helper also escapes XSS safely when Flask/DB stack is loaded
        if highlight_snippet is not None:
            hl = highlight_snippet("<b>bold</b> kubernetes <script>alert(1)</script>", "kubernetes")
            self.assertIn("<mark>kubernetes</mark>", hl)
            self.assertNotIn("<script>", hl)
            self.assertIn("&lt;script&gt;", hl)

        # Unbalanced or spoofed text stays escaped in format_safe_highlighted_snippet
        self.assertEqual(
            format_safe_highlighted_snippet("<script>\uE000test\uE001</script>"),
            "&lt;script&gt;<mark>test</mark>&lt;/script&gt;",
        )

    def test_special_characters_and_fts_operators_sanitized_without_syntax_errors(self):
        ensure_fts5_search_index(self.conn)
        self.conn.execute(
            """
            INSERT INTO job_applications (id, student_id, company_name, role_title, application_date, notes)
            VALUES ('app_spec', 'stu_spec', 'EdgeSystems', 'Systems Intern', '2026-12-11', 'Worked with C++ and Node.js APIs')
            """
        )
        self.conn.commit()

        tricky_queries = [
            "",
            "   ",
            "***",
            "???!@#",
            '"unclosed quote',
            "title:injected OR NOT (bad*",
            "c++",
            "node.js",
            "NEAR(a, b) ^ 2",
            "AND OR NOT",
            "api' ; DROP TABLE job_applications; --",
        ]
        for q in tricky_queries:
            # Never raises sqlite3.OperationalError
            sanitized = sanitize_fts5_query(q)
            self.assertNotIn("NEAR(", sanitized)
            res = search_notes_and_saved_questions_fts(
                self.conn, student_id="stu_spec", query=q
            )
            self.assertIsInstance(res, list)

        # Verify actual special-character query matches expected record
        node_hits = search_notes_and_saved_questions_fts(
            self.conn, student_id="stu_spec", query="node.js"
        )
        self.assertEqual(len(node_hits), 1)
        self.assertEqual(node_hits[0]["id"], "app_spec")

    def test_migration_registered_for_fts5(self):
        with open(os.path.join(ROOT, "db", "migrations.py"), "r", encoding="utf-8") as fh:
            src = fh.read()
        self.assertIn("025_fts5_notes_questions", src)
        self.assertIn("ensure_fts5_search_index", src)


@unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
class FTS5SearchRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def test_user_search_handles_special_chars_and_saved_questions(self):
        with self.client.session_transaction() as sess:
            sess["user_id"] = "srch_fts_route_user"

        res = self.client.get('/api/user/search?q="unclosed%20AND%20OR%20c++')
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.get_json()["success"])


if __name__ == "__main__":
    unittest.main()
