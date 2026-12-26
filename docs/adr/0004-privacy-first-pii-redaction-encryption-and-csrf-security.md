# ADR-0004: Privacy-First PII Redaction, Resume Encryption, CSRF, SSRF & SQL Sandbox Controls

- **Status:** Accepted
- **Date:** 2026-12-24
- **Area:** Security & Student Privacy
- **Deciders / Issue:** Core Maintainers (#300, #493, #562, #922, #2071, #2317)

---

## Context

The application handles personally identifiable student data (resumes, contact details, scores, private interview notes), fetches user-provided URLs, executes practice SQL labs, and integrates external monitoring/AI APIs. A single flaw could expose student PII to logs/AI providers, enable CSRF or XSS attacks, allow SSRF against internal metadata services, or permit SQL injection/archive bombs on uploads.

## Decision

We enforce defense-in-depth across data flow, transport, storage, and interactive sandboxes (`docs/SECURITY_AND_SANDBOX_MODEL.md`):

1. **AI & Observability Privacy:** Optional PII redaction strips emails, phones, and addresses before AI calls; logging filters mask API keys, emails, and query strings (`#2317`); Sentry error scrubbing removes request bodies, cookies, and student context (`#562`).
2. **Encryption at Rest & Hardened Sessions:** Stored resume text is encrypted via `utils/resume_crypto.py` (`#922`); per-session CSRF tokens (`utils/csrf.py`) protect all mutating requests; cookies set `HttpOnly=True`, `SameSite=Lax`, and production `Secure=True`; production startup fails closed if `FLASK_SECRET_KEY` is weak/missing or `DEBUG` is requested.
3. **Upload, SSRF & SQL Sandboxing:** Uploads validate magic byte signatures and DOCX ZIP-bomb thresholds (`utils/docx_archive_guard.py`); URL extractors reject non-global DNS IPs and pin sockets across redirects (`utils/job_url_extractor.py`); interactive SQL labs run strictly inside ephemeral `:memory:` SQLite instances guarded by lexical allowlists, `PRAGMA query_only = ON`, `set_authorizer`, and CPU step limits.
4. **Strict Per-Student Ownership:** All private student tables enforce server-side `student_id` filtering on every `SELECT`, `UPDATE`, `DELETE`, and data export query (`utils/student_data_exporter.py`).

## Alternatives Considered

- **Sending Raw Unredacted Text & Relying Only on Reverse-Proxy Controls:** Rejected because PII leaks in application logs or downstream AI payloads cannot be undone once transmitted.

## Consequences

### Positive
- Strong protection against credential leakage, CSRF, SSRF, ZIP bombs, IDOR, and SQL sandbox escapes, audited continuously via CI Bandit/Gitleaks/OWASP ZAP checks.

### Negative / Trade-offs
- Contributors adding new routes must pass `<meta name="csrf-token">` / `X-CSRFToken` on mutations, use allowlisted SQL helpers, and scope new tables strictly to `student_id`.

## References

- `docs/SECURITY_AND_SANDBOX_MODEL.md`, `docs/STATIC_SECURITY_ANALYSIS.md`, `docs/ZAP_SECURITY_SCAN.md`
- `utils/csrf.py`, `utils/resume_crypto.py`, `utils/docx_archive_guard.py`, `utils/job_url_extractor.py`
