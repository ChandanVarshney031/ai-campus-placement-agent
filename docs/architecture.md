# AI Campus Placement Agent - Architecture & System Design

This document details the software architecture, data flow, multi-agent AI execution pipelines, interview session state machine, and core database schema of the **AI Campus Placement Agent**.

---

## 1. High-Level System Architecture

The application is structured into a modular Flask multi-blueprint service interacting with specialized AI agents, local SQLite persistence with migrations, and a responsive frontend template system.

```mermaid
flowchart TD
    Client["Web Browser / Client API"] -->|HTTP / REST| BlueprintRouter["Flask App & Blueprints (routes/)"]

    subgraph Blueprints["Routing Layer (routes/)"]
        AuthBP["auth.py"]
        AnalysisBP["analysis.py"]
        InterviewBP["interview.py"]
        CodingBP["coding_practice.py"]
        TrackerBP["tracker.py"]
        JobsBP["jobs.py"]
        ReportsBP["reports.py"]
        AdminBP["admin.py"]
        ApiBP["api.py"]
        EmailPreviewBP["email_preview.py"]
    end

    BlueprintRouter --> Blueprints

    subgraph Middleware["Security & Middleware"]
        CSRF["utils/csrf.py"]
        RateLimiter["utils/rate_limiter.py"]
        AuthSession["auth_sessions & require_login"]
        PIIRedactor["utils/pii_redactor.py"]
        PromptSec["utils/prompt_security.py"]
    end

    Blueprints --> Middleware

    subgraph Agents["Multi-Agent AI Pipeline (agents/)"]
        Coordinator["CoordinatorAgent (coordinator.py)"]
        ResumeAgent["ResumeAgent (resume_agent.py)"]
        InterviewAgent["InterviewAgent (interview_agent.py)"]
        CodingAgent["CodingAgent (coding_agent.py)"]
        RolePrepAgent["RolePrepAgent (role_prep_agent.py)"]
        RoadmapAgent["RoadmapAgent (roadmap_agent.py)"]
        STARAgent["STARAgent (star_agent.py)"]
    end

    Blueprints --> Agents
    Agents -->|Structured JSON / Prompts| LLMFacade["utils/gemini.py -> utils/llm/ (Gemini, OpenAI-compatible, Fake)"]

    subgraph Storage["Persistence & Cache"]
        DB[(SQLite Database)]
        DBMigrations["db/migrations.py (authoritative schema registry)"]
        DataLayer["utils/database.py & db/ repositories (data access)"]
        AnalysisCache["utils/analysis_cache.py"]
        StaticData["data/*.json (companies, questions)"]
    end

    Blueprints --> Storage
    Agents --> Storage
```

### Registered Blueprints

`create_app()` in `routes/__init__.py` registers ten blueprints, one per feature module:

| Blueprint | Module | Responsibility |
| :--- | :--- | :--- |
| `auth` | `routes/auth.py` | Registration, login, verification and account recovery |
| `analysis` | `routes/analysis.py` | Resume upload, ATS scoring, skill gaps and dashboards |
| `interview` | `routes/interview.py` | Mock interview sessions and STAR evaluation |
| `coding_practice` | `routes/coding_practice.py` | Aptitude and coding practice, question bookmarks |
| `tracker` | `routes/tracker.py` | Application pipeline, calendar and reminders |
| `jobs` | `routes/jobs.py` | Job listings, matching and company profiles |
| `reports` | `routes/reports.py` | Report generation, export and sharing |
| `admin` | `routes/admin.py` | Admin consoles, user management, feature flags |
| `api` | `routes/api.py` | Health, status, migration and versioned JSON endpoints |
| `email_preview` | `routes/email_preview.py` | Email template preview tooling |

`routes/common.py` defines no blueprint of its own; it holds the shared helpers these modules import.

---

## 2. Request Flow: Resume Analysis to Dashboard

When a student uploads a resume (PDF, DOCX, or plain text) along with a target company and job description, the system validates the input, extracts content, executes the coordinator agent, and persists the analysis.

