# Safe Guide for Rotating Deployment Secrets

This guide explains how administrators can safely rotate application and third-party provider secrets (such as `FLASK_SECRET_KEY`, `GEMINI_API_KEY`, `DATABASE_URL` credentials, and SMTP passwords) without exposing old or new values in logs, commits, or documentation (#1294).

## 1. Secrets Inventory & Where to Update Them

| Secret | Purpose | Where to Update |
|---|---|---|
| `FLASK_SECRET_KEY` | Session cookie signing & CSRF protection | Hosting provider environment variables (Vercel / Render / `.env` locally) |
| `GEMINI_API_KEY` | Google Gemini AI API authentication | Google AI Studio + hosting provider environment variables |
| `DATABASE_URL` | PostgreSQL / SQLite connection string | Managed DB provider + hosting provider environment variables |
| `SMTP_PASSWORD` | Outbound email notifications | Email provider dashboard + hosting provider environment variables |
| `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` | Web Push VAPID JWT signing & browser subscription binding | Hosting provider environment variables — see [VAPID Key Rotation Guide](./VAPID_KEY_ROTATION.md) |

> **Never** paste real secret values into git commits, pull requests, issue comments, or application logs.

## 2. Standard Rotation Procedure

1. **Generate a new secret** using a cryptographically secure generator (e.g., `python -c "import secrets; print(secrets.token_hex(32))"`).
2. **Update the hosting environment** (Vercel Project Settings -> Environment Variables, or `.env` for local development).
3. **Redeploy / restart** the application so all running instances pick up the new value.
4. **Verify health** by checking `/health` and running a non-sensitive provider connectivity check.
5. **Revoke the old key** in the provider dashboard once the new deployment is verified.

## 3. Incident Response: If an Old Key May Have Been Exposed

1. **Revoke immediately**: Disable or delete the exposed key in the provider dashboard first—do not wait for a planned maintenance window.
2. **Issue a replacement**: Generate a new key, update environment variables, and redeploy.
3. **Invalidate sessions**: Rotating `FLASK_SECRET_KEY` automatically invalidates existing signed session cookies, forcing re-authentication.
4. **Audit access logs**: Review provider usage dashboards and administrator setting change logs for unexpected activity.
5. **Scrub git history if committed**: If a secret was committed to git, rotate it immediately and rewrite history if needed before force-pushing.
