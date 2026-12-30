"""
Schema Migrations Runner (db/migrations.py)
===========================================
Defines the versioned schema migration registry and runner. Ensures all table
definitions, alterations, and indexes are documented in one authoritative place.
"""

import logging
import re
import sqlite3
from typing import Any, Callable, List, NamedTuple, Optional

from db.connection import get_connection, get_table_columns, is_postgres_connection, transaction

logger = logging.getLogger(__name__)


class MigrationError(RuntimeError):
    """Raised when a database migration fails and has been rolled back."""


class Migration(NamedTuple):
    version: str
    description: str
    action: Callable[[sqlite3.Cursor], None]


def _migration_001_core_schema(cursor: sqlite3.Cursor) -> None:
    """Core analysis, interviews, users, applications, cohort tables."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS analyses (
            id TEXT PRIMARY KEY,
            resume_filename TEXT NOT NULL,
            company_name TEXT NOT NULL,
            job_description TEXT,
            results_json TEXT NOT NULL,
            student_id TEXT DEFAULT 'default_student',
            version_number INTEGER DEFAULT 1,
            target_role TEXT DEFAULT 'Software Engineer',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS interviews (
            id TEXT PRIMARY KEY,
            analysis_id TEXT NOT NULL,
            current_question_index INTEGER NOT NULL DEFAULT 0,
            questions_json TEXT NOT NULL,
            answers_json TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 0,
            interviewer_style TEXT NOT NULL DEFAULT 'friendly',
            FOREIGN KEY (analysis_id) REFERENCES analyses (id) ON DELETE CASCADE
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS interview_answers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            analysis_id TEXT NOT NULL DEFAULT '',
            question_index INTEGER NOT NULL,
            question_text TEXT NOT NULL DEFAULT '',
            question_type TEXT NOT NULL DEFAULT 'Technical',
            answer_text TEXT NOT NULL DEFAULT '',
            score REAL NOT NULL DEFAULT 0.0,
            technical_accuracy REAL,
            communication_score REAL,
            confidence_score REAL,
            verbal_clarity_score REAL,
            evaluation_json TEXT NOT NULL DEFAULT '{}',
            attempt_number INTEGER NOT NULL DEFAULT 1,
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(session_id, question_index),
            FOREIGN KEY (session_id) REFERENCES interviews (id) ON DELETE CASCADE
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS batch_comparisons (
            id TEXT PRIMARY KEY,
            student_id TEXT DEFAULT 'default_student',
            resume_filename TEXT NOT NULL,
            companies_json TEXT NOT NULL,
            results_json TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS job_applications (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL DEFAULT 'default_student',
            company_name TEXT NOT NULL,
            role_title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Applied',
            application_date TEXT NOT NULL,
            job_url TEXT,
            job_description TEXT,
            notes TEXT,
            location TEXT DEFAULT 'Remote',
            job_type TEXT DEFAULT 'Full-Time',
            experience_level TEXT DEFAULT 'Entry-Level',
            deadline_date TEXT,
            resume_analysis_id TEXT,
            resume_filename TEXT,
            resume_version INTEGER,
            job_description_snapshot TEXT,
            tags TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL COLLATE NOCASE UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            leaderboard_opt_in INTEGER NOT NULL DEFAULT 1,
            is_verified INTEGER DEFAULT 0,
            verification_token TEXT,
            token_created_at TIMESTAMP,
            two_factor_enabled INTEGER NOT NULL DEFAULT 0,
            two_factor_secret TEXT,
            two_factor_backup_codes TEXT
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS cohort_benchmarks (
            id TEXT PRIMARY KEY,
            analysis_id TEXT,
            student_handle TEXT NOT NULL,
            department TEXT NOT NULL DEFAULT 'Computer Science',
            grad_year INTEGER NOT NULL DEFAULT 2026,
            ats_score INTEGER NOT NULL DEFAULT 70,
            job_match_score INTEGER NOT NULL DEFAULT 65,
            overall_score REAL NOT NULL DEFAULT 67.5,
            target_company TEXT NOT NULL DEFAULT 'General',
            skills_count INTEGER NOT NULL DEFAULT 0,
            tier TEXT NOT NULL DEFAULT 'Silver',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    # Core Indexes
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_analyses_created_at ON analyses (created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_analyses_student_version ON analyses (student_id, version_number ASC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_analyses_student_created ON analyses (student_id, created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_analyses_student_company ON analyses (student_id, company_name, created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_interviews_analysis_id ON interviews (analysis_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_interviews_analysis_completed ON interviews (analysis_id, completed)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_batch_comparisons_created ON batch_comparisons (created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_job_applications_student ON job_applications (student_id, created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_job_apps_student_status ON job_applications (student_id, status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_job_apps_student_appdate ON job_applications (student_id, application_date DESC, created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_job_apps_company ON job_applications (student_id, company_name)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_job_apps_resume_analysis ON job_applications (resume_analysis_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_cohort_overall ON cohort_benchmarks (overall_score DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_cohort_dept_year ON cohort_benchmarks (department, grad_year)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_cohort_analysis_id ON cohort_benchmarks (analysis_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_cohort_dept_score ON cohort_benchmarks (department, overall_score DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_created_at ON users (created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_email ON users (email)")


def _migration_002_user_auth_and_sessions(cursor: sqlite3.Cursor) -> None:
    """User sessions, notification preferences, feedback, and assessments."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS auth_sessions (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            client_label TEXT NOT NULL DEFAULT 'Web browser',
            created_at REAL NOT NULL,
            last_seen_at REAL NOT NULL,
            revoked_at REAL
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_auth_sessions_user ON auth_sessions (user_id, last_seen_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_auth_sessions_active ON auth_sessions (user_id, revoked_at, last_seen_at DESC)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS email_notification_preferences (
            student_id TEXT PRIMARY KEY,
            email TEXT,
            output_language TEXT NOT NULL DEFAULT 'en',
            email_enabled INTEGER NOT NULL DEFAULT 1,
            notify_welcome INTEGER NOT NULL DEFAULT 1,
            notify_application_created INTEGER NOT NULL DEFAULT 1,
            notify_status_change INTEGER NOT NULL DEFAULT 1,
            notify_interview_reminder INTEGER NOT NULL DEFAULT 1,
            notify_deadline_reminder INTEGER NOT NULL DEFAULT 1,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_feedback (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            rating INTEGER NOT NULL CHECK(rating >= 1 AND rating <= 5),
            category TEXT NOT NULL,
            comment TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_feedback_student ON user_feedback (student_id, created_at DESC)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS technical_self_assessments (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            skill_name TEXT NOT NULL,
            category TEXT NOT NULL,
            proficiency_level TEXT NOT NULL,
            years_experience REAL DEFAULT 0,
            notes TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(student_id, skill_name)
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_tech_assessments_student ON technical_self_assessments (student_id, category)")


def _migration_003_tracker_and_events(cursor: sqlite3.Cursor) -> None:
    """Preparation calendar, checklists, contacts, and column alterations (#477)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS preparation_calendar_events (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL DEFAULT 'default_student',
            title TEXT NOT NULL,
            event_type TEXT NOT NULL DEFAULT 'preparation',
            event_date TEXT NOT NULL,
            event_time TEXT,
            company_name TEXT,
            description TEXT,
            priority TEXT NOT NULL DEFAULT 'Medium',
            completed INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_calendar_student_date ON preparation_calendar_events (student_id, event_date ASC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_calendar_student_completed ON preparation_calendar_events (student_id, completed, event_date ASC)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS company_preparation_checklists (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL DEFAULT 'default_student',
            company_name TEXT NOT NULL,
            checklist_json TEXT NOT NULL,
            completion_percentage REAL NOT NULL DEFAULT 0.0,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_checklist_student_comp ON company_preparation_checklists (student_id, company_name)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS job_application_contacts (
            id TEXT PRIMARY KEY,
            application_id TEXT NOT NULL,
            student_id TEXT NOT NULL,
            name TEXT NOT NULL,
            role TEXT,
            email TEXT,
            phone TEXT,
            linkedin_url TEXT,
            notes TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (application_id) REFERENCES job_applications(id) ON DELETE CASCADE
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_job_app_contacts_app ON job_application_contacts (application_id, student_id)")

    # Ensure deadline_date (#477) and metadata columns are verified in job_applications
    from utils.sql_safety import build_alter_add_column_sql

    app_cols = set(get_table_columns(cursor, "job_applications"))
    migration_003_cols = (
        ("location", "TEXT DEFAULT 'Remote'"),
        ("job_type", "TEXT DEFAULT 'Full-Time'"),
        ("experience_level", "TEXT DEFAULT 'Entry-Level'"),
        ("deadline_date", "TEXT"),
        ("resume_analysis_id", "TEXT"),
        ("resume_filename", "TEXT"),
        ("resume_version", "INTEGER"),
        ("job_description_snapshot", "TEXT"),
        ("tags", "TEXT DEFAULT ''"),
    )
    allowed_names = {c[0] for c in migration_003_cols}
    for col_name, col_def in migration_003_cols:
        if col_name not in app_cols:
            cursor.execute(
                build_alter_add_column_sql(
                    "job_applications",
                    col_name,
                    col_def,
                    table_allowlist={"job_applications"},
                    column_allowlist=allowed_names,
                )
            )


def _migration_004_coding_practice_and_interviews(cursor: sqlite3.Cursor) -> None:
    """Coding submissions, student profiles, bookmarks, experiences, prep notes."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS coding_submissions (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL DEFAULT 'default_student',
            analysis_id TEXT,
            question_title TEXT NOT NULL,
            company_name TEXT NOT NULL DEFAULT 'General',
            language TEXT NOT NULL DEFAULT 'python',
            code TEXT NOT NULL,
            passed INTEGER NOT NULL DEFAULT 0,
            score INTEGER NOT NULL DEFAULT 0,
            tests_passed INTEGER NOT NULL DEFAULT 0,
            total_tests INTEGER NOT NULL DEFAULT 0,
            test_results_json TEXT,
            complexity_analysis TEXT,
            feedback TEXT,
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_coding_subs_student ON coding_submissions (student_id, submitted_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_coding_subs_analysis ON coding_submissions (analysis_id)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_profiles (
            student_id TEXT PRIMARY KEY,
            full_name TEXT,
            email TEXT,
            phone TEXT,
            department TEXT,
            grad_year INTEGER,
            cgpa REAL,
            backlogs INTEGER DEFAULT 0,
            target_role TEXT,
            target_company TEXT,
            skills_json TEXT,
            linkedin_url TEXT,
            github_url TEXT,
            has_resume_uploaded INTEGER DEFAULT 0,
            college TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS career_preferences (
            student_id TEXT PRIMARY KEY,
            target_roles TEXT,
            target_companies TEXT,
            preferred_locations TEXT,
            preferred_work_modes TEXT,
            preferred_role_types TEXT,
            expected_salary_min REAL DEFAULT 0,
            preferred_industries TEXT,
            primary_skills TEXT,
            notes TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS bookmarked_coding_questions (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL DEFAULT 'default_student',
            problem_id TEXT NOT NULL,
            problem_data TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(student_id, problem_id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS bookmarked_interview_questions (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL DEFAULT 'default_student',
            question_id TEXT NOT NULL,
            question_text TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Technical',
            company_name TEXT NOT NULL DEFAULT 'General',
            notes TEXT DEFAULT '',
            metadata_json TEXT DEFAULT '{}',
            is_practiced INTEGER NOT NULL DEFAULT 0,
            last_practiced_at TIMESTAMP,
            practice_answer TEXT DEFAULT '',
            practice_evaluation_json TEXT DEFAULT '{}',
            last_score REAL,
            good_score_count INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(student_id, question_id)
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_interview_bookmarks_student ON bookmarked_interview_questions (student_id, category, created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_interview_bookmarks_practiced ON bookmarked_interview_questions (student_id, is_practiced, created_at DESC)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS interview_experiences (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            candidate_name TEXT NOT NULL DEFAULT 'Anonymous Candidate',
            company_name TEXT NOT NULL,
            role_title TEXT NOT NULL,
            interview_date TEXT NOT NULL,
            rounds_json TEXT NOT NULL,
            overall_verdict TEXT NOT NULL DEFAULT 'Offer',
            difficulty_level TEXT NOT NULL DEFAULT 'Medium',
            tips_and_preparation TEXT,
            helpful_count INTEGER NOT NULL DEFAULT 0,
            reported_flag INTEGER NOT NULL DEFAULT 0,
            report_reason TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_experiences_company ON interview_experiences (company_name, interview_date DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_experiences_reported_date ON interview_experiences (reported_flag, interview_date DESC, created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_experiences_student ON interview_experiences (student_id, created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_experiences_helpful ON interview_experiences (helpful_count DESC, interview_date DESC)")

    exp_col_names = set(get_table_columns(cursor, "interview_experiences"))
    if "helpful_count" not in exp_col_names:
        cursor.execute("ALTER TABLE interview_experiences ADD COLUMN helpful_count INTEGER NOT NULL DEFAULT 0")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS interview_experience_helpful_votes (
            id TEXT PRIMARY KEY,
            experience_id TEXT NOT NULL,
            student_id TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(experience_id, student_id)
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_helpful_votes_exp ON interview_experience_helpful_votes (experience_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_helpful_votes_student ON interview_experience_helpful_votes (student_id)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS interview_preparation_notes (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL DEFAULT 'default_student',
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Technical',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_prep_notes_student_created ON interview_preparation_notes (student_id, created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_prep_notes_student_category ON interview_preparation_notes (student_id, category)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_prep_notes_student_updated ON interview_preparation_notes (student_id, updated_at DESC, created_at DESC)")


def _migration_005_annotations_and_saved_jds(cursor: sqlite3.Cursor) -> None:
    """Annotations, saved job descriptions, recently viewed jobs."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS analysis_annotations (
            id TEXT PRIMARY KEY,
            analysis_id TEXT NOT NULL,
            student_id TEXT NOT NULL,
            annotation_type TEXT NOT NULL DEFAULT 'note',
            section TEXT NOT NULL DEFAULT 'General',
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            CHECK(annotation_type IN ('note', 'highlight'))
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_analysis_annotations_owner ON analysis_annotations (student_id, analysis_id, updated_at DESC)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS saved_job_descriptions (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            company_name TEXT NOT NULL,
            role_title TEXT NOT NULL,
            source TEXT NOT NULL,
            description TEXT NOT NULL,
            notes TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_saved_jd_student_updated ON saved_job_descriptions (student_id, updated_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_saved_jd_student_company ON saved_job_descriptions (student_id, company_name)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS recently_viewed_jobs (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            job_id TEXT NOT NULL,
            job_title TEXT DEFAULT '',
            company TEXT DEFAULT '',
            company_name TEXT DEFAULT '',
            role_title TEXT DEFAULT '',
            location TEXT,
            salary TEXT,
            salary_range TEXT,
            apply_url TEXT,
            experience_level TEXT,
            match_score INTEGER DEFAULT 0,
            source_url TEXT,
            viewed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(student_id, job_id)
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_viewed_jobs_student ON recently_viewed_jobs (student_id, viewed_at DESC)")


def _migration_006_tokens_and_streaks(cursor: sqlite3.Cursor) -> None:
    """Auth tokens, activity log, student streaks, section feedback."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS email_verification_tokens (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            expires_at INTEGER NOT NULL,
            used_at INTEGER DEFAULT NULL,
            created_at INTEGER NOT NULL
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_email_verif_tokens ON email_verification_tokens (token_hash)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS password_reset_tokens (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            expires_at INTEGER NOT NULL,
            used_at INTEGER DEFAULT NULL,
            created_at INTEGER NOT NULL
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_pwd_reset_tokens ON password_reset_tokens (token_hash)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS preparation_activity_log (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            activity_date TEXT NOT NULL,
            activity_type TEXT NOT NULL,
            metadata_json TEXT DEFAULT '{}',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(student_id, activity_date, activity_type)
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_prep_act_student_date ON preparation_activity_log (student_id, activity_date)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_prep_act_student_date_desc ON preparation_activity_log (student_id, activity_date DESC, created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_prep_act_student_created ON preparation_activity_log (student_id, created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_prep_act_activity_type ON preparation_activity_log (student_id, activity_type)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_streaks (
            student_id TEXT PRIMARY KEY,
            current_streak INTEGER NOT NULL DEFAULT 0,
            longest_streak INTEGER NOT NULL DEFAULT 0,
            last_activity_date TEXT,
            total_active_days INTEGER NOT NULL DEFAULT 0,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS analysis_section_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            analysis_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            section TEXT NOT NULL,
            rating TEXT NOT NULL,
            comment TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(analysis_id, user_id, section)
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_section_feedback_analysis ON analysis_section_feedback (analysis_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_section_feedback_section ON analysis_section_feedback (section)")


def _migration_007_monitoring_and_practice(cursor: sqlite3.Cursor) -> None:
    """Analysis cache, aptitude, gd attempts, gemini logs, telemetry."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS analysis_cache (
            input_hash TEXT NOT NULL,
            student_id TEXT NOT NULL DEFAULT 'default_student',
            analysis_id TEXT NOT NULL,
            created_at REAL NOT NULL,
            expires_at REAL NOT NULL,
            PRIMARY KEY (input_hash, student_id),
            FOREIGN KEY (analysis_id) REFERENCES analyses (id) ON DELETE CASCADE
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_analysis_cache_hash ON analysis_cache(input_hash)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_analysis_cache_expires ON analysis_cache(expires_at)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS aptitude_attempts (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            test_category TEXT NOT NULL,
            total_questions INTEGER NOT NULL,
            correct_count INTEGER NOT NULL,
            score_percentage REAL NOT NULL,
            time_taken_seconds INTEGER NOT NULL,
            time_limit_seconds INTEGER NOT NULL,
            timed_out INTEGER NOT NULL DEFAULT 0,
            topic_accuracy_json TEXT NOT NULL,
            weak_topics_json TEXT NOT NULL,
            results_json TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_aptitude_student ON aptitude_attempts (student_id, created_at DESC)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS gd_practice_attempts (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            topic_id TEXT,
            topic_title TEXT NOT NULL,
            category TEXT NOT NULL,
            contribution_type TEXT NOT NULL,
            contribution_text TEXT NOT NULL,
            word_count INTEGER DEFAULT 0,
            overall_score INTEGER DEFAULT 0,
            content_score INTEGER DEFAULT 0,
            structure_score INTEGER DEFAULT 0,
            balance_score INTEGER DEFAULT 0,
            clarity_score INTEGER DEFAULT 0,
            stronger_opening TEXT,
            missed_counterpoint TEXT,
            feedback_json TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_gd_attempts_student ON gd_practice_attempts (student_id, created_at DESC)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS gemini_api_logs (
            id TEXT PRIMARY KEY,
            endpoint TEXT NOT NULL,
            model_name TEXT NOT NULL,
            prompt_tokens INTEGER DEFAULT 0,
            candidate_tokens INTEGER DEFAULT 0,
            total_tokens INTEGER DEFAULT 0,
            estimated_cost_usd REAL DEFAULT 0.0,
            latency_ms INTEGER DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'success',
            error_message TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_gemini_api_logs_created ON gemini_api_logs (created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_gemini_api_logs_status ON gemini_api_logs (status)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ai_call_metrics (
            id TEXT PRIMARY KEY,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            feature TEXT NOT NULL DEFAULT 'analysis',
            model TEXT NOT NULL,
            latency_ms REAL NOT NULL DEFAULT 0.0,
            token_count INTEGER DEFAULT 0,
            prompt_tokens INTEGER DEFAULT 0,
            candidate_tokens INTEGER DEFAULT 0,
            success INTEGER NOT NULL DEFAULT 1,
            error_type TEXT
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ai_metrics_timestamp ON ai_call_metrics (timestamp DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ai_metrics_feature ON ai_call_metrics (feature)")


def _migration_008_reports_and_sharing(cursor: sqlite3.Cursor) -> None:
    """Mentor sharing links, report view counts, and audit logs."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS shared_reports (
            id TEXT PRIMARY KEY,
            analysis_id TEXT NOT NULL,
            student_id TEXT NOT NULL DEFAULT 'default_student',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMP NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            access_code TEXT,
            FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE CASCADE
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_shared_reports_analysis ON shared_reports (analysis_id, is_active)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_shared_reports_student ON shared_reports (student_id, created_at DESC)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS shared_report_views (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            share_id TEXT NOT NULL,
            viewed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            viewer_ip TEXT,
            user_agent TEXT,
            FOREIGN KEY (share_id) REFERENCES shared_reports(id) ON DELETE CASCADE
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_shared_report_views_share ON shared_report_views (share_id, viewed_at DESC)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS secure_shared_reports (
            id TEXT PRIMARY KEY,
            token TEXT UNIQUE NOT NULL,
            analysis_id TEXT NOT NULL,
            student_id TEXT NOT NULL,
            is_active INTEGER DEFAULT 1,
            view_count INTEGER DEFAULT 0,
            expires_at TIMESTAMP NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            revoked_at TIMESTAMP,
            last_viewed_at TIMESTAMP,
            FOREIGN KEY (analysis_id) REFERENCES analyses(id) ON DELETE CASCADE
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_secure_shared_reports_token ON secure_shared_reports (token)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_secure_shared_reports_student ON secure_shared_reports (student_id, created_at DESC)")


def _migration_009_student_profile_college(cursor: sqlite3.Cursor) -> None:
    """Add college column to student_profiles table (#654)."""
    cols = get_table_columns(cursor, "student_profiles")
    if "college" not in cols:
        cursor.execute("ALTER TABLE student_profiles ADD COLUMN college TEXT")


def _migration_016_faculty_interventions(cursor: sqlite3.Cursor) -> None:
    """Create faculty_interventions table and indexes for coordinator intervention queue (#786)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS faculty_interventions (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            student_name TEXT,
            student_email TEXT,
            department TEXT NOT NULL DEFAULT 'Computer Science',
            graduation_year INTEGER NOT NULL DEFAULT 2026,
            category TEXT NOT NULL,
            urgency_level TEXT NOT NULL DEFAULT 'medium',
            explanation TEXT NOT NULL,
            explanation_detail TEXT,
            suggested_action TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            snoozed_until TEXT,
            action_notes TEXT,
            resolved_by TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_fac_int_status ON faculty_interventions(status, urgency_level)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_fac_int_student ON faculty_interventions(student_id, category)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_fac_int_category ON faculty_interventions(category)")


def _migration_010_api_retry_records(cursor: sqlite3.Cursor) -> None:
    """Create api_retry_records table for failed operation request replay (#445, #553)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS api_retry_records (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL DEFAULT 'default_student',
            operation_type TEXT NOT NULL,
            endpoint TEXT NOT NULL,
            http_method TEXT NOT NULL DEFAULT 'POST',
            payload_json TEXT NOT NULL,
            idempotency_key TEXT UNIQUE NOT NULL,
            status TEXT NOT NULL DEFAULT 'failed',
            error_message TEXT,
            retry_count INTEGER NOT NULL DEFAULT 0,
            max_retries INTEGER NOT NULL DEFAULT 3,
            last_response_json TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMP NOT NULL
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_api_retry_records_user ON api_retry_records (user_id, status)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_api_retry_records_expires ON api_retry_records (expires_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_api_retry_records_idempotency ON api_retry_records (idempotency_key)")


def _migration_011_deprecated_api_metrics(cursor: sqlite3.Cursor) -> None:
    """Create deprecated_api_metrics table to track deprecated field and route invocations (#445, #553)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS deprecated_api_metrics (
            id TEXT PRIMARY KEY,
            item_type TEXT NOT NULL,
            item_name TEXT NOT NULL,
            replacement TEXT,
            endpoint TEXT NOT NULL,
            http_method TEXT NOT NULL DEFAULT 'GET',
            user_id TEXT DEFAULT 'anonymous',
            client_ip TEXT,
            user_agent TEXT,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_deprecated_metrics_item ON deprecated_api_metrics (item_type, item_name)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_deprecated_metrics_ts ON deprecated_api_metrics (timestamp DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_deprecated_metrics_endpoint ON deprecated_api_metrics (endpoint)")


def _migration_012_student_profile_backlogs(cursor: sqlite3.Cursor) -> None:
    """Add the backlogs field to existing student profiles (#844)."""
    existing_cols = set(get_table_columns(cursor, "student_profiles"))
    if "backlogs" not in existing_cols:
        cursor.execute(
            "ALTER TABLE student_profiles ADD COLUMN backlogs INTEGER DEFAULT 0"
        )


def _migration_014_saved_questions_score_tracking(cursor: sqlite3.Cursor) -> None:
    """Adds last_score and good_score_count columns to bookmarked_interview_questions (#846)."""
    existing_cols = set(get_table_columns(cursor, "bookmarked_interview_questions"))
    if "last_score" not in existing_cols:
        cursor.execute("ALTER TABLE bookmarked_interview_questions ADD COLUMN last_score REAL")
    if "good_score_count" not in existing_cols:
        cursor.execute("ALTER TABLE bookmarked_interview_questions ADD COLUMN good_score_count INTEGER NOT NULL DEFAULT 0")


def _migration_015_account_lockouts(cursor: sqlite3.Cursor) -> None:
    """Create failed_login_attempts and account_lockouts tables (#851)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS failed_login_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            identifier TEXT NOT NULL,
            ip_address TEXT NOT NULL,
            attempted_at REAL NOT NULL
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_failed_login_ident_time ON failed_login_attempts (identifier, attempted_at)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_failed_login_ip_time ON failed_login_attempts (ip_address, attempted_at)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS account_lockouts (
            identifier TEXT PRIMARY KEY,
            locked_until REAL NOT NULL,
            created_at REAL NOT NULL,
            notified_at REAL
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_account_lockouts_until ON account_lockouts (locked_until)")


# Documented, sequential migration registry
def _migration_013_feature_flags(cursor: sqlite3.Cursor) -> None:
    """Create feature_flags and feature_flag_audit_logs tables for gradual rollouts (#854)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS feature_flags (
            key TEXT PRIMARY KEY,
            description TEXT,
            is_enabled INTEGER NOT NULL DEFAULT 0,
            rollout_percentage INTEGER NOT NULL DEFAULT 100,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS feature_flag_audit_logs (
            id TEXT PRIMARY KEY,
            flag_key TEXT NOT NULL,
            admin_id TEXT NOT NULL,
            action TEXT NOT NULL,
            previous_state TEXT,
            new_state TEXT,
            details TEXT,
            ip_address TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ff_audit_flag ON feature_flag_audit_logs(flag_key)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_ff_audit_created ON feature_flag_audit_logs(created_at DESC)")


def _migration_017_learning_resource_progress(cursor: sqlite3.Cursor) -> None:
    """Create student_learning_resource_progress table for skill & roadmap resources (#885)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_learning_resource_progress (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            resource_id TEXT NOT NULL,
            skill_name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'not_started',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, resource_id)
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_slrp_user_id ON student_learning_resource_progress(user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_slrp_resource_id ON student_learning_resource_progress(resource_id)")


def _migration_018_peer_accountability_groups(cursor: sqlite3.Cursor) -> None:
    """Create peer accountability groups, memberships, shared goals, and progress tables."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS peer_accountability_groups (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT,
            creator_student_id TEXT NOT NULL,
            invite_code TEXT UNIQUE NOT NULL,
            is_private INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_peer_groups_invite ON peer_accountability_groups (invite_code)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_peer_groups_creator ON peer_accountability_groups (creator_student_id)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS peer_group_members (
            id TEXT PRIMARY KEY,
            group_id TEXT NOT NULL,
            student_id TEXT NOT NULL,
            display_name TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'member',
            share_progress INTEGER DEFAULT 1,
            joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(group_id, student_id),
            FOREIGN KEY (group_id) REFERENCES peer_accountability_groups(id) ON DELETE CASCADE
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_peer_members_student ON peer_group_members (student_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_peer_members_group ON peer_group_members (group_id)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS peer_group_goals (
            id TEXT PRIMARY KEY,
            group_id TEXT NOT NULL,
            title TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'general',
            target_count INTEGER DEFAULT 1,
            target_date TEXT,
            description TEXT,
            created_by_student_id TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (group_id) REFERENCES peer_accountability_groups(id) ON DELETE CASCADE
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_peer_goals_group ON peer_group_goals (group_id)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS peer_group_member_progress (
            id TEXT PRIMARY KEY,
            goal_id TEXT NOT NULL,
            student_id TEXT NOT NULL,
            completed_count INTEGER DEFAULT 0,
            is_completed INTEGER DEFAULT 0,
            completed_at TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(goal_id, student_id),
            FOREIGN KEY (goal_id) REFERENCES peer_group_goals(id) ON DELETE CASCADE
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_peer_progress_goal_student ON peer_group_member_progress (goal_id, student_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_peer_progress_student ON peer_group_member_progress (student_id)")


def _migration_019_announcements(cursor: sqlite3.Cursor) -> None:
    """Create announcements, user dismissals, and audit log tables (#924)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS announcements (
            id TEXT PRIMARY KEY,
            text TEXT NOT NULL,
            severity TEXT NOT NULL DEFAULT 'info',
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            link_url TEXT,
            link_label TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_by TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_announcements_window ON announcements (is_active, start_time, end_time)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_announcements_created ON announcements (created_at DESC)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS announcement_dismissals (
            id TEXT PRIMARY KEY,
            announcement_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            dismissed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(announcement_id, user_id),
            FOREIGN KEY (announcement_id) REFERENCES announcements(id) ON DELETE CASCADE
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_announcement_dismissals_user ON announcement_dismissals (user_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_announcement_dismissals_announcement ON announcement_dismissals (announcement_id)")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS announcement_audit_logs (
            id TEXT PRIMARY KEY,
            announcement_id TEXT NOT NULL,
            admin_id TEXT NOT NULL,
            action TEXT NOT NULL,
            details TEXT,
            ip_address TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_announcement_audit_ann ON announcement_audit_logs (announcement_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_announcement_audit_admin ON announcement_audit_logs (admin_id)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_announcement_audit_created ON announcement_audit_logs (created_at DESC)")


def _migration_020_terms_of_service_acceptance(cursor: sqlite3.Cursor) -> None:
    """Add Terms of Service acceptance tracking columns to users and audit log table (#992)."""
    cursor.execute("PRAGMA table_info(users)")
    existing_cols = {row[1] for row in cursor.fetchall()}
    if "terms_version_accepted" not in existing_cols:
        cursor.execute("ALTER TABLE users ADD COLUMN terms_version_accepted TEXT")
    if "terms_accepted_at" not in existing_cols:
        cursor.execute("ALTER TABLE users ADD COLUMN terms_accepted_at TIMESTAMP")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS terms_acceptances (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            terms_version TEXT NOT NULL,
            accepted_at TIMESTAMP NOT NULL,
            source TEXT NOT NULL DEFAULT 'registration'
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_terms_acceptances_user_version "
        "ON terms_acceptances (user_id, terms_version, accepted_at DESC)"
    )


def _migration_021_grade_scale_profile_fields(cursor: sqlite3.Cursor) -> None:
    """Add grade_value, grade_scale, and cgpa_multiplier columns to student_profiles (#1148)."""
    cursor.execute("PRAGMA table_info(student_profiles)")
    existing_cols = {row[1] for row in cursor.fetchall()}
    if "grade_value" not in existing_cols:
        cursor.execute("ALTER TABLE student_profiles ADD COLUMN grade_value REAL")
    if "grade_scale" not in existing_cols:
        cursor.execute("ALTER TABLE student_profiles ADD COLUMN grade_scale TEXT DEFAULT 'cgpa_10'")
    if "cgpa_multiplier" not in existing_cols:
        cursor.execute("ALTER TABLE student_profiles ADD COLUMN cgpa_multiplier REAL DEFAULT 9.5")


def _migration_022_mock_assessment_attempts(cursor: sqlite3.Cursor) -> None:
    """Create private mock_assessment_attempts table for company-pattern OAs (#1217)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS mock_assessment_attempts (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            pattern_id TEXT NOT NULL,
            company_name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'in_progress',
            allow_pause INTEGER NOT NULL DEFAULT 0,
            allow_back_navigation INTEGER NOT NULL DEFAULT 0,
            total_questions INTEGER NOT NULL DEFAULT 0,
            total_correct INTEGER NOT NULL DEFAULT 0,
            overall_score_pct REAL NOT NULL DEFAULT 0.0,
            total_time_used_seconds INTEGER NOT NULL DEFAULT 0,
            section_summary_json TEXT NOT NULL DEFAULT '[]',
            results_json TEXT NOT NULL DEFAULT '{}',
            started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            submitted_at TIMESTAMP
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_mock_assess_student "
        "ON mock_assessment_attempts(student_id, submitted_at DESC)"
    )


def _migration_023_student_courses(cursor: sqlite3.Cursor) -> None:
    """Create student_courses table for course progress tracking & roadmap skill linkage (#2233)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_courses (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            course_title TEXT NOT NULL,
            platform TEXT NOT NULL DEFAULT '',
            course_url TEXT NOT NULL DEFAULT '',
            target_skill TEXT NOT NULL DEFAULT '',
            progress_pct INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'not_started',
            resume_line TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            completed_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_student_courses_student "
        "ON student_courses(student_id, updated_at DESC)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_student_courses_skill "
        "ON student_courses(student_id, target_skill)"
    )


def _migration_023_phone_screening_progress(cursor: sqlite3.Cursor) -> None:
    """Create phone_screening_progress table for quiet-call checklist & screening runs (#2229)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS phone_screening_progress (
            student_id TEXT PRIMARY KEY,
            checklist_json TEXT NOT NULL DEFAULT '[]',
            last_session_json TEXT NOT NULL DEFAULT '{}',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)


def _migration_023_announcement_webhooks(cursor: sqlite3.Cursor) -> None:
    """Create encrypted webhook channel settings and idempotent delivery log tables (#2225)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS announcement_webhook_channels (
            id TEXT PRIMARY KEY,
            channel_type TEXT NOT NULL,
            channel_label TEXT NOT NULL DEFAULT 'Announcements',
            webhook_url_encrypted TEXT NOT NULL,
            masked_url TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            updated_by TEXT NOT NULL DEFAULT 'admin',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS announcement_webhook_deliveries (
            id TEXT PRIMARY KEY,
            announcement_id TEXT NOT NULL,
            channel_id TEXT NOT NULL,
            channel_type TEXT NOT NULL,
            is_test INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'pending',
            attempt_count INTEGER NOT NULL DEFAULT 0,
            http_status INTEGER,
            error_message TEXT NOT NULL DEFAULT '',
            last_attempt_at TIMESTAMP,
            delivered_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(channel_id, announcement_id)
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_wh_deliveries_created "
        "ON announcement_webhook_deliveries(created_at DESC)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_wh_deliveries_status "
        "ON announcement_webhook_deliveries(status, last_attempt_at DESC)"
    )


def _migration_023_student_referral_invites(cursor: sqlite3.Cursor) -> None:
    """Create stable per-student invite codes and privacy-safe referral signup counts (#2223)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_referral_codes (
            student_id TEXT PRIMARY KEY,
            invite_code TEXT UNIQUE NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_referral_signups (
            id TEXT PRIMARY KEY,
            referrer_student_id TEXT NOT NULL,
            invitee_student_id TEXT UNIQUE NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_srs_referrer "
        "ON student_referral_signups(referrer_student_id, created_at DESC)"
    )


def _migration_023_placement_qa_forum(cursor: sqlite3.Cursor) -> None:
    """Create peer Placement Q&A forum questions, answers, votes, and reports tables (#2222)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS placement_qa_questions (
            id TEXT PRIMARY KEY,
            author_user_id TEXT NOT NULL,
            author_label TEXT NOT NULL DEFAULT 'Student',
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            company_tag TEXT NOT NULL DEFAULT '',
            round_tag TEXT NOT NULL DEFAULT '',
            topic_tag TEXT NOT NULL DEFAULT '',
            upvote_count INTEGER NOT NULL DEFAULT 0,
            answer_count INTEGER NOT NULL DEFAULT 0,
            accepted_answer_id TEXT,
            is_reported INTEGER NOT NULL DEFAULT 0,
            report_count INTEGER NOT NULL DEFAULT 0,
            moderation_status TEXT NOT NULL DEFAULT 'approved',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_qa_questions_created "
        "ON placement_qa_questions(moderation_status, created_at DESC)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_qa_questions_votes "
        "ON placement_qa_questions(moderation_status, upvote_count DESC, created_at DESC)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_qa_questions_tags "
        "ON placement_qa_questions(company_tag, round_tag, topic_tag)"
    )

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS placement_qa_answers (
            id TEXT PRIMARY KEY,
            question_id TEXT NOT NULL,
            author_user_id TEXT NOT NULL,
            author_label TEXT NOT NULL DEFAULT 'Peer',
            body TEXT NOT NULL,
            upvote_count INTEGER NOT NULL DEFAULT 0,
            is_accepted INTEGER NOT NULL DEFAULT 0,
            is_reported INTEGER NOT NULL DEFAULT 0,
            report_count INTEGER NOT NULL DEFAULT 0,
            moderation_status TEXT NOT NULL DEFAULT 'approved',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (question_id) REFERENCES placement_qa_questions(id) ON DELETE CASCADE
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_qa_answers_question "
        "ON placement_qa_answers(question_id, is_accepted DESC, upvote_count DESC, created_at ASC)"
    )

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS placement_qa_votes (
            id TEXT PRIMARY KEY,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            voter_user_id TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(target_type, target_id, voter_user_id)
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_qa_votes_target "
        "ON placement_qa_votes(target_type, target_id)"
    )

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS placement_qa_reports (
            id TEXT PRIMARY KEY,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            reporter_user_id TEXT NOT NULL,
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            reviewed_by TEXT,
            reviewed_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(target_type, target_id, reporter_user_id)
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_qa_reports_status "
        "ON placement_qa_reports(status, created_at DESC)"
    )


def _migration_023_hackathon_achievements(cursor: sqlite3.Cursor) -> None:
    """Create hackathon_achievements table for tracking hackathons, contests, and resume bullet suggestions (#2220)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS hackathon_achievements (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            event_name TEXT NOT NULL,
            event_date TEXT NOT NULL,
            event_year INTEGER NOT NULL,
            role TEXT NOT NULL,
            project_name TEXT NOT NULL,
            result TEXT NOT NULL,
            project_link TEXT DEFAULT '',
            added_to_resume INTEGER NOT NULL DEFAULT 0,
            suggested_bullets_json TEXT NOT NULL DEFAULT '[]',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_hackathons_student_year "
        "ON hackathon_achievements(student_id, event_year DESC, event_date DESC)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_hackathons_student_result "
        "ON hackathon_achievements(student_id, result)"
    )


def _migration_023_extempore_attempts(cursor: sqlite3.Cursor) -> None:
    """Create extempore_attempts table for 1-minute speaking practice history (#2215)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS extempore_attempts (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            topic_id TEXT NOT NULL,
            topic_title TEXT NOT NULL,
            category TEXT NOT NULL,
            input_mode TEXT NOT NULL DEFAULT 'typed',
            duration_seconds INTEGER NOT NULL DEFAULT 60,
            word_count INTEGER NOT NULL DEFAULT 0,
            words_per_minute REAL NOT NULL DEFAULT 0.0,
            filler_count INTEGER NOT NULL DEFAULT 0,
            structure_score INTEGER NOT NULL DEFAULT 0,
            overall_score INTEGER NOT NULL DEFAULT 0,
            transcript TEXT NOT NULL,
            feedback_json TEXT NOT NULL DEFAULT '{}',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_extempore_student_created "
        "ON extempore_attempts(student_id, created_at DESC)"
    )


def _migration_023_email_writing_practice(cursor: sqlite3.Cursor) -> None:
    """Create email_writing_attempts table for workplace & recruiter email draft practice (#2216)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS email_writing_attempts (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            scenario_id TEXT NOT NULL,
            scenario_title TEXT NOT NULL,
            attempt_number INTEGER NOT NULL DEFAULT 1,
            student_subject TEXT NOT NULL,
            student_body TEXT NOT NULL,
            overall_score INTEGER NOT NULL DEFAULT 0,
            scores_json TEXT NOT NULL DEFAULT '{}',
            feedback_json TEXT NOT NULL DEFAULT '{}',
            suggested_subject TEXT NOT NULL DEFAULT '',
            suggested_body TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_ew_attempts_student_scenario "
        "ON email_writing_attempts(student_id, scenario_id, created_at DESC)"
    )


def _migration_024_roadmap_skill_refresh(cursor: sqlite3.Cursor) -> None:
    """Create roadmap_skill_practice table & opt-in refresh notification flag (#2327)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS roadmap_skill_practice (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            skill_name TEXT NOT NULL,
            skill_key TEXT NOT NULL,
            last_practised_date TEXT NOT NULL,
            confidence_rating INTEGER NOT NULL DEFAULT 3,
            interval_index INTEGER NOT NULL DEFAULT 0,
            interval_days INTEGER NOT NULL DEFAULT 1,
            next_review_date TEXT NOT NULL,
            practice_count INTEGER NOT NULL DEFAULT 1,
            last_reminded_date TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(student_id, skill_key)
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_roadmap_skill_practice_student "
        "ON roadmap_skill_practice(student_id, next_review_date ASC)"
    )

    pref_cols = set(get_table_columns(cursor, "email_notification_preferences"))
    if "notify_skill_refresh" not in pref_cols:
        cursor.execute(
            "ALTER TABLE email_notification_preferences "
            "ADD COLUMN notify_skill_refresh INTEGER NOT NULL DEFAULT 0"
        )


def _migration_024_post_interview_journal(cursor: sqlite3.Cursor) -> None:
    """Create private post-interview journal entries and their lookup index (#2325)."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS post_interview_journal_entries (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            company_name TEXT NOT NULL DEFAULT '',
            round_type TEXT NOT NULL,
            outcome TEXT NOT NULL DEFAULT 'completed',
            interview_date TEXT NOT NULL,
            entry_month TEXT NOT NULL,
            questions_remembered_json TEXT NOT NULL DEFAULT '[]',
            what_went_well TEXT NOT NULL,
            what_to_improve TEXT NOT NULL,
            themes_json TEXT NOT NULL DEFAULT '[]',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_pi_journal_student_month "
        "ON post_interview_journal_entries(student_id, entry_month DESC, interview_date DESC)"
    )


def _migration_024_interviewer_style_column(cursor: sqlite3.Cursor) -> None:
    """Ensure the interviews table has the interviewer_style column (#2324)."""
    interview_columns = set(get_table_columns(cursor, "interviews"))
    if "interviewer_style" not in interview_columns:
        cursor.execute(
            "ALTER TABLE interviews "
            "ADD COLUMN interviewer_style TEXT NOT NULL DEFAULT 'friendly'"
        )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_interviews_interviewer_style "
        "ON interviews(interviewer_style)"
    )


def _migration_025_calendar_ics_sequence_and_status(cursor: sqlite3.Cursor) -> None:
    """Add ICS revision sequence, cancellation status, and revision tracking (#2945)."""
    from utils.sql_safety import build_alter_add_column_sql

    cal_cols = set(get_table_columns(cursor, "preparation_calendar_events"))
    if cal_cols:
        for col_name, col_def in (
            ("sequence", "INTEGER NOT NULL DEFAULT 0"),
            ("status", "TEXT NOT NULL DEFAULT 'confirmed'"),
            ("is_cancelled", "INTEGER NOT NULL DEFAULT 0"),
            ("updated_at", "TIMESTAMP"),
        ):
            if col_name not in cal_cols:
                cursor.execute(
                    build_alter_add_column_sql("preparation_calendar_events", col_name, col_def)
                )

    app_cols = set(get_table_columns(cursor, "job_applications"))
    if app_cols:
        for col_name, col_def in (
            ("sequence", "INTEGER NOT NULL DEFAULT 0"),
            ("is_cancelled", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if col_name not in app_cols:
                cursor.execute(
                    build_alter_add_column_sql("job_applications", col_name, col_def)
                )

    cursor.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='company_profiles'"
    )
    if cursor.fetchone() is not None:
        comp_cols = set(get_table_columns(cursor, "company_profiles"))
        for col_name, col_def in (
            ("drive_status", "TEXT NOT NULL DEFAULT 'confirmed'"),
            ("sequence", "INTEGER NOT NULL DEFAULT 0"),
            ("is_cancelled", "INTEGER NOT NULL DEFAULT 0"),
        ):
            if col_name not in comp_cols:
                cursor.execute(
                    build_alter_add_column_sql("company_profiles", col_name, col_def)
                )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS calendar_event_revisions (
            uid TEXT PRIMARY KEY,
            student_id TEXT NOT NULL DEFAULT '',
            content_hash TEXT NOT NULL,
            sequence INTEGER NOT NULL DEFAULT 0,
            last_status TEXT NOT NULL DEFAULT 'CONFIRMED',
            updated_at TEXT NOT NULL
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_cal_rev_student ON calendar_event_revisions(student_id)"
    )


def _migration_025_practice_question_history(cursor: sqlite3.Cursor) -> None:
    """Create per-student practice question exposure history & preferences tables (#2943)."""
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS practice_question_exposure_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id TEXT NOT NULL,
            practice_scope TEXT NOT NULL,
            session_seq INTEGER NOT NULL,
            session_id TEXT NOT NULL DEFAULT '',
            question_id TEXT NOT NULL,
            asked_at TEXT NOT NULL
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_pqh_student_scope_seq "
        "ON practice_question_exposure_history(student_id, practice_scope, session_seq DESC)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_pqh_student_scope_q "
        "ON practice_question_exposure_history(student_id, practice_scope, question_id, session_seq DESC)"
    )
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS student_practice_preferences (
            student_id TEXT PRIMARY KEY,
            exclude_recent_sessions INTEGER NOT NULL DEFAULT 3,
            updated_at TEXT NOT NULL
        )
        """
    )

def _migration_025_user_timezone_and_streak_migration(cursor: sqlite3.Cursor) -> None:
    """Ensure per-user timezone settings and migrate existing streak days cleanly (#2949)."""
    from utils.user_timezone_service import migrate_existing_streak_data

    migrate_existing_streak_data(cursor)
def _migration_025_fts5_notes_questions(cursor: sqlite3.Cursor) -> None:
    """Create SQLite FTS5 virtual table and sync triggers for application notes and saved questions (#2954)."""
    conn = cursor.connection
    if is_postgres_connection(conn):
        return
    from utils.fts_search_service import ensure_fts5_search_index

    ensure_fts5_search_index(conn)


def _migration_026_roadmap_task_progress(cursor: sqlite3.Cursor) -> None:
    """Create persistent per-student roadmap task completion state synced from analysis checklists."""
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS roadmap_task_progress (
            id TEXT PRIMARY KEY,
            student_id TEXT NOT NULL,
            analysis_id TEXT NOT NULL,
            task_id TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 1,
            completed_at TIMESTAMP NULL,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (analysis_id) REFERENCES analyses (id) ON DELETE CASCADE,
            UNIQUE (student_id, analysis_id, task_id)
        )
        """
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_roadmap_task_progress_student_analysis "
        "ON roadmap_task_progress(student_id, analysis_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_roadmap_task_progress_student_updated "
        "ON roadmap_task_progress(student_id, updated_at DESC)"
    )


def _migration_027_user_scoped_query_indexes(cursor: sqlite3.Cursor) -> None:
    """Add missing indexes on user-scoped tables identified via EXPLAIN QUERY PLAN (#3401)."""
    index_statements = (
        "CREATE INDEX IF NOT EXISTS idx_email_verif_tokens_user ON email_verification_tokens (user_id, used_at, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_pwd_reset_tokens_user ON password_reset_tokens (user_id, used_at, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_batch_comparisons_student_created ON batch_comparisons (student_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_analysis_cache_student ON analysis_cache (student_id, expires_at)",
        "CREATE INDEX IF NOT EXISTS idx_section_feedback_user ON analysis_section_feedback (user_id, analysis_id)",
        "CREATE INDEX IF NOT EXISTS idx_job_app_contacts_student ON job_application_contacts (student_id, application_id)",
        "CREATE INDEX IF NOT EXISTS idx_peer_goals_creator ON peer_group_goals (created_by_student_id, group_id)",
        "CREATE INDEX IF NOT EXISTS idx_qa_questions_author ON placement_qa_questions (author_user_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_qa_answers_author ON placement_qa_answers (author_user_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_qa_votes_voter ON placement_qa_votes (voter_user_id, target_type, target_id)",
        "CREATE INDEX IF NOT EXISTS idx_qa_reports_reporter ON placement_qa_reports (reporter_user_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_deprecated_metrics_user_ts ON deprecated_api_metrics (user_id, timestamp DESC)",
        "CREATE INDEX IF NOT EXISTS idx_shared_reports_student_analysis ON shared_reports (student_id, analysis_id, is_active, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_secure_shared_reports_student_analysis ON secure_shared_reports (student_id, analysis_id, created_at DESC)",
    )
    for stmt in index_statements:
        cursor.execute(stmt)


MIGRATIONS: List[Migration] = [
    Migration("001_core_schema", "Create analyses, interviews, users, job applications, cohort benchmarks", _migration_001_core_schema),
    Migration("002_user_auth_and_sessions", "Create auth_sessions, notification preferences, feedback, assessments", _migration_002_user_auth_and_sessions),
    Migration("003_tracker_and_events", "Create prep calendar, checklists, contacts; ensure deadline_date column", _migration_003_tracker_and_events),
    Migration("004_coding_practice_and_interviews", "Create coding submissions, profiles, bookmarks, experiences, prep notes", _migration_004_coding_practice_and_interviews),
    Migration("005_annotations_and_saved_jds", "Create analysis annotations, saved job descriptions, viewed jobs", _migration_005_annotations_and_saved_jds),
    Migration("006_tokens_and_streaks", "Create email/password reset tokens, activity log, student streaks, feedback", _migration_006_tokens_and_streaks),
    Migration("007_monitoring_and_practice", "Create analysis cache, aptitude, gd attempts, gemini logs, telemetry", _migration_007_monitoring_and_practice),
    Migration("008_reports_and_sharing", "Create shared reports and view logs for mentor reviews", _migration_008_reports_and_sharing),
    Migration("009_student_profile_college", "Add college column to student_profiles for campus tracking", _migration_009_student_profile_college),
    Migration("010_api_retry_records", "Create api_retry_records table for failed operation request replay", _migration_010_api_retry_records),
    Migration("011_deprecated_api_metrics", "Create deprecated_api_metrics table for API field and route deprecation tracking", _migration_011_deprecated_api_metrics),
    Migration("012_student_profile_backlogs", "Add backlogs column to student_profiles for eligibility checks", _migration_012_student_profile_backlogs),
    Migration("013_feature_flags", "Create feature_flags and audit logs for gradual rollout", _migration_013_feature_flags),
    Migration("014_saved_questions_score_tracking", "Add score tracking to bookmarked interview questions", _migration_014_saved_questions_score_tracking),
    Migration("015_account_lockouts", "Create account lockout tracking tables", _migration_015_account_lockouts),
    Migration("016_faculty_interventions", "Create faculty intervention tables", _migration_016_faculty_interventions),
    Migration("017_learning_resource_progress", "Create learning resource progress table", _migration_017_learning_resource_progress),
    Migration("018_peer_accountability_groups", "Create peer accountability groups, members, goals, and progress tracking tables", _migration_018_peer_accountability_groups),
    Migration("019_announcements", "Create announcements, dismissal tracking, and admin audit log tables", _migration_019_announcements),
    Migration("020_terms_of_service_acceptance", "Track accepted Terms of Service version and timestamp per user", _migration_020_terms_of_service_acceptance),
    Migration("021_grade_scale_profile_fields", "Store student grade scale, raw value, and university multiplier", _migration_021_grade_scale_profile_fields),
    Migration("022_mock_assessment_attempts", "Create mock_assessment_attempts table for multi-section timed mock OAs", _migration_022_mock_assessment_attempts),
    Migration("023_student_courses", "Create student_courses table for course progress tracking and roadmap skill linkage", _migration_023_student_courses),
    Migration("023_phone_screening_progress", "Create phone_screening_progress table for quiet-call checklist persistence", _migration_023_phone_screening_progress),
    Migration("023_announcement_webhooks", "Create encrypted announcement webhook settings and delivery tables", _migration_023_announcement_webhooks),
    Migration("023_student_referral_invites", "Create student referral invite code and signup count tables", _migration_023_student_referral_invites),
    Migration("023_placement_qa_forum", "Create placement Q&A questions, answers, votes, and moderation report tables", _migration_023_placement_qa_forum),
    Migration("023_hackathon_achievements", "Create hackathon_achievements table for hackathon/contest tracking and resume bullets", _migration_023_hackathon_achievements),
    Migration("023_extempore_attempts", "Create extempore_attempts table for 1-minute extempore speaking practice", _migration_023_extempore_attempts),
    Migration("023_email_writing_practice", "Create email_writing_attempts table for recruiter/workplace email writing practice", _migration_023_email_writing_practice),
    Migration("024_roadmap_skill_refresh", "Create roadmap_skill_practice table and notify_skill_refresh opt-in column", _migration_024_roadmap_skill_refresh),
    Migration("024_post_interview_journal", "Create post_interview_journal_entries table for private retrospective entries", _migration_024_post_interview_journal),
    Migration("024_interviewer_style_column", "Add interviewer_style column and index on interviews table (#2324)", _migration_024_interviewer_style_column),
    Migration("025_calendar_ics_sequence_and_status", "Add ICS sequence, cancellation status, and revision tracking (#2945)", _migration_025_calendar_ics_sequence_and_status),
    Migration("025_practice_question_history", "Create per-student practice question exposure history & preferences tables (#2943)", _migration_025_practice_question_history),
    Migration("025_user_timezone_and_streak_migration", "Store per-user timezone preference and migrate existing streak days without loss (#2949)", _migration_025_user_timezone_and_streak_migration),
    Migration("025_fts5_notes_questions", "Create FTS5 index and sync triggers for application notes and saved questions (#2954)", _migration_025_fts5_notes_questions),
    Migration("026_roadmap_task_progress", "Create persistent per-student roadmap task completion storage", _migration_026_roadmap_task_progress),
    Migration("027_user_scoped_query_indexes", "Add missing composite indexes on user-scoped tables (#3401)", _migration_027_user_scoped_query_indexes),
]


def _parse_version_number(version: str) -> Optional[int]:
    """Extract leading numeric prefix from a migration version name (e.g. '001_core' -> 1)."""
    match = re.match(r"^\s*(\d+)", str(version or ""))
    return int(match.group(1)) if match else None


def _sorted_migrations(migrations: List[Migration]) -> List[Migration]:
    """Sort numbered migrations in ascending numerical order."""
    return sorted(
        migrations,
        key=lambda m: (
            _parse_version_number(m.version) if _parse_version_number(m.version) is not None else float("inf"),
            m.version,
        ),
    )


def ensure_migration_table(cursor: sqlite3.Cursor) -> None:
    """Ensure schema_migrations and schema_version tables exist and are synchronized."""
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            description TEXT
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS schema_version (
            version TEXT PRIMARY KEY,
            version_num INTEGER,
            applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            description TEXT
        )
    """)

    # Backfill schema_version from schema_migrations when upgrading legacy databases.
    cursor.execute("SELECT version, applied_at, description FROM schema_migrations")
    legacy_rows = cursor.fetchall()
    cursor.execute("SELECT version FROM schema_version")
    recorded_versions = {row[0] for row in cursor.fetchall()}
    for row in legacy_rows:
        ver = row[0]
        if ver not in recorded_versions:
            cursor.execute(
                "INSERT INTO schema_version (version, version_num, applied_at, description) VALUES (?, ?, ?, ?)",
                (ver, _parse_version_number(ver), row[1], row[2]),
            )


def _record_applied_migration(cursor: Any, version: str, description: str) -> None:
    ver_num = _parse_version_number(version)
    cursor.execute(
        "INSERT INTO schema_migrations (version, description) VALUES (?, ?)",
        (version, description),
    )
    cursor.execute(
        "INSERT INTO schema_version (version, version_num, description) VALUES (?, ?, ?)",
        (version, ver_num, description),
    )


def get_applied_migrations(cursor: sqlite3.Cursor) -> List[str]:
    """Returns list of version strings of migrations already applied."""
    ensure_migration_table(cursor)
    cursor.execute("SELECT version FROM schema_migrations ORDER BY version ASC")
    return [row[0] for row in cursor.fetchall()]


def get_schema_version_history(cursor: Any) -> List[dict]:
    """Return applied schema_version entries ordered by version_num, version."""
    ensure_migration_table(cursor)
    cursor.execute(
        "SELECT version, version_num, applied_at, description FROM schema_version "
        "ORDER BY COALESCE(version_num, 0) ASC, version ASC"
    )
    rows = cursor.fetchall()
    return [
        {
            "version": row[0],
            "version_num": row[1],
            "applied_at": row[2],
            "description": row[3],
        }
        for row in rows
    ]


def get_current_schema_version(db_path: Optional[str] = None) -> Optional[str]:
    """Return the latest applied migration version recorded in schema_version, or None."""
    with get_connection(db_path) as conn:
        history = get_schema_version_history(conn.cursor())
        conn.commit()
    return history[-1]["version"] if history else None


def run_migrations(db_path: Optional[str] = None) -> int:
    """
    Execute pending numbered migrations in order, each inside its own transaction.
    On failure, rolls back the failed migration and raises MigrationError with a clear message.
    """
    applied_count = 0
    with get_connection(db_path) as conn:
        cursor = conn.cursor()
        ensure_migration_table(cursor)
        cursor.execute("SELECT version FROM schema_migrations")
        applied_set = {row[0] for row in cursor.fetchall()}
        conn.commit()

        for mig in _sorted_migrations(MIGRATIONS):
            if mig.version in applied_set:
                continue

            logger.info(f"Applying database migration {mig.version}: {mig.description}")
            try:
                if not is_postgres_connection(conn):
                    if getattr(conn, "in_transaction", False):
                        conn.commit()
                    conn.execute("BEGIN")
                mig.action(cursor)
                _record_applied_migration(cursor, mig.version, mig.description)
                conn.commit()
                applied_set.add(mig.version)
                applied_count += 1
            except Exception as exc:
                try:
                    conn.rollback()
                except Exception:
                    pass
                err_msg = (
                    f"Database migration '{mig.version}' failed and was rolled back: {exc}"
                )
                logger.critical(err_msg)
                raise MigrationError(err_msg) from exc

    return applied_count


def init_db(db_path: Optional[str] = None) -> None:
    """
    Initializes database tables and indexes via the versioned migration list.
    Seeds default cohort peer benchmarks if empty.
    """
    run_migrations(db_path)

    # Seed initial cohort benchmarks if table is empty
    with transaction(db_path) as cursor:
        cursor.execute("SELECT COUNT(*) FROM cohort_benchmarks")
        if cursor.fetchone()[0] == 0:
            from utils.database import _seed_cohort_benchmarks
            _seed_cohort_benchmarks(cursor)
