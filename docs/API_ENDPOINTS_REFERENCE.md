# REST API Endpoint & JSON Schema Reference

> **Base URL (Local Development):** `http://127.0.0.1:5000`
> **Content-Type:** `application/json; charset=utf-8` (for all JSON API endpoints)
> **Scope:** Complete endpoint contracts, request/response JSON schemas, `curl` examples, error envelopes, and downloadable `.md` / `.csv` / `.json` / `.ics` export routes across all standalone Flask Blueprints in the **AI Campus Placement Agent**.

---

## 1. Standard Envelopes, Headers & Error Handling Conventions

### Request Headers
- **`Content-Type: application/json`** — Required on all `POST` and `PATCH` requests sending JSON bodies.
- **`X-CSRFToken: <token>`** — Required when global CSRF protection is active; read from `<meta name="csrf-token" content="...">` in rendered templates.
- **Session Cookie (`session`)** — Stateful CRUD modules (`study-planner`, `onboarding-roadmap`, `mock-rubric`, `eligibility-checker`) automatically assign and read a signed `user_id` session cookie (`user-<12-hex>`) to scope data per user.

### Standard Success Envelope (`HTTP 200` / `HTTP 201`)
```json
{
  "success": true
}
```

---

## 2. Placement Preparation Progress Tracker (`blueprints/placement_progress.py`)

All tracker routes enforce authenticated student ownership via the signed Flask session (`user_id`). Explicit cross-student `student_id` parameters are rejected with `HTTP 403`. Responses include `Cache-Control: private, no-store, max-age=0`. In demo mode (`is_demo_mode=True` / `user_id="demo_visitor"`), endpoints return synthetic sample data from `utils/demo_mode.py` without querying real student records.

### Endpoints

| Method | Path | Description | Auth / CSRF |
| :--- | :--- | :--- | :--- |
| `GET` | `/placement-progress` | Renders the student Placement Progress dashboard (`templates/placement_progress.html`). | Session (redirects to `/login`) |
| `GET` | `/api/v1/placement-progress/overview` | Full aggregated preparation payload across all modules (`range`, `week`, `category`, `limit`, `offset`). | Session (`401` JSON) |
| `GET` | `/api/v1/placement-progress/history` | Historical module records and activity timeline (`module=all\|resume\|interviews\|coding\|aptitude\|timeline`). | Session (`401` JSON) |
| `GET` | `/api/v1/placement-progress/weekly` | Timezone-aware 7-day activity summary (`week=last_7_days\|current_week\|previous_week`). | Session (`401` JSON) |
| `GET` | `/api/v1/placement-progress/insights` | Normalized dimension breakdown and deterministic, record-traceable insights. | Session (`401` JSON) |
| `POST` | `/api/v1/placement-progress/roadmap/sync` | Syncs dashboard `localStorage` roadmap checklist IDs (`roadmap_tasks_<analysis_id>`) into `roadmap_task_progress`. | Session + `X-CSRFToken` (disabled in demo mode) |

### Authoritative Data Sources

- **Resume Analyses:** `analyses` (`results_json.resume_analysis.ats_score`, fallback `results_json.ats_score`; private resume text and job descriptions excluded).
- **Mock Interviews:** `interviews` joined with `analyses` (plus optional `interview_answers` timestamps; unfinished sessions excluded from score averages; private transcripts excluded).
- **Coding Practice:** `coding_submissions` (`passed` used for distinct solved problems vs. submission pass rate; difficulty matched against existing catalogs, unmatched shown as `Unspecified`; source code excluded).
- **Aptitude & Reasoning:** `aptitude_attempts` (reuses `utils/aptitude_service.get_student_aptitude_summary`).
- **Preparation Roadmap:** `analyses.results_json.learning_roadmap` + `roadmap_task_progress` (migration `026_roadmap_task_progress`), plus optional `roadmap_week_checkpoints` and `student_learning_resource_progress`.
- **Activity Timeline:** Reuses `utils/readiness_timeline_service.get_placement_activity_timeline(..., ensure_table=False)` merged with synced roadmap completions.
- **Weekly Activity:** Derived directly from timestamped source records in the user's IANA timezone (`utils/user_timezone_service.py`) without adding `preparation_activity_log` rows to prevent double-counting.

### Missing-Data Semantics & Overall Readiness Formula

- `null` indicates valid assessment data is unavailable (never coerced to `0`).
- `0` indicates a valid measurement with zero recorded items or activities.
- Default weights: Resume `0.25`, Interviews `0.25`, Coding `0.30` (submission pass rate when `passed` column exists), Aptitude `0.20`.
- Weights are normalized across only the dimensions with valid scores in `[0, 100]`:
  `readiness_score = sum(score_d * (weight_d / sum(available_weights)))`.
