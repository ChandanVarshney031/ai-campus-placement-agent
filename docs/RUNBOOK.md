# Production Incident Runbook

Short, actionable on-call procedures for diagnosing, mitigating, communicating, and recording common production incidents on the AI Campus Placement Agent.

---

## 1. Quick Health Checks & Where Logs Live

### Health & Status Endpoints
Run these first to isolate whether an issue is web, database, storage, or AI-provider specific:

| Check | Endpoint / Command | Expected Healthy Output |
|---|---|---|
| Core health probe | `curl -sS -w "\nHTTP %{http_code}\n" http://localhost:5000/healthz` (aliases: `/health`, `/api/health`) | `HTTP 200` with `database: healthy`, `storage: writable: true` |
| Public status probe | `curl -sS http://localhost:5000/api/system-status/public` (UI: `/status` or `/system-status`) | `overall_status: "operational"` |
| DB migration status | `curl -sS http://localhost:5000/api/migrations/status` | All migrations applied |
| DB integrity & table counts | `curl -sS -H "X-Admin-Key: $ADMIN_SECRET_KEY" http://localhost:5000/api/admin/database/integrity` | `healthy: true` (`PRAGMA integrity_check == ok`) |
| AI error & latency telemetry | Open `/admin/ai-metrics` (or `GET /api/admin/ai-metrics` with `X-Admin-Key`) | Failure rate `< 5%`, normal p95 latency |
| Route latency breakdown | Open `/admin/performance` | Normal request & DB durations |

### Where Logs Are
- **Application Logs (`stdout`)**: Configured in `utils/logger_config.py` (`LOG_LEVEL`, default `INFO`; `LOG_FORMAT` = `key_value`, `json`, or `text`). Every HTTP log line carries `req_id` (`X-Request-ID` response header), and resume text, emails, phone numbers, and API keys are redacted automatically.
  - **Linux VM / Systemd**: `journalctl -u <service-name> -n 200 --no-pager` (or `/var/log/` if redirected).
  - **Docker**: `docker logs --tail 200 <container-id>`.
  - **Vercel Serverless (`VERCEL=1`)**: Vercel Dashboard → Project → **Logs** (filter by `req_id` or status `500`/`503`).
- **Slow SQL Queries**: Set `SLOW_QUERY_LOGGING_ENABLED=true` (`SLOW_QUERY_THRESHOLD_MS=100.0`) to emit query shapes and timings to `stdout` without parameter values.
- **Error Tracking (Optional)**: Sentry issue stream when `SENTRY_DSN` is configured.
- **AI Call Telemetry**: Stored in `ai_call_metrics` and viewable/exportable at `/admin/ai-metrics` and `/admin/ai-metrics/export.csv`.

---

## 2. Incident Procedures

### Scenario A: AI Provider Outage or Quota Exhaustion
**Symptoms**
- Elevated `failure_rate_pct` on `/admin/ai-metrics` with error types `AIRateLimitError` (HTTP `429`), `AITimeoutError`, `AIServiceUnavailableError` (`500`/`503`), or `AIAuthError` (`401`/`403`).
- Resume analyses fall back to `"AI services are temporarily unavailable. Displaying basic rule-based analysis."` (`utils/basic_analysis_fallback.py`).

**Checks**
1. Inspect `/admin/ai-metrics` (`Common Error Classifications`) or filter logs by `req_id` / `AIRateLimitError` / `AIAuthError`.
2. Check active provider configuration (`LLM_PROVIDER`, `GEMINI_API_KEY` or `OPENAI_API_KEY` / `OPENAI_BASE_URL`, `GEMINI_REQUEST_TIMEOUT` default `30.0`s).
3. Verify external vendor status (Google AI / Gemini API or your configured `OPENAI_BASE_URL` endpoint).

**Actions**
1. **Verify keys/quota**: If `AIAuthError`, rotate/update `GEMINI_API_KEY` (or `LLM_API_KEY`) in environment secrets and restart/redeploy.
2. **Mitigate transient slowness**: Raise `GEMINI_REQUEST_TIMEOUT` (e.g., `45.0`) or adjust `GEMINI_RETRY_ATTEMPTS` if upstream is sluggish.
3. **Switch backup provider** (zero code changes needed via `docs/LLM_PROVIDERS.md`): Set `LLM_PROVIDER=openai_compatible`, `OPENAI_BASE_URL=...`, `OPENAI_API_KEY=...`, `OPENAI_MODEL=...` and reload.
4. **Rely on graceful degradation**: Rule-based fallback analysis (`utils/basic_analysis_fallback.py`), cached analyses (`ANALYSIS_CACHE_ENABLED=true`), mock coding tests, and application tracking continue working without AI. Post an announcement banner (Section 3) so students know AI feedback is temporarily degraded.