```mermaid
sequenceDiagram
    autonumber
    actor Student as Student / User
    participant Route as routes/analysis.py<br/>(upload_resume / analyze_async)
    participant Reader as utils/pdf_reader.py &<br/>utils/format_checker.py
    participant Redactor as utils/pii_redactor.py &<br/>utils/prompt_security.py
    participant Coordinator as agents/coordinator.py<br/>(CoordinatorAgent)
    participant Gemini as utils/gemini.py<br/>(call_gemini_with_retry)
    participant DB as utils/database.py<br/>(analyses & student_profiles)
    participant Dashboard as templates/dashboard.html

    Student->>Route: POST /upload (resume_file, company, job_description)
    Route->>Reader: Extract text & validate file format (size, extension, MIME)
    Reader-->>Route: Clean resume plain text
    Route->>Redactor: Check prompt injection & redact personal contact PII
    Redactor-->>Route: Sanitized & boundary-encapsulated text
    Route->>Coordinator: analyze(resume_text, job_desc, company_name)
    Coordinator->>Coordinator: Standardize resume sections & load data/companies.json
    Coordinator->>Gemini: Execute structured prompt (ANALYSIS_SYSTEM_INSTRUCTION)
    Gemini-->>Coordinator: Validated JSON analysis response
    Coordinator-->>Route: Structured analysis dictionary
    Route->>DB: save_analysis(analysis_id, student_id, results_dict)
    DB-->>Route: Record saved (analysis_id)
    Route-->>Student: 302 Redirect to /dashboard/<analysis_id>
    Student->>Route: GET /dashboard/<analysis_id>
    Route->>DB: get_analysis(analysis_id)
    DB-->>Route: Analysis record & metrics
    Route->>Dashboard: Render dashboard.html with scores, gaps, and roadmap
    Dashboard-->>Student: Interactive Dashboard UI
```

---

## 3. The Agent Pipeline & Specialization

The platform uses a coordinated multi-agent model governed by `CoordinatorAgent`. Each agent handles a distinct dimension of candidate evaluation:

```mermaid
flowchart LR
    Input["Candidate Resume & Job Description"] --> Coord["CoordinatorAgent<br/>(agents/coordinator.py)"]

    subgraph AgentPipeline["Agent Pipeline"]
        Coord --> ResumeAg["ResumeAgent<br/>(agents/resume_agent.py)<br/>• ATS Score<br/>• Formatting Checks<br/>• Section Completeness"]
        Coord --> RolePrepAg["RolePrepAgent<br/>(agents/role_prep_agent.py)<br/>• Skill Gap Extraction<br/>• Matched vs Missing Skills<br/>• Keyword Overlap"]
        Coord --> RoadmapAg["RoadmapAgent<br/>(agents/roadmap_agent.py)<br/>• 4-Week Study Plan<br/>• Topic Prioritization<br/>• Daily Action Items"]
        Coord --> InterviewAg["InterviewAgent<br/>(agents/interview_agent.py)<br/>• Tailored Question Bank<br/>• STAR Behavioral Prompts<br/>• Technical Deep Dives"]
        Coord --> BulletAg["BulletAgent<br/>(agents/bullet_agent.py)<br/>• Action-Verb Rewrites<br/>• Metric & Impact Boosts"]
    end

    ResumeAg --> Aggregator["Result Aggregator & Validator<br/>(agents/coordinator_schema.py)"]
    RolePrepAg --> Aggregator
    RoadmapAg --> Aggregator
    InterviewAg --> Aggregator
    BulletAg --> Aggregator

    Aggregator --> Output["Structured Assessment JSON<br/>(Persisted to analyses table)"]
```

---

## 4. Mock Interview Session Lifecycle

Mock interviews allow students to test their readiness against company-tailored questions with real-time STAR evaluation and session resumption.

```mermaid
stateDiagram-v2
    [*] --> Initialized: Start / Resume Interview (/interview/<analysis_id>)

    Initialized --> InProgress: Load Questions & Set Timer

    state InProgress {
        [*] --> Answering: Display Question & Record Audio/Text
        Answering --> CheckpointSaved: Auto-save draft (/api/interview/recovery/checkpoint)
        CheckpointSaved --> Answering: Continue Editing
        Answering --> Submitting: Submit Answer (/interview/<analysis_id>/submit)
        Submitting --> Evaluating: InterviewAgent STAR Evaluation
        Evaluating --> FeedbackDisplayed: Score, Strengths & Improvements Shown
        FeedbackDisplayed --> NextQuestion: Advance to Next Question
        NextQuestion --> Answering: More Questions Exist
    }

    InProgress --> Paused: Student pauses (/api/interview/<session_id>/pause)
    Paused --> InProgress: Student resumes (/api/interview/<session_id>/resume)

    InProgress --> Completed: All Questions Answered & Evaluated
    Completed --> Archived: Saved to interviews table
    Archived --> Exported: Download PDF Transcript (/download/interview-transcript/<id>)
    Archived --> [*]
```

