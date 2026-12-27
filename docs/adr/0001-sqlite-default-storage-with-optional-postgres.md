# ADR-0001: Local-First SQLite Storage (`WAL`, Foreign Keys) with Optional PostgreSQL Backend

- **Status:** Accepted
- **Date:** 2026-12-24
- **Area:** Storage & Persistence
- **Deciders / Issue:** Core Maintainers (#786, #927, #1492, #2063)

---

## Context

Student contributors and campus drives frequently run the AI Campus Placement Agent locally on laptops without managed database infrastructure, while production deployments require multi-worker concurrency and durable storage. Relying solely on an external database server raises onboarding friction; conversely, naive `sqlite3` usage suffers from `database is locked` errors under concurrent requests and silently ignores foreign-key integrity unless enabled per connection.

## Decision

We adopt **SQLite as the zero-setup default database** with an **optional PostgreSQL backend** routed through a centralized connection manager (`db/connection.py` and `utils/persistent_db.py`):

1. **Per-Connection Pragmas:** Every SQLite connection runs `PRAGMA busy_timeout` (default `10000` ms), `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=NORMAL`, and `PRAGMA foreign_keys = ON`.
2. **Schema Migrations:** Versioned schema evolution lives exclusively in `db/migrations.py` (`run_database_migrations`), verified against SQL upgrade snapshots in CI (`tests/test_migration_upgrade_snapshots.py`).
3. **Optional Persistent PostgreSQL:** When `DATABASE_URL` or `POSTGRES_URL` is configured, `db/connection.py` switches seamlessly to PostgreSQL (while surfacing clear Ephemeral Preview banners on serverless hosts when running without persistent storage).

## Alternatives Considered

- **PostgreSQL-Only Deployment:** Rejected because requiring Docker or a running Postgres daemon for local development would sharply reduce student contributor onboarding.
- **ORM Rewrite (SQLAlchemy Models Everywhere):** Rejected to minimize heavy startup imports (`STARTUP_PERFORMANCE.md`) and preserve straightforward parameterized SQL auditing.

## Consequences

### Positive
- Zero-config local setup (`python app.py` and automated tests run without external DB servers).
- WAL mode + `busy_timeout` + `PRAGMA foreign_keys = ON` prevent write-lock failures and orphaned child rows (`docs/sqlite-foreign-keys-audit.md`).
- Production deployments can scale onto managed PostgreSQL via environment configuration (`DATABASE_URL`).

### Negative / Trade-offs
- Code adding new tables must enforce `PRAGMA foreign_keys = ON` and remain compatible with SQLite SQL syntax (or branch safely via `is_postgres_connection`).
- Serverless platforms (such as Vercel previews) treat local SQLite files in `/tmp` as ephemeral (`docs/SERVERLESS.md`).

## References

- `db/connection.py`, `utils/persistent_db.py`, `db/migrations.py`
- `docs/sqlite-foreign-keys-audit.md`, `docs/POSTGRES_CONNECTION_LIMITS.md`, `docs/SERVERLESS.md`