**Rollback**
- Restore original `LLM_PROVIDER=gemini` (and previous model/timeout env vars), redeploy/restart workers, and verify a single analysis completes with `success=1` in `/admin/ai-metrics`.

---

### Scenario B: Database Locked or Full (SQLite / PostgreSQL)
**Symptoms**
- Logs report `sqlite3.OperationalError: database is locked`, `database or disk is full`, or `DatabaseConnectionError`.
- `/healthz` returns `HTTP 503` with `database.status = "unhealthy"` or `storage.writable = false`.

**Checks**
1. Query `/healthz` and `GET /api/admin/database/integrity`.
2. Check disk space and `uploads/` / `backups/` growth:
   ```bash
   df -h
   ls -lh data/ backups/ uploads/
   ```
3. Check for stuck worker processes holding SQLite write locks (`lsof placement_agent.db` or `ps aux | grep gunicorn`), or if `DATABASE_URL` PostgreSQL is active, check active connections / pool saturation (`SELECT count(*) FROM pg_stat_activity;`).

**Actions**
1. **Free disk space**: Clean stale files in `uploads/` and prune old backups (keep at least the latest verified backup).
2. **Clear lock contention (SQLite)**: Ensure WAL mode is active (default in `db/connection.py`: `PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000`). Stop duplicate/hung Gunicorn worker processes, confirm no stale lock holders via `lsof`, and restart workers cleanly (`gunicorn --config gunicorn.conf.py wsgi:app`).
3. **Take an immediate safety backup** (if readable):
   ```bash
   curl -X POST -H "X-Admin-Key: $ADMIN_SECRET_KEY" http://localhost:5000/api/admin/database/backup
   ```
4. **Production scaling**: If concurrency locks recur under multi-worker load, migrate from local SQLite to PostgreSQL by setting `DATABASE_URL` (`docs/DEPLOYMENT_GUIDE.md`).

**Rollback**
- If a DB file was corrupted or needs restoration from backup:
  1. Validate candidate backup:
     ```bash
     curl -X POST -H "X-Admin-Key: $ADMIN_SECRET_KEY" \
       -H "Content-Type: application/json" \
       -d '{"filename":"<backup_filename>"}' \
       http://localhost:5000/api/admin/database/backups/validate
     ```
  2. Restore via `POST /api/admin/database/restore` (creates an automatic safety snapshot first) and re-check `/api/admin/database/integrity`.

---

### Scenario C: Email Delivery Failures
**Symptoms**
- Students report missing verification links, password reset emails, email-change notifications, or deadline reminders.
- Application logs contain `SMTP error transmitting email to ...` (`utils/email_service.py`).

**Checks**
1. Check environment variables: `SMTP_SERVER`, `SMTP_PORT` (default `587`), `SMTP_USER`, `SMTP_PASSWORD`, `NOTIFICATION_SENDER_EMAIL`, and `EMAIL_DELIVERY_DISABLED`.
   - Note: When `EMAIL_DELIVERY_DISABLED=true` or `SMTP_SERVER` is `localhost`/`127.0.0.1`/empty, `EmailNotificationService` intentionally logs `[SIMULATED EMAIL DISPATCH]` without sending real mail.
2. Check stdout logs for `SMTPException` (auth errors `535`, TLS handshake failures, connection timeouts `timeout=8.0`).
3. Test SMTP reachability from the app host (`nc -zv "$SMTP_SERVER" "$SMTP_PORT"`).
4. If mail is sent successfully but lands in spam or bounces due to unauthenticated sender headers, verify **SPF**, **DKIM**, and **DMARC** DNS records following the [Email Deliverability Guide](EMAIL_DELIVERABILITY.md).