---

## 5. Main Database Tables & Schema Relationships

All application state is kept in SQLite. `db/migrations.py` is the single authoritative
schema source: its `MIGRATIONS` registry creates 49 tables across 18 versioned migrations,
and each applied version is recorded in `schema_migrations`. `utils/database.py` and the
`db/` domain modules read and write those tables; they do not define schema.

### Schema Inventory

| Migration | Tables created |
| :--- | :--- |
| `001_core_schema` | analyses, batch_comparisons, cohort_benchmarks, interviews, job_applications, users |
| `002_user_auth_and_sessions` | auth_sessions, email_notification_preferences, technical_self_assessments, user_feedback |
| `003_tracker_and_events` | company_preparation_checklists, job_application_contacts, preparation_calendar_events |
| `004_coding_practice_and_interviews` | bookmarked_coding_questions, bookmarked_interview_questions, career_preferences, coding_submissions, interview_experience_helpful_votes, interview_experiences, interview_preparation_notes, student_profiles |
| `005_annotations_and_saved_jds` | analysis_annotations, recently_viewed_jobs, saved_job_descriptions |
| `006_tokens_and_streaks` | analysis_section_feedback, email_verification_tokens, password_reset_tokens, preparation_activity_log, student_streaks |
| `007_monitoring_and_practice` | ai_call_metrics, analysis_cache, aptitude_attempts, gd_practice_attempts, gemini_api_logs |
| `008_reports_and_sharing` | secure_shared_reports, shared_report_views, shared_reports |
| `009_student_profile_college` | - (adds `college` to student_profiles) |
| `010_api_retry_records` | api_retry_records |
| `011_deprecated_api_metrics` | deprecated_api_metrics |
| `012_student_profile_backlogs` | - (adds `backlogs` to student_profiles) |
| `013_feature_flags` | feature_flag_audit_logs, feature_flags |
| `014_saved_questions_score_tracking` | - (adds score tracking to bookmarked_interview_questions) |
| `015_account_lockouts` | account_lockouts, failed_login_attempts |
| `016_faculty_interventions` | faculty_interventions |
| `017_learning_resource_progress` | student_learning_resource_progress |
| `018_peer_accountability_groups` | peer_accountability_groups, peer_group_goals, peer_group_member_progress, peer_group_members |

### Core Relationships

The diagram below covers the central entities; the inventory above is the complete set.

```mermaid
erDiagram
    users ||--o{ auth_sessions : "has active sessions"
    users ||--o{ analyses : "owns resume analyses"
    users ||--o{ job_applications : "tracks job pipeline"
    users ||--o{ student_profiles : "maintains academic profile"
    users ||--o{ student_streaks : "accumulates prep streak"

    analyses ||--o| interviews : "generates mock interview"
    analyses ||--o{ analysis_annotations : "receives annotations"
    analyses ||--o{ cohort_benchmarks : "benchmarks peer score"

    users {
        string id PK
        string name
        string email UK
        string password_hash
        integer is_active
        string role
        integer is_verified
        timestamp created_at
    }

    auth_sessions {
        string id PK
        string user_id FK
        string token_hash UK
        string client_label
        real created_at
        real last_seen_at
        real revoked_at
    }

    analyses {
        string id PK
        string student_id FK
        string resume_filename
        string company_name
        string target_role
        integer version_number
        text results
        timestamp created_at
    }

    interviews {
        string id PK
        string analysis_id FK
        text questions_json
        text user_answers
        text evaluations
        integer completed
        timestamp created_at
    }

    job_applications {
        string id PK
        string student_id FK
        string company_name
        string role_title
        string status
        string application_date
        text notes
    }

    student_profiles {
        string student_id PK
        string full_name
        real cgpa
        integer backlogs
        string branch
        string college
        string target_role
        string target_company
    }

    admin_user_audit_logs {
        string id PK
        string admin_id
        string action
        string target_user_id
        string target_email
        text details
        string ip_address
        timestamp created_at
    }

    feature_flags {
        string key PK
        string description
        integer is_enabled
        integer rollout_percentage
        timestamp updated_at
    }
```

---

## 6. Directory Structure & Key Modules

