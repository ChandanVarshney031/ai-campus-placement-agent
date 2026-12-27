# SQLite Connection Centralization & Lifecycle Audit (#2939)

All non-test SQLite connections across `app.py`, `db/`, `routes/`, `utils/`, and `scripts/` are routed through one canonical helper — `db/connection.py:open_sqlite_connection` — and are automatically rolled back and closed on Flask request/app-context teardown even when an unhandled exception occurs mid-request.

---

## 1. Central Helper & Request Teardown Architecture

- **Single SQLite opener (`db/connection.py:open_sqlite_connection`)**:
  - The sole `sqlite3.connect(...)` call site outside `tests/`.
  - Enforces `PRAGMA foreign_keys = ON`, configurable busy timeouts, optional WAL/parent-directory setup, and tracks every opened connection in `flask.g._managed_db_connections` via `track_connection(conn)` whenever an active Flask app/request context exists (unless explicitly opted out with `track_request=False` for long-lived cached templates).
- **Higher-level helpers (`db/connection.py`)**:
  - `create_connection`, `get_db_connection`, `connect_service_db`, `get_connection`, and `transaction` all delegate to `open_sqlite_connection(...)` (and track PostgreSQL connections via `track_connection(...)` when active).
- **Flask teardown cleanup (`routes/__init__.py`)**:
  - `@app.teardown_appcontext` (`_cleanup_request_db_connections`) calls `db.connection.close_request_connections(exception=exception)` after every request and `app.app_context()` block.
  - When `exception is not None`, uncommitted transactions are rolled back before closing every connection opened during that request.

---

## 2. Replaced Direct `sqlite3.connect` Call Sites (75 Files, 93 Occurrences)

All direct `sqlite3.connect(...)` / `_sqlite3.connect(...)` calls outside `tests/` and `db/connection.py` were audited and replaced with `db.connection.open_sqlite_connection`:

| File | Direct Calls Replaced | Replacement |
| --- | --- | --- |
| `db/system.py` | 1 | `db.connection.open_sqlite_connection` |
| `scripts/deployment_preflight_check.py` | 1 | `db.connection.open_sqlite_connection` (`uri=True`) |
| `scripts/generate_data_dictionary.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/admin_support_view_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/analysis_cache.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/announcement_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/application_stage_filters.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/application_tracker.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/async_task_store.py` | 1 | `db.connection.open_sqlite_connection` (`timeout=10.0`) |
| `utils/backup_restoration.py` | 10 | `db.connection.open_sqlite_connection` (+ `try`/`finally` cleanup) |
| `utils/batch_analytics_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/bulk_applications_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/career_goals_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/coding_profile_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/coding_spaced_repetition_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/ctc_benchmarks_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/daily_prep_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/dashboard_layout_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/database.py` | 1 | `db.connection.open_sqlite_connection` (+ `try`/`finally` cleanup) |
| `utils/degree_tracks_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/demo_manager.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/document_checklist_score.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/drive_logistics_engine.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/dsa_readiness.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/eligibilty_engine.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/email_change_service.py` | 2 | `db.connection.open_sqlite_connection` |
| `utils/flashcard_engine.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/funding_mentorship_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/gd_coach.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/international_resume_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/interview_communication_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/interview_exp_store.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/job_scam_checker.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/lighthouse_ci.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/migrations.py` | 2 | `db.connection.open_sqlite_connection` |
| `utils/mock_rubric_store.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/offer_decision_notes_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/offer_safety_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/onboarding_roadmap_store.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/open_source_starter.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/peer_interview_feedback_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/peer_rubric_engine.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/ppt_notes_store.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/question_explanation_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/rate_limiter.py` | 1 | `db.connection.open_sqlite_connection` (`timeout=10.0, isolation_level=None`) |
| `utils/recruiter_contact_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/recruiter_six_second_skim.py` | 2 | `db.connection.open_sqlite_connection` |
| `utils/referral_store.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/resource_completion_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/resume_comparison_labels_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/resume_diff_engine.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/schedule_clash_engine.py` | 1 | `db.connection.open_sqlite_connection` (`uri=True`) |
| `utils/section_feedback.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/seed_data.py` | 4 | `db.connection.open_sqlite_connection` |
| `utils/skill_endorsements_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/sms_reminder_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/sql_index_engine.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/sql_practice_runner.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/sqlite_plan_auditor.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/sqlite_retention_sweeper.py` | 1 | `db.connection.open_sqlite_connection` (`timeout=10.0`) |
| `utils/sqlite_snapshot_cloner.py` | 2 | `db.connection.open_sqlite_connection` (`track_request=False` for shared template) |
| `utils/sqlite_wal_profiler.py` | 2 | `db.connection.open_sqlite_connection` |
| `utils/sqlite_write_guard.py` | 1 | `db.connection.open_sqlite_connection` (`isolation_level=None`) |
| `utils/star_story_store.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/streak_analytics.py` | 2 | `db.connection.open_sqlite_connection` (`uri=True` on read-only path) |
| `utils/streaming_export_engine.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/study_plan_engine.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/study_planner_engine.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/subject_confidence_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/timed_gd_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/tracker_email_forwarding_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/vocab_practice_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/voice_interview_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/weekly_summary_email_service.py` | 1 | `db.connection.open_sqlite_connection` |
| `utils/zap_scanner.py` | 1 | `db.connection.open_sqlite_connection` |
| `db/connection.py` *(internal)* | 3 -> 1 | Consolidated into `open_sqlite_connection` |

## 3. Regression Verification

Automated checks in `tests/test_db_connection_lifecycle_2939.py` assert that:
- Zero direct `sqlite3.connect` / `_sqlite3.connect` calls remain outside `db/connection.py:open_sqlite_connection`.
- Connections opened during a Flask request or app context are automatically rolled back and closed on unhandled exceptions during teardown.
