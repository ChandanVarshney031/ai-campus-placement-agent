"""Unit & integration tests for Timed Typing Test Practice (#2715)."""

import ast
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bs4 import BeautifulSoup

import config
from utils.typing_test_service import (
    DATA_FILE_PATH,
    MIN_REQUIRED_PASSAGES,
    TypingPassageDataError,
    compute_typing_evaluation,
    get_typing_progress,
    load_typing_passages,
    record_typing_test_result,
)

try:
    from app import app
    from utils.database import init_db

    FLASK_AVAILABLE = True
except ModuleNotFoundError:
    app = None
    FLASK_AVAILABLE = False

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestTypingTest2715(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmpdir.name) / "typing_test.db")
        self._db_patch = patch.object(config, "DATABASE_PATH", self.db_path)
        self._base_patch = patch.object(config, "BASE_DIR", self._tmpdir.name)
        self._db_patch.start()
        self._base_patch.start()

    def tearDown(self):
        self._base_patch.stop()
        self._db_patch.stop()
        self._tmpdir.cleanup()

    def test_passages_data_file_has_at_least_twenty_entries_across_lengths(self):
        all_passages = load_typing_passages(data_path=DATA_FILE_PATH)
        self.assertGreaterEqual(len(all_passages), MIN_REQUIRED_PASSAGES)
        categories = {p["length_category"] for p in all_passages}
        self.assertEqual(categories, {"short", "medium", "long"})
        for p in all_passages:
            self.assertTrue(p["id"])
            self.assertTrue(p["title"])
            self.assertGreater(p["word_count"], 10)

        short_only = load_typing_passages(length_category="short", data_path=DATA_FILE_PATH)
        self.assertGreaterEqual(len(short_only), 5)
        self.assertTrue(all(p["length_category"] == "short" for p in short_only))

        # Validation rejects under-populated files
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text(json.dumps({"passages": all_passages[:3]}))
            with self.assertRaises(TypingPassageDataError):
                load_typing_passages(data_path=bad)

    def test_scoring_persistence_and_improvement_over_time(self):
        ev = compute_typing_evaluation(
            target_text="hello world today",
            typed_text="hxllo world toxay",
            elapsed_seconds=15,
            backspace_count=2,
            paste_attempts_blocked=1,
        )
        self.assertEqual(ev["error_count"], 2)
        self.assertAlmostEqual(ev["accuracy"], round((15 / 17) * 100.0, 1))
        self.assertGreater(ev["wpm"], 0)
        self.assertEqual(ev["backspace_count"], 2)
        self.assertEqual(ev["paste_attempts_blocked"], 1)
        self.assertEqual(len(ev["common_errors"]), 2)

        # Save two attempts for student to verify storage & improvement trend
        r1 = record_typing_test_result(
            student_id="stu_typ_1",
            passage_id="short_01",
            typed_text="Clean REST APIs retxrn clxar HTTP status codes.",
            elapsed_seconds=30,
            backspace_count=3,
        )
        r2 = record_typing_test_result(
            student_id="stu_typ_1",
            passage_id="short_01",
            typed_text="Clean REST APIs return clear HTTP status codes. Use 200 for successful reads,",
            elapsed_seconds=30,
            backspace_count=1,
        )
        self.assertGreater(r2["wpm"], r1["wpm"])

        prog = get_typing_progress("stu_typ_1")
        self.assertEqual(prog["total_attempts"], 2)
        self.assertGreater(prog["wpm_improvement"], 0)
        self.assertEqual(prog["best_wpm"], r2["wpm"])
        self.assertGreaterEqual(len(prog["top_recurring_errors"]), 1)

    def test_accessibility_keyboard_backspace_and_paste_blocking_wiring(self):
        html = (REPO_ROOT / "templates" / "typing_test.html").read_text(encoding="utf-8")
        soup = BeautifulSoup(html, "html.parser")
        self.assertIsNotNone(soup.find(id="typingPreStartSrText"))
        self.assertIsNotNone(soup.find(id="typingLiveAnnouncer"))
        self.assertEqual(soup.find(id="typingLiveAnnouncer").get("aria-live"), "polite")
        input_el = soup.find(id="typingTestInput")
        self.assertIsNotNone(input_el)
        self.assertEqual(input_el.get("aria-describedby"), "typingPreStartSrText")

        js_src = (REPO_ROOT / "static" / "js" / "modules" / "typing_test.js").read_text(encoding="utf-8")
        for marker in (
            "applyConsistentBackspace",
            "isBlockedPasteAction",
            "insertFromPaste",
            '"paste"',
            '"drop"',
            '"Backspace"',
            '"Escape"',
        ):
            self.assertIn(marker, js_src)

        bp_src = (REPO_ROOT / "blueprints" / "typing_test.py").read_text(encoding="utf-8")
        ast.parse(bp_src)
        routes_init = (REPO_ROOT / "routes" / "__init__.py").read_text(encoding="utf-8")
        self.assertIn("typing_test_bp", routes_init)
        index_html = (REPO_ROOT / "templates" / "index.html").read_text(encoding="utf-8")
        self.assertIn("/typing-test", index_html)

    @unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
    def test_flask_routes_and_submit_flow(self):
        with patch.object(config, "DATABASE_PATH", self.db_path), patch.object(config, "BASE_DIR", self._tmpdir.name):
            init_db()
            app.config["TESTING"] = True
            client = app.test_client()

            r_page = client.get("/typing-test")
            self.assertEqual(r_page.status_code, 200)
            self.assertIn("Timed Placement Typing Test", r_page.get_data(as_text=True))

            r_sub = client.post(
                "/api/typing-test/submit",
                json={
                    "passage_id": "short_01",
                    "typed_text": "Clean REST APIs return clear HTTP status codes.",
                    "elapsed_seconds": 15,
                    "backspace_count": 2,
                    "paste_attempts_blocked": 1,
                },
            )
            self.assertEqual(r_sub.status_code, 200)
            data = json.loads(r_sub.data)
            self.assertTrue(data["success"])
            self.assertEqual(data["result"]["accuracy"], 100.0)
            self.assertEqual(data["progress"]["total_attempts"], 1)


if __name__ == "__main__":
    unittest.main()