- `has_sufficient_data` is `true` when at least 2 dimensions are available. This score is an indicative summary, not a scientifically validated probability of placement.

### Performance & Security

- Every query is parameterized and strictly filtered by `student_id`.
- History queries are bounded (`limit` clamped to `1..200`, default `50`) and avoid N+1 lookups.
- Read paths never execute `CREATE TABLE` DDL and safely degrade when optional tables or columns are absent.
- Rate limited via `utils/rate_limiter.py` (`placement_progress`: 60/min, `placement_progress_sync`: 30/min).

---

## 3. Student Value Feedback & Platform Improvement System (`blueprints/student_value_feedback.py`)

Allows authenticated students to rate activities (`up` / `down`), provide optional tailored follow-up details, report individual confusing recommendations, and manage/delete their own records. Maintainers inspect aggregate anonymous metrics, deterministic themes, and review queues under `/admin/student-feedback`.

### Endpoints

| Method | Path | Description | Auth / CSRF |
| :--- | :--- | :--- | :--- |
| `GET` | `/my-feedback` | Student feedback and report status history (`templates/my_feedback.html`). | Session (redirects to `/login`) |
| `GET` | `/admin/student-feedback` | Maintainer analytics and triage dashboard (`templates/admin_student_feedback.html`). | Admin (`_is_admin_request_authorized`, `403`) |
| `GET` | `/api/v1/feedback/meta` | Controlled taxonomies and privacy notice for UI rendering. | Public |
| `POST` | `/api/v1/feedback` | Create or upsert feedback on `(student_id, activity_type, activity_id)`. | Session + `X-CSRFToken` (30/min) |
| `GET` | `/api/v1/feedback/mine` | Paginated active feedback records owned by the signed-in student. | Session (60/min) |
| `PUT` | `/api/v1/feedback/<feedback_id>` | Update rating, optional follow-up category, or comment for an owned entry. | Session + `X-CSRFToken` (30/min) |
| `DELETE` | `/api/v1/feedback/<feedback_id>` | Soft-delete and scrub optional text/category; excludes record from analytics. | Session + `X-CSRFToken` (30/min) |
| `POST` | `/api/v1/feedback/recommendation-report` | Report a confusing recommendation using safe identifiers only. | Session + `X-CSRFToken` (20/min) |
| `GET` | `/api/v1/feedback/reports/mine` | Student's own reports (`internal_admin_note` excluded). | Session (60/min) |
| `DELETE` | `/api/v1/feedback/reports/<report_id>` | Soft-delete and scrub explanation for an owned report. | Session + `X-CSRFToken` (30/min) |
| `GET` | `/api/v1/admin/feedback/overview` | Aggregate anonymous KPIs, by-activity breakdown, daily trend, and report distributions. | Admin (`403`) |
| `GET` | `/api/v1/admin/feedback/themes` | Deterministic category and threshold-gated comment keyword themes (`days`, `min_threshold`). | Admin (`403`) |
| `GET` | `/api/v1/admin/feedback/reports` | Paginated report triage queue (no student IDs or emails). | Admin (`403`) |
| `PATCH` | `/api/v1/admin/feedback/reports/<report_id>` | Update report status (`pending`, `under_review`, `resolved`, `dismissed`) and internal note. | Admin + `X-CSRFToken` (`403`) |

### Privacy, Schema & Formula

- **Migration:** `027_student_value_feedback` in `db/migrations.py` creates `student_value_feedback` and `recommendation_issue_reports` (with `FOREIGN KEY (student_id) REFERENCES users (id) ON DELETE CASCADE`, uniqueness on `(student_id, activity_type, activity_id)`, and explicit rollback helper `rollback_027_student_value_feedback`).
- **Privacy:** Allow-list payload parsing ignores `resume_text`, `ai_prompt`, `resume_file`, `results_json`, and client-supplied `student_id`. Optional notes reuse `EMAIL_RE` / `PHONE_RE` redaction from `utils/section_feedback.py` and are capped at 500 characters. Demo mode writes return `HTTP 403`.
- **Satisfaction Formula:** `thumbs_up / (thumbs_up + thumbs_down) * 100` rounded to 1 decimal place (`null` when no active ratings exist). Soft-deleted records are excluded.
- **Themes:** Deterministic (non-AI) rule-based classification; comment-derived keyword themes enforce `min_threshold` (default `3`) before display.

### Testing

- Backend / DB / Privacy: `pytest --noconftest --no-cov tests/test_student_value_feedback.py -v`
- Frontend: `npx vitest run tests/js/unit/student_value_feedback.test.mjs`
