"""Tests for Issue #2946: Web Push 404/410 cleanup, bounded retries on 500, and VAPID rotation docs."""

from pathlib import Path
import sqlite3
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Allow utils.database -> utils.web_push_service import even in minimal sandboxes without flask
if "flask" not in sys.modules:
    import importlib.util

    if importlib.util.find_spec("flask") is None:
        _fake_flask = types.ModuleType("flask")
        _fake_flask.request = MagicMock()
        _fake_flask.jsonify = MagicMock()
        _fake_flask.flash = MagicMock()
        _fake_flask.redirect = MagicMock()
        _fake_flask.url_for = MagicMock()
        _fake_flask.make_response = MagicMock()
        _fake_flask.render_template = MagicMock()
        _fake_flask.session = {}
        sys.modules["flask"] = _fake_flask

from utils.web_push_service import (
    DEFAULT_MAX_TEMP_RETRIES,
    PushDeliveryError,
    build_safe_push_payload,
    ensure_web_push_tables,
    list_user_push_subscriptions,
    register_push_subscription,
    send_push_to_user,
)


class TestWebPushRetryCleanupAndVapidDocs2946(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        ensure_web_push_tables(self.conn)
        self._env_patch = patch.dict(
            "os.environ",
            {
                "VAPID_PUBLIC_KEY": "BTestPublicKey123",
                "VAPID_PRIVATE_KEY": "TestPrivateKey456",
                "VAPID_CLAIMS_SUB": "mailto:test@campus.edu",
            },
        )
        self._env_patch.start()

    def tearDown(self):
        self._env_patch.stop()
        self.conn.close()

    def _register_endpoints(self, user_id: str, *endpoints: str) -> None:
        for ep in endpoints:
            register_push_subscription(
                user_id,
                {"endpoint": ep, "keys": {"p256dh": "k1", "auth": "a1"}},
                conn=self.conn,
            )

    def test_201_410_and_404_mock_responses_delete_gone_without_retries(self):
        ep_ok = "https://push.example.com/sub/ok-201"
        ep_gone = "https://push.example.com/sub/gone-410"
        ep_missing = "https://push.example.com/sub/missing-404"
        self._register_endpoints("stu_2946_a", ep_ok, ep_gone, ep_missing)

        calls = {ep_ok: 0, ep_gone: 0, ep_missing: 0}

        def mocked_sender(subscription_info, data, vapid_private_key, vapid_claims):
            ep = subscription_info["endpoint"]
            calls[ep] += 1
            if ep == ep_ok:
                return MagicMock(status_code=201)
            if ep == ep_gone:
                raise PushDeliveryError("Gone", status_code=410)
            return MagicMock(status_code=404)

        res = send_push_to_user(
            "stu_2946_a",
            build_safe_push_payload(days_remaining=1),
            push_sender=mocked_sender,
            conn=self.conn,
            retry_backoff_seconds=0,
        )

        self.assertEqual(res["sent_count"], 1)
        self.assertEqual(res["removed_count"], 2)
        self.assertEqual(res["failed_count"], 0)
        self.assertEqual(res["retry_count"], 0)
        # 404 and 410 must NOT be retried
        self.assertEqual(calls, {ep_ok: 1, ep_gone: 1, ep_missing: 1})

        remaining = [s["endpoint"] for s in list_user_push_subscriptions("stu_2946_a", conn=self.conn)]
        self.assertEqual(remaining, [ep_ok])

    def test_500_temporary_error_retries_with_limit_and_never_deletes_subscription(self):
        ep_500 = "https://push.example.com/sub/temp-500"
        self._register_endpoints("stu_2946_b", ep_500)

        attempts = 0
        sleeps = []

        def failing_500_sender(subscription_info, data, vapid_private_key, vapid_claims):
            nonlocal attempts
            attempts += 1
            return MagicMock(status_code=500)

        res = send_push_to_user(
            "stu_2946_b",
            build_safe_push_payload(days_remaining=2),
            push_sender=failing_500_sender,
            conn=self.conn,
            max_retries=DEFAULT_MAX_TEMP_RETRIES,
            retry_backoff_seconds=0.1,
            sleep_fn=sleeps.append,
        )

        self.assertEqual(attempts, 1 + DEFAULT_MAX_TEMP_RETRIES)
        self.assertEqual(res["sent_count"], 0)
        self.assertEqual(res["removed_count"], 0)
        self.assertEqual(res["failed_count"], 1)
        self.assertEqual(res["retry_count"], DEFAULT_MAX_TEMP_RETRIES)
        self.assertEqual(len(sleeps), DEFAULT_MAX_TEMP_RETRIES)

        # Subscription must remain intact after temporary 500 errors
        remaining = [s["endpoint"] for s in list_user_push_subscriptions("stu_2946_b", conn=self.conn)]
        self.assertEqual(remaining, [ep_500])

    def test_500_followed_by_201_succeeds_within_retry_limit(self):
        ep_flaky = "https://push.example.com/sub/flaky-500-then-201"
        self._register_endpoints("stu_2946_c", ep_flaky)

        responses = [
            PushDeliveryError("Upstream 500", status_code=500),
            MagicMock(status_code=500),
            MagicMock(status_code=201),
        ]
        attempts = 0

        def flaky_sender(subscription_info, data, vapid_private_key, vapid_claims):
            nonlocal attempts
            outcome = responses[attempts]
            attempts += 1
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        res = send_push_to_user(
            "stu_2946_c",
            build_safe_push_payload(),
            push_sender=flaky_sender,
            conn=self.conn,
            max_retries=2,
            retry_backoff_seconds=0,
        )

        self.assertEqual(attempts, 3)
        self.assertEqual(res["sent_count"], 1)
        self.assertEqual(res["removed_count"], 0)
        self.assertEqual(res["failed_count"], 0)
        self.assertEqual(res["retry_count"], 2)
        self.assertEqual(len(list_user_push_subscriptions("stu_2946_c", conn=self.conn)), 1)

    def test_vapid_key_rotation_documentation_exists_and_explains_subscription_impact(self):
        doc_path = PROJECT_ROOT / "docs" / "VAPID_KEY_ROTATION.md"
        self.assertTrue(doc_path.exists())
        text = doc_path.read_text(encoding="utf-8")
        self.assertIn("VAPID_PUBLIC_KEY", text)
        self.assertIn("VAPID_PRIVATE_KEY", text)
        self.assertIn("existing", text.lower())
        self.assertIn("re-subscribe", text.lower())
        self.assertIn("410", text)
        self.assertIn("404", text)

        sec_guide = (PROJECT_ROOT / "docs" / "SECRET_ROTATION_GUIDE.md").read_text(encoding="utf-8")
        self.assertIn("VAPID_KEY_ROTATION.md", sec_guide)


if __name__ == "__main__":
    unittest.main()