**Actions**
1. Fix expired SMTP credentials or relay restrictions in environment configuration and restart/redeploy the app.
2. Temporarily silence noisy failures if an upstream SMTP relay is hard-down while keeping account workflows non-crashing (`EMAIL_DELIVERY_DISABLED=true` prevents blocking UI flows, though verification/reset emails won't send externally — clearly notify students on `/system-status` if verification emails are delayed).
3. For students blocked during an outage, verify SMTP restoration and advise them to use `/resend-verification` or `/forgot-password`.

**Rollback**
- Revert `SMTP_*` and `EMAIL_DELIVERY_DISABLED` env vars to the last known working configuration, restart workers, and test sending a verification/reset email to a test inbox.

---

### Scenario D: Suspected Account Compromise
**Symptoms**
- Reports of unauthorized profile/email changes, unusual entries in `/account/security-activity`, repeated failed login spikes or lockouts, or leaked admin key/session cookie.

**Checks**
1. Inspect `/account/security-activity` (for the affected account — IPs are truncated to `/24` or `/48` when `ANONYMIZE_IPS=true`) and check logs for unauthorized `X-Admin-Key` warnings or `email_change` notifications.
2. Determine blast radius: single student account vs administrator account vs leaked `FLASK_SECRET_KEY` / `ADMIN_SECRET_KEY`.

**Actions**
1. **Single student/admin account**:
   - Immediately revoke all active sessions and deactivate the account using `utils/admin_user_service.py`:
     - `sign_out_user_everywhere(user_id=..., admin_user=...)` (revokes all rows in `auth_sessions`)
     - `set_user_active_status(user_id=..., is_active=False, admin_user=...)` (blocks existing signed session cookies immediately via `before_request` in `routes/__init__.py`)
   - Require password reset (`/forgot-password`) and 2FA setup (`/settings/two-factor`) before reactivating (`is_active=True`).
2. **Admin-wide or secret compromise**:
   - Rotate `FLASK_SECRET_KEY` (invalidates all signed Flask session cookies immediately), `ADMIN_SECRET_KEY`, and any compromised OAuth/API secrets.
   - Enforce mandatory 2FA for all admins via `POST /api/admin/security/require-2fa` (`{"require_admin_2fa": true}`) or `REQUIRE_ADMIN_2FA=true`.
   - Disable/quarantine exposed tokens and audit recent admin actions (`announcement_audit_logs`, `feature_flag_audit_logs`, `admin_user_audit_logs`).

**Rollback**
- Once the account owner verifies identity and resets credentials/2FA, restore access cleanly with `set_user_active_status(..., is_active=True)`. Keep rotated secrets active (do not revert rotated compromised keys).

---

### Scenario E: Rollback of a Bad Release
**Symptoms**
- Spike in HTTP `500` errors, failed `/healthz`, broken core routes after deploy, or failing `utils/deployment_check.py`.

**Checks**
1. Run health checks (`/healthz`, `/api/system-status/public`, `/api/migrations/status`) and check recent deployment logs with `req_id` tracebacks.
2. Check if the bad release included database schema migrations (`db/migrations.py`) or static/route changes.

**Actions**
1. **Revert application code / deployment**:
   - **Vercel**: Promote the previous healthy deployment in the Vercel Dashboard (`Deployments` → `Instant Rollback`), or revert the offending PR commit (`git revert <commit-sha>`) and push to `main`.
   - **VM / Docker**: Re-deploy the previous release image/tag and restart Gunicorn.
2. **If a migration or data write corrupted state**:
   - Validate pre-release backup (`POST /api/admin/database/backups/validate`) and restore (`POST /api/admin/database/restore`) after rolling back code.
3. **Mitigate without full rollback (if behind a flag)**:
   - Disable the offending feature flag instantly at `/admin/feature-flags` (`POST /api/admin/feature-flags/<flag_key>`).

**Rollback Verification (Forward Check)**
- Confirm `/healthz` returns `HTTP 200`, run `python utils/deployment_check.py`, and smoke-test `/`, `/login`, and `/status`.

---

## 3. Communicating with Users

Keep student communication prompt, calm, plain-language, and free of internal secrets:

1. **In-App Banner (`/admin/announcements`)**:
   - Create an urgent `warning` banner (e.g., *"AI resume analysis is experiencing temporary delays. Application tracking, coding practice, and past reports remain available."*). Set an explicit `end_time` so it auto-expires.
2. **Public Status Page (`/system-status`)**:
   - Log an incident via `POST /api/admin/status/incident`:
     ```bash
     curl -X POST http://localhost:5000/api/admin/status/incident \
       -H "Content-Type: application/json" \
       -H "Cookie: <admin-session-cookie>" \
       -d '{"title":"AI Analysis Delay","subsystem":"ai","severity":"degraded","message":"AI scoring is delayed; basic rule-based analysis and saved dashboards remain online."}'
     ```
   - Mark resolved upon recovery via `POST /api/admin/status/incident/<incident_id>/resolve`.

---

## 4. Recording the Incident

After service is restored, record a concise post-incident note in the team's issue tracker (without pasting PII, resume text, or credentials):

```markdown
### Incident Record: YYYY-MM-DD — <Short Title>
- **Severity / Duration**: <e.g., Degraded AI analysis, 14:10–14:38 UTC (28 min)>
- **Detection**: <Alert / `/admin/ai-metrics` / user report>
- **User Impact**: <Which features were degraded and what workaround was active>
- **Root Cause**: <Concise factual summary>
- **Resolution & Rollback Steps Taken**: <Commands / config / release reverted>
- **Follow-up Actions**: <Monitoring, threshold, test, or doc improvements tracked by issue ID>
```
