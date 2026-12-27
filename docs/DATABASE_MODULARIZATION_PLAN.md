# `utils/database.py` Domain Repository Migration Plan (#2777)

To safely break up `utils/database.py` without breaking existing imports across routes, blueprints, and tests:

1. **Keep `utils/database.py` as a compatibility facade**: Move domain functions into `db/<domain>.py` and re-export them from `utils/database.py` during migration.
2. **Target domain modules**:
   - `db/users.py` — authentication, sessions, preferences, account lifecycle
   - `db/analyses.py` — resume analyses, versions, scores, annotations
   - `db/interviews.py` — mock interview sessions, transcripts, STAR reviews
   - `db/tracker.py` — job applications, saved JDs, referrals, streaks
   - `db/admin.py` — announcements, moderation, audit logs, feature flags
3. **Migration rule**: Extract one domain per PR, run its targeted `pytest` suite, and update callers incrementally.
