"""Unit & integration tests for Custom Voice Fillers & Target Pace Range (#2717)."""

import ast
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import config
from utils.voice_preferences_service import (
    DEFAULT_PACE_MAX_WPM,
    DEFAULT_PACE_MIN_WPM,
    get_voice_preferences,
    reset_voice_preferences,
    save_voice_preferences,
)

try:
    from app import app
    from utils.database import init_db

    FLASK_AVAILABLE = True
except ModuleNotFoundError:
    app = None
    FLASK_AVAILABLE = False

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestVoiceCustomGoals2717(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmpdir.name) / "voice_prefs_test.db")
        self._db_patch = patch.object(config, "DATABASE_PATH", self.db_path)
        self._base_patch = patch.object(config, "BASE_DIR", self._tmpdir.name)
        self._db_patch.start()
        self._base_patch.start()

    def tearDown(self):
        self._base_patch.stop()
        self._db_patch.stop()
        self._tmpdir.cleanup()

    def test_per_student_preferences_persist_and_reset(self):
        default_a = get_voice_preferences("student_alpha")
        self.assertEqual(default_a["custom_fillers"], [])
        self.assertEqual(default_a["pace_min_wpm"], DEFAULT_PACE_MIN_WPM)
        self.assertEqual(default_a["pace_max_wpm"], DEFAULT_PACE_MAX_WPM)

        saved_a = save_voice_preferences(
            student_id="student_alpha",
            custom_fillers=["you see", "Moving Forward", "you see", "honestly"],
            pace_min_wpm=120,
            pace_max_wpm=150,
        )
        self.assertEqual(saved_a["custom_fillers"], ["you see", "moving forward", "honestly"])
        self.assertEqual(saved_a["pace_min_wpm"], 120)
        self.assertEqual(saved_a["pace_max_wpm"], 150)
        self.assertEqual(saved_a["pace_target_label"], "120-150 WPM")

        # Isolated per student
        default_b = get_voice_preferences("student_beta")
        self.assertEqual(default_b["custom_fillers"], [])
        self.assertEqual(default_b["pace_min_wpm"], DEFAULT_PACE_MIN_WPM)

        # Reset student A
        reset_a = reset_voice_preferences("student_alpha")
        self.assertEqual(reset_a["custom_fillers"], [])
        self.assertEqual(reset_a["pace_min_wpm"], DEFAULT_PACE_MIN_WPM)
        self.assertEqual(reset_a["pace_max_wpm"], DEFAULT_PACE_MAX_WPM)

    def test_speech_metrics_module_stays_local_without_audio_or_transcript_upload(self):
        metrics_js = (REPO_ROOT / "static" / "js" / "modules" / "speech_metrics.js").read_text(encoding="utf-8")
        # Strictly local processing — no network upload calls
        self.assertNotIn("fetch(", metrics_js)
        self.assertNotIn("XMLHttpRequest", metrics_js)
        self.assertNotIn("sendBeacon", metrics_js)
        for fn_name in (
            "normalizeCustomFillers",
            "normalizePaceTargetRange",
            "getVoiceFeedbackPreferences",
            "saveVoiceFeedbackPreferences",
            "resetVoiceFeedbackPreferences",
            "recordLocalSessionSpeechProgress",
            "getLocalSessionSpeechProgress",
            "analyzeTranscriptDelivery",
        ):
            self.assertIn(fn_name, metrics_js)

        interview_html = (REPO_ROOT / "templates" / "interview.html").read_text(encoding="utf-8")
        for el_id in (
            "voicePaceTargetBadge",
            "voiceGoalsConfigPanel",
            "inputCustomFillers",
            "inputPaceMinWpm",
            "inputPaceMaxWpm",
            "btnSaveVoiceGoals",
            "btnResetVoiceGoals",
            "modalPaceTargetText",
        ):
            self.assertIn(el_id, interview_html)

        history_html = (REPO_ROOT / "templates" / "interview_history.html").read_text(encoding="utf-8")
        self.assertIn("Pace Target", history_html)
        self.assertIn("data-pace-target-cell", history_html)

        route_src = (REPO_ROOT / "routes" / "interview.py").read_text(encoding="utf-8")
        ast.parse(route_src)
        self.assertIn("/api/interview/voice-preferences", route_src)

    @unittest.skipUnless(FLASK_AVAILABLE, "flask package not installed in environment")
    def test_flask_voice_preferences_rejects_audio_and_transcripts_and_persists_settings(self):
        with patch.object(config, "DATABASE_PATH", self.db_path), patch.object(config, "BASE_DIR", self._tmpdir.name):
            init_db()
            app.config["TESTING"] = True
            client = app.test_client()

            # Reject audio / transcript uploads strictly
            r_bad = client.post(
                "/api/interview/voice-preferences",
                json={"transcript": "um I built an app", "custom_fillers": ["yeah"]},
            )
            self.assertEqual(r_bad.status_code, 400)

            r_save = client.post(
                "/api/interview/voice-preferences?student_id=stu_voice_1",
                json={"custom_fillers": ["sort of thing", "so yeah"], "pace_min_wpm": 115, "pace_max_wpm": 145},
            )
            self.assertEqual(r_save.status_code, 200)
            prefs = json.loads(r_save.data)["preferences"]
            self.assertEqual(prefs["custom_fillers"], ["sort of thing", "so yeah"])
            self.assertEqual(prefs["pace_target_label"], "115-145 WPM")

            r_hist = client.get("/interview-history?student_id=stu_voice_1")
            self.assertEqual(r_hist.status_code, 200)
            self.assertIn("115-145 WPM", r_hist.get_data(as_text=True))

            r_reset = client.delete("/api/interview/voice-preferences?student_id=stu_voice_1")
            self.assertEqual(r_reset.status_code, 200)
            self.assertEqual(json.loads(r_reset.data)["preferences"]["custom_fillers"], [])


if __name__ == "__main__":
    unittest.main()