| Path | Primary Responsibility |
| :--- | :--- |
| `app.py` | Server entrypoint: builds the WSGI `app` from `create_app()` and registers development commands. The factory itself lives in `routes/__init__.py`. |
| `routes/` | One Flask Blueprint per feature: `auth.py`, `analysis.py`, `interview.py`, `coding_practice.py`, `tracker.py`, `jobs.py`, `reports.py`, `admin.py`, `api.py`, `email_preview.py`, plus `common.py` shared helpers and the `create_app()` factory in `__init__.py`. |
| `agents/` | Multi-agent AI core: `coordinator.py`, `resume_agent.py`, `interview_agent.py`, `coding_agent.py`, `roadmap_agent.py`. |
| `utils/` | Shared utilities: `gemini.py`, `database.py`, `feature_flags.py`, `pii_redactor.py`, `csrf.py`, `rate_limiter.py`. |
| `db/` | Authoritative schema registry (`migrations.py`) and shared `connection.py`, plus domain repositories: `users`, `analyses`, `interviews`, `tracker`, `coding_practice`, `reports`, `streaks`, `cohorts`, `system`. |
| `data/` | Static reference datasets: `companies.json`, `interview_questions.json`, `role_templates.json`, `schemas/`. |
| `templates/` | Jinja2 templates: `dashboard.html`, `interview.html`, `admin_users.html`, `admin_feature_flags.html`, `placement_progress.html`. |
| `static/` | Frontend assets: CSS, modular JavaScript (`static/js/modules/`), and icons. |
| `tests/` | Pytest automated test suites covering all routes, agents, schemas, and security controls. |

---

## 7. Placement Preparation Progress Tracker Architecture

The Placement Progress Tracker (`blueprints/placement_progress.py` + `utils/placement_progress_service.py`) is a read-only aggregation layer over existing student-scoped tables (`analyses`, `interviews`, `interview_answers`, `coding_submissions`, `aptitude_attempts`, `gd_practice_attempts`, `student_streaks`, and optional `roadmap_week_checkpoints` / `student_learning_resource_progress`).

- **Cross-Device Roadmap Sync:** Migration `026_roadmap_task_progress` adds `roadmap_task_progress` (registered in `db/migrations.py` and cascaded in `db/users.py`) to persist existing `localStorage` checkbox state (`roadmap_tasks_<analysis_id>`) via `POST /api/v1/placement-progress/roadmap/sync` while keeping browser-local storage backward-compatible.
- **Reused Services:** `utils/aptitude_service.py`, `utils/readiness_timeline_service.py` (invoked with `ensure_table=False`), `utils/user_timezone_service.py`, `utils/utc_datetime.py`, `utils/demo_mode.py`, and `utils/api_error_schema.py`.
- **Frontend:** `templates/placement_progress.html`, `static/css/placement_progress.css`, and `static/js/modules/placement-progress.js` reuse Chart.js 4.6.1 (SRI-pinned) and the Okabe-Ito colorblind-safe palette (`static/js/modules/chart_palette.js`).

---

## 8. Student Value Feedback & Platform Improvement Architecture

The Student Value Feedback system (`blueprints/student_value_feedback.py` + `utils/student_value_feedback_service.py`) complements (without replacing) existing specialized feedback modules (`utils/analysis_feedback_service.py`, `utils/section_feedback.py`, `blueprints/post_drive_feedback.py`, and `blueprints/rejection_feedback.py`).

- **Schema:** Migration `027_student_value_feedback` (`db/migrations.py`) adds `student_value_feedback` and `recommendation_issue_reports` with `users(id)` `ON DELETE CASCADE` foreign keys, SQLite/PostgreSQL compatible types, soft deletion (`deleted_at` + text scrubbing), and targeted indexes.
- **Reused Utilities:** `db.connection.create_connection`, `db.connection.is_integrity_error`, `utils.section_feedback` (`EMAIL_RE`, `PHONE_RE`), `utils.api_error_schema`, `utils.rate_limiter`, `utils.demo_mode`, `utils.utc_datetime`, `routes.admin._is_admin_request_authorized`, and `static/js/modules/chart_palette.js`.
- **UI Components:** `templates/components/feedback_widget.html`, `templates/components/feedback_report_modal.html`, `templates/my_feedback.html`, `templates/admin_student_feedback.html`, `static/css/student_value_feedback.css`, and ES modules `student_value_feedback.js`, `my_feedback.js`, `admin_student_feedback.js`.
