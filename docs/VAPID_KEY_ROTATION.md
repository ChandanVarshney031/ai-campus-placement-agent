# Web Push VAPID Key Rotation Guide

This guide explains how to rotate Web Push VAPID keys (`VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, and `VAPID_CLAIMS_SUB`), how rotation affects existing browser push subscriptions, and how permanent (`404`/`410`/`401`/`403`) versus temporary (`5xx`/`429`) delivery errors are handled (#2946).

---

## 1. Environment Variables

The application reads VAPID configuration solely from environment variables via `get_vapid_config()` in [`utils/web_push_service.py`](../utils/web_push_service.py):

| Variable | Purpose |
|---|---|
| `VAPID_PUBLIC_KEY` | URL-safe Base64 P-256 public key exposed to browsers at `/api/push/vapid-public-key` |
| `VAPID_PRIVATE_KEY` | Private key used to sign outgoing Web Push JWT claims (never exposed to clients) |
| `VAPID_CLAIMS_SUB` | Operator contact URI included in VAPID JWT `sub` claim (e.g. `mailto:admin@campus.edu`) |

> Never commit private VAPID keys to git or print them in logs.

---

## 2. Effect on Existing Subscriptions

Each browser `PushManager` subscription is cryptographically bound by the browser push service (FCM, Mozilla autopush, Apple Web Push) to the `applicationServerKey` (`VAPID_PUBLIC_KEY`) used when the student subscribed.

When you rotate `VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY`:

1. **Existing subscriptions cannot be verified with the new keypair.** Any send signed with the new `VAPID_PRIVATE_KEY` toward an endpoint subscribed under the old key will be rejected by the push service with a permanent authorization/expiration status (`401`, `403`, `404`, or `410`).
2. **Failed sends delete stale subscriptions automatically.** `send_push_to_user()` treats `400`, `401`, `403`, `404`, and `410` (`PERMANENT_FAILURE_STATUS_CODES`) as permanent failures: it does **not** retry them and immediately deletes those rows from `web_push_subscriptions`.
3. **Students must re-subscribe on next visit.** Once old subscriptions are cleared (automatically on send failure or proactively during maintenance), the client fetches the new `/api/push/vapid-public-key` and re-subscribes when the student toggles Web Push on in Notification Preferences.
4. **Temporary push service errors (`500`, `502`, `503`, `504`, `429`, `408`) are never deleted.** `send_push_to_user()` retries temporary failures up to a bounded limit (`DEFAULT_MAX_TEMP_RETRIES = 2`, total 3 attempts with backoff) and preserves subscriptions even if all retry attempts fail.

---

## 3. Safe VAPID Key Rotation Procedure

1. **Generate a new ECDSA P-256 VAPID keypair** locally (never on an untrusted web tool):
   ```bash
   python3 -c "from py_vapid import Vapid; v = Vapid(); v.generate_keys(); print('VAPID_PUBLIC_KEY=', v.public_key); print('VAPID_PRIVATE_KEY=', v.private_key)"
   ```
2. **Update deployment secrets** (`VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, and optionally `VAPID_CLAIMS_SUB`) in your hosting provider / `.env`.
3. **Restart or redeploy** all application workers so `get_vapid_config()` returns the new keypair consistently across `/api/push/vapid-public-key` and background reminder workers.
4. **Handle existing subscriptions cleanly**:
   - **Lazy cleanup (default):** As soon as reminders run with the new keys, rejected endpoints (`401`/`403`/`404`/`410`) are automatically deleted from `web_push_subscriptions` without retries.
   - **Immediate proactive reset (optional):** If migrating keys after a compromise, clear stale rows before announcing re-opt-in:
     ```sql
     DELETE FROM web_push_subscriptions;
     UPDATE user_push_preferences SET push_enabled = 0;
     ```
5. **Verify recovery:** Confirm `GET /api/push/vapid-public-key` returns HTTP `200` with the new `public_key`, re-subscribe a test browser in `/notification-preferences`, and verify a test push returns HTTP `201`.

---

## 4. Related Guides

- [SECRET_ROTATION_GUIDE.md](./SECRET_ROTATION_GUIDE.md) — General secret rotation and incident response playbook.
