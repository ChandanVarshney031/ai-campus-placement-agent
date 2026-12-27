"""
Company Profile Update Management System (#250)
================================================
Provides a complete administrative and directory service for managing enterprise company
profiles, recruitment patterns, interview rounds, required skill tags, hiring tier,
and application links.

Key Capabilities:
1. Automated table creation (company_profiles) with audit fields (created_at, updated_at).
2. CRUD operations: create, update, retrieve, list with search/filter, and archive (soft delete).
3. Company profile validation (name uniqueness, valid hiring tier, URL sanitization).
4. Profile stats calculation: total jobs, linked interview experiences, and candidate views.
5. Seed default company directory (Google, Microsoft, Amazon, TCS, Meta, etc.) if empty.
"""

import sqlite3
import json
import logging
import os
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime, timezone
import uuid

import config
from utils.company_schema_validator import (
    load_company_assessment_lookup as _load_assessment_lookup,
    normalize_assessment_pattern,
)
from db.connection import get_db_connection

logger = logging.getLogger(__name__)

VALID_HIRING_TIERS = {"Tier 1", "Tier 2", "Tier 3", "Startup", "MNC", "Enterprise"}


def ensure_company_profile_suggestions_table(conn: sqlite3.Connection) -> None:
    """Creates the company_profile_suggestions table and indices if they do not exist (#450)."""
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS company_profile_suggestions (
            id TEXT PRIMARY KEY,
            company_name TEXT NOT NULL,
            suggestion_type TEXT NOT NULL DEFAULT 'new',
            target_company_id TEXT,
            existing_company_name TEXT,
            industry TEXT,
            website_url TEXT,
            careers_url TEXT,
            hiring_tier TEXT,
            hiring_workflow_json TEXT DEFAULT '[]',
            primary_tech_stack_json TEXT DEFAULT '[]',
            typical_ctc_range TEXT,
            headquarters TEXT,
            overview TEXT,
            notes TEXT,
            submitter_name TEXT DEFAULT 'Anonymous Student',
            submitter_email TEXT,
            submitter_id TEXT DEFAULT 'default_student',
            status TEXT NOT NULL DEFAULT 'pending',
            moderator_notes TEXT,
            moderated_by TEXT,
            moderated_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_comp_sugg_status ON company_profile_suggestions(status, created_at DESC)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_comp_sugg_name ON company_profile_suggestions(company_name)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_comp_sugg_submitter ON company_profile_suggestions(submitter_id, created_at DESC)")
    conn.commit()


def ensure_company_profiles_table(conn: sqlite3.Connection) -> None:
    """Creates the company_profiles table and corresponding indices if they do not exist."""
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS company_profiles (
            id TEXT PRIMARY KEY,
            company_name TEXT UNIQUE NOT NULL,
            industry TEXT NOT NULL DEFAULT 'Technology',
            website_url TEXT,
            careers_url TEXT,
            logo_url TEXT,
            overview TEXT,
            hiring_tier TEXT NOT NULL DEFAULT 'Tier 1',
            hiring_workflow_json TEXT DEFAULT '[]',
            primary_tech_stack_json TEXT DEFAULT '[]',
            typical_ctc_range TEXT,
            headquarters TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_comp_prof_name ON company_profiles(company_name)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_comp_prof_tier ON company_profiles(hiring_tier)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_comp_prof_active ON company_profiles(is_active)")

    # Migration: add source & last_updated columns if not present
    cursor.execute("PRAGMA table_info(company_profiles)")
    existing_cols = {row["name"] if isinstance(row, (sqlite3.Row, dict)) else row[1] for row in cursor.fetchall()}
    if "source" not in existing_cols:
        cursor.execute("ALTER TABLE company_profiles ADD COLUMN source TEXT")
    if "source_name" not in existing_cols:
        cursor.execute("ALTER TABLE company_profiles ADD COLUMN source_name TEXT")
    if "source_url" not in existing_cols:
        cursor.execute("ALTER TABLE company_profiles ADD COLUMN source_url TEXT")
    if "verification_status" not in existing_cols:
        cursor.execute("ALTER TABLE company_profiles ADD COLUMN verification_status TEXT DEFAULT 'verified'")
    if "last_updated" not in existing_cols:
        cursor.execute("ALTER TABLE company_profiles ADD COLUMN last_updated TEXT")
    if "drive_date" not in existing_cols:
        cursor.execute("ALTER TABLE company_profiles ADD COLUMN drive_date TEXT")
    if "eligibility" not in existing_cols:
        cursor.execute("ALTER TABLE company_profiles ADD COLUMN eligibility TEXT")
    if "notes" not in existing_cols:
        cursor.execute("ALTER TABLE company_profiles ADD COLUMN notes TEXT")
    if "approval_status" not in existing_cols:
        cursor.execute("ALTER TABLE company_profiles ADD COLUMN approval_status TEXT DEFAULT 'approved'")
    if "current_version" not in existing_cols:
        cursor.execute("ALTER TABLE company_profiles ADD COLUMN current_version INTEGER DEFAULT 1")

    from utils.company_guide_versioning import ensure_company_guide_versioning_tables
    ensure_company_guide_versioning_tables(conn)

    ensure_company_profile_suggestions_table(conn)
    conn.commit()


def seed_default_company_profiles() -> int:
    """Pre-populates foundational tech company recruitment profiles if directory is empty."""
    default_companies = [
        {
            "company_name": "Google",
            "industry": "Technology / Cloud & AI",
            "website_url": "https://google.com",
            "careers_url": "https://careers.google.com",
            "overview": "Global leader in search, cloud computing, artificial intelligence, and operating systems.",
            "hiring_tier": "Tier 1",
            "hiring_workflow": [
                "Online Assessment (Data Structures & Algorithms)",
                "Technical Interview 1 (Trees & Graphs)",
                "Technical Interview 2 (Dynamic Programming & System Design)",
                "Googliness & Leadership Behavioral Round"
            ],
            "primary_tech_stack": ["Python", "C++", "Java", "Go", "TensorFlow", "Kubernetes", "GCP"],
            "typical_ctc_range": "25 - 45 LPA",
            "headquarters": "Mountain View, CA",
            "last_updated": "2026-10-18",
            "source_name": "Google Students & University Programs",
            "source_url": "https://careers.google.com",
            "source": "Google Students & University Programs (https://careers.google.com)",
        },
        {
            "company_name": "Microsoft",
            "industry": "Enterprise Software & Cloud",
            "website_url": "https://microsoft.com",
            "careers_url": "https://careers.microsoft.com",
            "overview": "Pioneering enterprise cloud, developer platforms, AI productivity tools, and operating systems.",
            "hiring_tier": "Tier 1",
            "hiring_workflow": [
                "Codility Online Assessment",
                "Technical Screening (DSA & Problem Solving)",
                "Virtual Onsite Round 1 (System Architecture)",
                "Virtual Onsite Round 2 (Design & Cultural Fit)"
            ],
            "primary_tech_stack": ["C#", ".NET", "Azure", "TypeScript", "Python", "SQL Server"],
            "typical_ctc_range": "22 - 42 LPA",
            "headquarters": "Redmond, WA",
            "last_updated": "2026-10-20",
            "source_name": "Microsoft University Recruiting",
            "source_url": "https://careers.microsoft.com",
            "source": "Microsoft University Recruiting (https://careers.microsoft.com)",
        },
        {
            "company_name": "Amazon",
            "industry": "E-Commerce & Cloud Computing",
            "website_url": "https://amazon.jobs",
            "careers_url": "https://amazon.jobs/en",
            "overview": "Customer-centric tech giant leading cloud infrastructure (AWS), e-commerce, and logistics automation.",
            "hiring_tier": "Tier 1",
            "hiring_workflow": [
                "Online Assessment 1 (Debugging & Coding)",
                "Online Assessment 2 (Work Style Simulation & LP)",
                "Technical Round 1 (Problem Solving & Complexity)",
                "Bar Raiser & Leadership Principles Evaluation"
            ],
            "primary_tech_stack": ["Java", "AWS", "Python", "React", "DynamoDB", "Kafka"],
            "typical_ctc_range": "24 - 44 LPA",
            "headquarters": "Seattle, WA",
            "last_updated": "2026-10-25",
            "source_name": "Amazon University Talent",
            "source_url": "https://amazon.jobs/en",
            "source": "Amazon University Talent (https://amazon.jobs/en)",
        },
        {
            "company_name": "Tata Consultancy Services (TCS)",
            "industry": "IT Services & Consulting",
            "website_url": "https://tcs.com",
            "careers_url": "https://www.tcs.com/careers",
            "overview": "Premier global IT consulting, engineering solutions, and digital enterprise transformation service provider.",
            "hiring_tier": "Enterprise",
            "hiring_workflow": [
                "National Qualifier Test (NQT)",
                "Technical Interview Round",
                "Managerial Evaluation Round",
                "HR Discussion"
            ],
            "primary_tech_stack": ["Java", "Spring Boot", "Python", "SQL", "Cloud Platforms"],
            "typical_ctc_range": "3.6 - 9.0 LPA (Ninja / Digital / Prime)",
            "headquarters": "Mumbai, India",
            "last_updated": "2026-11-01",
            "source_name": "TCS NextStep & National Qualifier Test (NQT)",
            "source_url": "https://www.tcs.com/careers",
            "source": "TCS NextStep & National Qualifier Test (NQT) (https://www.tcs.com/careers)",
        }
    ]

    inserted = 0
    with get_db_connection() as conn:
        ensure_company_profiles_table(conn)
        cursor = conn.cursor()
        for comp in default_companies:
            cursor.execute("SELECT id, last_updated, source, source_name, source_url FROM company_profiles WHERE LOWER(company_name) = LOWER(?)", (comp["company_name"],))
            existing_row = cursor.fetchone()
            if not existing_row:
                comp_id = str(uuid.uuid4())
                cursor.execute("""
                    INSERT INTO company_profiles (
                        id, company_name, industry, website_url, careers_url, overview,
                        hiring_tier, hiring_workflow_json, primary_tech_stack_json,
                        typical_ctc_range, headquarters, source, source_name, source_url,
                        last_updated, verification_status, is_active
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'verified', 1)
                """, (
                    comp_id,
                    comp["company_name"],
                    comp["industry"],
                    comp.get("website_url"),
                    comp.get("careers_url"),
                    comp.get("overview"),
                    comp.get("hiring_tier", "Tier 1"),
                    json.dumps(comp.get("hiring_workflow", [])),
                    json.dumps(comp.get("primary_tech_stack", [])),
                    comp.get("typical_ctc_range"),
                    comp.get("headquarters"),
                    comp.get("source"),
                    comp.get("source_name"),
                    comp.get("source_url"),
                    comp.get("last_updated"),
                ))
                inserted += 1
            else:
                row_dict = dict(existing_row)
                if not row_dict.get("last_updated") or not row_dict.get("source") or not row_dict.get("source_name"):
                    cursor.execute("""
                        UPDATE company_profiles
                        SET last_updated = COALESCE(NULLIF(last_updated, ''), ?),
                            source = COALESCE(NULLIF(source, ''), ?),
                            source_name = COALESCE(NULLIF(source_name, ''), ?),
                            source_url = COALESCE(NULLIF(source_url, ''), ?)
                        WHERE id = ?
                    """, (
                        comp.get("last_updated"),
                        comp.get("source"),
                        comp.get("source_name"),
                        comp.get("source_url"),
                        row_dict["id"],
                    ))

        # Also seed additional company profiles from data/companies.json if available
        try:
            from pathlib import Path
            companies_json_path = Path(config.BASE_DIR) / "data" / "companies.json"
            if companies_json_path.exists():
                with open(companies_json_path, "r", encoding="utf-8") as f:
                    comp_json_data = json.load(f)
                for comp_name, comp_info in comp_json_data.items():
                    cursor.execute("SELECT id, last_updated, source, source_name, source_url FROM company_profiles WHERE LOWER(company_name) = LOWER(?)", (comp_name,))
                    existing_row = cursor.fetchone()
                    comp_source = comp_info.get("source") or (
                        f"{comp_info.get('source_name')} ({comp_info.get('source_url')})"
                        if comp_info.get("source_name") and comp_info.get("source_url")
                        else comp_info.get("source_name")
                    )
                    if not existing_row:
                        c_id = str(uuid.uuid4())
                        c_tier = "Tier 1" if comp_name in ["Adobe", "Flipkart", "Amazon", "Google", "Microsoft"] else ("Startup" if comp_name == "Zoho" else "Enterprise")
                        c_ind = "Creative Media & Software" if comp_name == "Adobe" else ("E-Commerce & Supply Chain" if comp_name == "Flipkart" else ("SaaS & Business Software" if comp_name == "Zoho" else "IT Services & Consulting"))
                        wf = []
                        if comp_info.get("hiring_process"):
                            wf.append(comp_info.get("hiring_process")[:120])
                        if comp_info.get("technical_rounds"):
                            wf.append(comp_info.get("technical_rounds")[:120])
                        if comp_info.get("hr_rounds"):
                            wf.append(comp_info.get("hr_rounds")[:120])
                        if not wf:
                            wf = ["Online Assessment", "Technical Interview", "HR Discussion"]

                        tech_skills = comp_info.get("required_skills", []) or comp_info.get("frequent_topics", [])

                        cursor.execute("""
                            INSERT INTO company_profiles (
                                id, company_name, industry, website_url, careers_url, overview,
                                hiring_tier, hiring_workflow_json, primary_tech_stack_json,
                                typical_ctc_range, headquarters, source, source_name, source_url,
                                last_updated, verification_status, is_active
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                        """, (
                            c_id,
                            comp_name,
                            c_ind,
                            comp_info.get("source_url"),
                            comp_info.get("source_url"),
                            comp_info.get("overview"),
                            c_tier,
                            json.dumps(wf),
                            json.dumps(tech_skills),
                            "4.5 - 18 LPA" if c_tier == "Enterprise" else "15 - 35 LPA",
                            "India",
                            comp_source,
                            comp_info.get("source_name"),
                            comp_info.get("source_url"),
                            comp_info.get("last_updated"),
                            comp_info.get("verification_status", "verified")
                        ))
                        inserted += 1
                    else:
                        row_dict = dict(existing_row)
                        if not row_dict.get("last_updated") or not row_dict.get("source") or not row_dict.get("source_name"):
                            cursor.execute("""
                                UPDATE company_profiles
                                SET last_updated = COALESCE(NULLIF(last_updated, ''), ?),
                                    source = COALESCE(NULLIF(source, ''), ?),
                                    source_name = COALESCE(NULLIF(source_name, ''), ?),
                                    source_url = COALESCE(NULLIF(source_url, ''), ?)
                                WHERE id = ?
                            """, (
                                comp_info.get("last_updated"),
                                comp_source,
                                comp_info.get("source_name"),
                                comp_info.get("source_url"),
                                row_dict["id"],
                            ))
        except Exception as e:
            logger.debug(f"Optional seed from companies.json skipped: {e}")

        conn.commit()
    return inserted


def create_company_profile(
    company_name: str,
    industry: str = "Technology",
    website_url: Optional[str] = None,
    careers_url: Optional[str] = None,
    logo_url: Optional[str] = None,
    overview: Optional[str] = None,
    hiring_tier: str = "Tier 1",
    hiring_workflow: Optional[List[str]] = None,
    primary_tech_stack: Optional[List[str]] = None,
    typical_ctc_range: Optional[str] = None,
    headquarters: Optional[str] = None,
    eligibility: Optional[str] = None,
    notes: Optional[str] = None,
    author_id: Optional[str] = None,
    reason: Optional[str] = None,
    require_review: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Creates a new company recruitment profile and records version v1 (#2723).

    Raises:
        ValueError if name is blank or company already exists.
    """
    from utils.company_guide_versioning import (
        extract_company_snapshot,
        is_company_guide_review_enabled,
        record_company_guide_version,
    )

    name = (company_name or "").strip()
    if not name:
        raise ValueError("Company name is required.")

    tier = hiring_tier if hiring_tier in VALID_HIRING_TIERS else "Tier 1"
    workflow = hiring_workflow if isinstance(hiring_workflow, list) else []
    tech_stack = primary_tech_stack if isinstance(primary_tech_stack, list) else []

    review_required = (
        is_company_guide_review_enabled()
        if require_review is None
        else bool(require_review)
    )
    approval_status = "pending" if review_required else "approved"
    active_flag = 0 if review_required else 1

    comp_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    ver_record: Dict[str, Any] = {}

    with get_db_connection() as conn:
        ensure_company_profiles_table(conn)
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM company_profiles WHERE LOWER(company_name) = LOWER(?)", (name,))
        if cursor.fetchone():
            raise ValueError(f"Company profile for '{name}' already exists.")

        cursor.execute("""
            INSERT INTO company_profiles (
                id, company_name, industry, website_url, careers_url, logo_url,
                overview, hiring_tier, hiring_workflow_json, primary_tech_stack_json,
                typical_ctc_range, headquarters, eligibility, notes,
                is_active, approval_status, current_version, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
        """, (
            comp_id,
            name,
            (industry or "Technology").strip(),
            website_url,
            careers_url,
            logo_url,
            overview,
            tier,
            json.dumps(workflow),
            json.dumps(tech_stack),
            typical_ctc_range,
            headquarters,
            eligibility,
            notes,
            active_flag,
            approval_status,
            now,
            now
        ))
        snapshot = extract_company_snapshot({
            "company_name": name,
            "industry": (industry or "Technology").strip(),
            "website_url": website_url,
            "careers_url": careers_url,
            "logo_url": logo_url,
            "overview": overview,
            "hiring_tier": tier,
            "hiring_workflow": workflow,
            "primary_tech_stack": tech_stack,
            "typical_ctc_range": typical_ctc_range,
            "headquarters": headquarters,
            "eligibility": eligibility,
            "notes": notes,
            "is_active": bool(active_flag),
        })
        ver_record = record_company_guide_version(
            conn=conn,
            company_id=comp_id,
            company_name=name,
            snapshot=snapshot,
            author_id=(author_id or "").strip() or "admin",
            reason=(reason or "").strip() or "Initial company guide creation",
            change_type="create",
            status=approval_status,
        )
        conn.commit()

    created = get_company_profile_by_id(comp_id, include_unapproved=True)  # type: ignore
    if created:
        created["pending_review"] = review_required
        created["version"] = ver_record
    return created  # type: ignore


def update_company_profile(
    profile_id: str,
    updates: Dict[str, Any],
    author_id: Optional[str] = None,
    reason: Optional[str] = None,
    require_review: Optional[bool] = None,
) -> Optional[Dict[str, Any]]:
    """
    Updates an existing company profile and records a versioned audit entry (#2723).
    When review is enabled (`require_review=True` or feature flag/env), changes remain
    pending in `company_guide_versions` without modifying live student-facing data until approved.
    """
    from utils.company_guide_versioning import (
        extract_company_snapshot,
        is_company_guide_review_enabled,
        record_company_guide_version,
    )

    if not profile_id:
        return None

    allowed_fields = {
        "company_name", "industry", "website_url", "careers_url", "logo_url",
        "overview", "hiring_tier", "hiring_workflow", "primary_tech_stack",
        "typical_ctc_range", "headquarters", "is_active", "drive_date",
        "eligibility", "notes", "source_name", "source_url", "verification_status",
        "last_updated",
    }

    existing = get_company_profile_by_id(profile_id, include_unapproved=True)
    if not existing:
        return None

    filtered_updates: Dict[str, Any] = {}
    proposed_snapshot = extract_company_snapshot(existing)
    for k, v in updates.items():
        if k in allowed_fields:
            if k == "hiring_workflow":
                val_list = v if isinstance(v, list) else []
                filtered_updates["hiring_workflow_json"] = json.dumps(val_list)
                proposed_snapshot["hiring_workflow"] = val_list
            elif k == "primary_tech_stack":
                val_list = v if isinstance(v, list) else []
                filtered_updates["primary_tech_stack_json"] = json.dumps(val_list)
                proposed_snapshot["primary_tech_stack"] = val_list
            elif k == "hiring_tier":
                tier_val = v if v in VALID_HIRING_TIERS else "Tier 1"
                filtered_updates["hiring_tier"] = tier_val
                proposed_snapshot["hiring_tier"] = tier_val
            elif k == "company_name":
                if not str(v).strip():
                    raise ValueError("Company name cannot be empty.")
                clean_name = str(v).strip()
                filtered_updates["company_name"] = clean_name
                proposed_snapshot["company_name"] = clean_name
            else:
                filtered_updates[k] = v
                proposed_snapshot[k] = v

    if not filtered_updates:
        return existing

    review_required = (
        is_company_guide_review_enabled()
        if require_review is None
        else bool(require_review)
    )
    previous_snapshot = extract_company_snapshot(existing)
    clean_author = (author_id or "").strip() or "admin"
    clean_reason = (reason or "").strip() or "Company guide update"

    with get_db_connection() as conn:
        ensure_company_profiles_table(conn)
        ver_record = record_company_guide_version(
            conn=conn,
            company_id=profile_id,
            company_name=proposed_snapshot.get("company_name") or existing["company_name"],
            snapshot=proposed_snapshot,
            author_id=clean_author,
            reason=clean_reason,
            change_type="update",
            status="pending" if review_required else "approved",
            previous_snapshot=previous_snapshot,
        )

        if not review_required:
            filtered_updates["approval_status"] = "approved"
            filtered_updates["current_version"] = ver_record["version_number"]
            filtered_updates["updated_at"] = datetime.now(timezone.utc).isoformat()

            from utils.sql_safety import build_assignments_sql, build_update_sql

            assignments = build_assignments_sql(filtered_updates.keys())
            values = list(filtered_updates.values())
            values.append(profile_id)

            cursor = conn.cursor()
            cursor.execute(
                build_update_sql("company_profiles", assignments, "WHERE id = ?"),
                values,
            )

        conn.commit()

    if review_required:
        pending_view = dict(existing)
        pending_view["pending_review"] = True
        pending_view["pending_version"] = ver_record
        return pending_view

    updated = get_company_profile_by_id(profile_id, include_unapproved=True)
    if updated:
        updated["pending_review"] = False
        updated["version"] = ver_record
    return updated


def get_company_profile_by_id(
    profile_id: str,
    include_unapproved: bool = False,
) -> Optional[Dict[str, Any]]:
    """Fetches a company profile by unique primary ID (approved-only by default)."""
    with get_db_connection() as conn:
        ensure_company_profiles_table(conn)
        cursor = conn.cursor()
        query = "SELECT * FROM company_profiles WHERE id = ?"
        if not include_unapproved:
            query += " AND COALESCE(approval_status, 'approved') = 'approved'"
        cursor.execute(query, (profile_id,))
        row = cursor.fetchone()
        if not row:
            return None
        return _format_company_profile_row(row)


def get_company_profile_by_name(
    company_name: str,
    include_unapproved: bool = False,
) -> Optional[Dict[str, Any]]:
    """Fetches a company profile matching the company name (approved-only by default)."""
    if not company_name or not company_name.strip():
        return None
    with get_db_connection() as conn:
        ensure_company_profiles_table(conn)
        cursor = conn.cursor()
        query = "SELECT * FROM company_profiles WHERE LOWER(company_name) = LOWER(?)"
        if not include_unapproved:
            query += " AND COALESCE(approval_status, 'approved') = 'approved'"
        cursor.execute(query, (company_name.strip(),))
        row = cursor.fetchone()
        if not row:
            return None
        return _format_company_profile_row(row)


def list_company_profiles(
    search_query: Optional[str] = None,
    tier_filter: Optional[str] = None,
    industry_filter: Optional[str] = None,
    tech_filter: Optional[str] = None,
    process_query: Optional[str] = None,
    active_only: bool = True,
    include_unapproved: bool = False,
) -> List[Dict[str, Any]]:
    """Returns filtered enterprise company profiles (students only see approved records)."""
    with get_db_connection() as conn:
        ensure_company_profiles_table(conn)
        cursor = conn.cursor()
        query = "SELECT * FROM company_profiles WHERE 1=1"
        params: List[Any] = []

        if not include_unapproved:
            query += " AND COALESCE(approval_status, 'approved') = 'approved'"

        if active_only:
            query += " AND is_active = 1"

        if tier_filter and tier_filter.strip() and tier_filter.lower() != "all":
            query += " AND LOWER(hiring_tier) = LOWER(?)"
            params.append(tier_filter.strip())

        if industry_filter and industry_filter.strip() and industry_filter.lower() != "all":
            query += " AND LOWER(industry) LIKE ?"
            params.append(f"%{industry_filter.strip().lower()}%")

        if tech_filter and tech_filter.strip() and tech_filter.lower() != "all":
            query += " AND LOWER(primary_tech_stack_json) LIKE ?"
            params.append(f"%{tech_filter.strip().lower()}%")

        if process_query and process_query.strip() and process_query.lower() != "all":
            query += " AND (LOWER(hiring_workflow_json) LIKE ? OR LOWER(overview) LIKE ?)"
            pq = f"%{process_query.strip().lower()}%"
            params.extend([pq, pq])

        if search_query and search_query.strip():
            sq = f"%{search_query.strip().lower()}%"
            query += " AND (LOWER(company_name) LIKE ? OR LOWER(industry) LIKE ? OR LOWER(overview) LIKE ? OR LOWER(primary_tech_stack_json) LIKE ? OR LOWER(hiring_workflow_json) LIKE ?)"
            params.extend([sq, sq, sq, sq, sq])

        query += " ORDER BY company_name ASC"
        cursor.execute(query, params)
        rows = cursor.fetchall()
        return [_format_company_profile_row(r) for r in rows]


def get_distinct_hiring_tiers() -> List[str]:
    """Retrieves all distinct hiring tiers currently in the company profiles table."""
    with get_db_connection() as conn:
        ensure_company_profiles_table(conn)
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT hiring_tier FROM company_profiles WHERE is_active = 1 AND hiring_tier IS NOT NULL ORDER BY hiring_tier ASC")
        return [r[0] for r in cursor.fetchall() if r[0]]


def get_distinct_industries() -> List[str]:
    """Retrieves all distinct industries currently in the company profiles table."""
    with get_db_connection() as conn:
        ensure_company_profiles_table(conn)
        cursor = conn.cursor()
        cursor.execute("SELECT DISTINCT industry FROM company_profiles WHERE is_active = 1 AND industry IS NOT NULL ORDER BY industry ASC")
        return [r[0] for r in cursor.fetchall() if r[0]]


def get_distinct_tech_stacks() -> List[str]:
    """Retrieves common unique tech stack skills extracted across company profiles."""
    with get_db_connection() as conn:
        ensure_company_profiles_table(conn)
        cursor = conn.cursor()
        cursor.execute("SELECT primary_tech_stack_json FROM company_profiles WHERE is_active = 1")
        tech_set = set()
        for row in cursor.fetchall():
            try:
                skills = json.loads(row[0] or "[]")
                for s in skills:
                    if s and isinstance(s, str):
                        tech_set.add(s.strip())
            except Exception:
                continue
        return sorted(list(tech_set))


def archive_company_profile(profile_id: str) -> bool:
    """Soft-deletes a company profile by marking is_active = 0."""
    with get_db_connection() as conn:
        ensure_company_profiles_table(conn)
        cursor = conn.cursor()
        cursor.execute("UPDATE company_profiles SET is_active = 0, updated_at = ? WHERE id = ?", (
            datetime.now(timezone.utc).isoformat(),
            profile_id
        ))
        conn.commit()
        return cursor.rowcount > 0


def delete_company_profile_permanently(profile_id: str) -> bool:
    """Hard-deletes a company profile permanently from storage."""
    with get_db_connection() as conn:
        ensure_company_profiles_table(conn)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM company_profiles WHERE id = ?", (profile_id,))
        conn.commit()
        return cursor.rowcount > 0


def _format_company_profile_row(row: sqlite3.Row) -> Dict[str, Any]:
    """Helper to convert sqlite3.Row into structured profile dict."""
    d = dict(row)
    try:
        d["hiring_workflow"] = json.loads(d.get("hiring_workflow_json") or "[]")
    except Exception:
        d["hiring_workflow"] = []

    try:
        d["primary_tech_stack"] = json.loads(d.get("primary_tech_stack_json") or "[]")
    except Exception:
        d["primary_tech_stack"] = []

    d["is_active"] = bool(d.get("is_active", 1))
    return d


# ==============================================================================
# Company Hiring Guide Freshness, Source & Verification Enrichment
# ==============================================================================

def parse_last_updated_date(date_str: Optional[str]) -> Tuple[Optional[datetime], Optional[int]]:
    """
    Parses a last_updated date string (e.g. '2026-10-18', '2026-10') and calculates
    the age in days relative to current UTC time.
    Returns (parsed_datetime, age_in_days).
    """
    if not date_str or not str(date_str).strip():
        return None, None

    clean = str(date_str).strip()
    formats = [
        "%Y-%m-%d",
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d",
        "%Y-%m",
        "%d-%m-%Y",
        "%B %d, %Y",
        "%B %Y"
    ]
    for fmt in formats:
        try:
            dt = datetime.strptime(clean, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            age_days = (now - dt).days
            return dt, age_days
        except ValueError:
            continue

    return None, None


def format_last_updated_display(date_str: Optional[str]) -> str:
    """
    Formats last_updated into a friendly human-readable date (e.g. 'October 18, 2026').
    Falls back gracefully to 'Date unconfirmed' if missing or unparseable.
    """
    if not date_str or not str(date_str).strip():
        return "Date unconfirmed"

    dt, _ = parse_last_updated_date(date_str)
    if dt:
        return dt.strftime("%B %d, %Y")
    return str(date_str).strip()


def get_company_stale_months(stale_months: Optional[int] = None) -> int:
    """Returns the configured threshold (in months) before company profile data is flagged stale."""
    if stale_months is not None:
        return max(1, int(stale_months))
    env_val = os.getenv("COMPANY_DATA_STALE_MONTHS")
    if env_val is not None and str(env_val).strip():
        try:
            return max(1, int(str(env_val).strip()))
        except ValueError:
            pass
    return max(1, int(getattr(config, "COMPANY_DATA_STALE_MONTHS", 12)))


def is_hiring_guide_outdated(
    date_str: Optional[str],
    threshold_days: Optional[int] = None,
    stale_months: Optional[int] = None,
) -> bool:
    """
    Checks if a company hiring guide is outdated (older than configured months/days or date unconfirmed).
    """
    if not date_str or not str(date_str).strip():
        return True

    dt, age_days = parse_last_updated_date(date_str)
    if age_days is None:
        return True
    if threshold_days is None:
        months = get_company_stale_months(stale_months)
        threshold_days = max(1, round(months * 365 / 12))
    return age_days > threshold_days


def enrich_company_hiring_guide(
    company_name: str,
    raw_details: Optional[Dict[str, Any]],
    stale_months: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Enriches raw company hiring information with source metadata, verified vs. general guidance
    separation, freshness calculation, and graceful fallbacks for missing data.
    """
    if not isinstance(raw_details, dict):
        raw_details = {}

    d = dict(raw_details)
    configured_stale_months = get_company_stale_months(stale_months)

    # 1. Source Name, Source attribution & Source Link
    raw_source = d.get("source")
    raw_source_name = d.get("source_name")
    raw_source_url = d.get("source_url")

    if raw_source_name and str(raw_source_name).strip():
        source_name = str(raw_source_name).strip()
        source_is_default = False
    elif raw_source and str(raw_source).strip():
        source_name = str(raw_source).strip()
        source_is_default = False
    else:
        source_name = "Campus Placement Archives (Aggregated)"
        source_is_default = True

    # Validate external URL: must be http:// or https://
    source_url: Optional[str] = None
    if raw_source_url and isinstance(raw_source_url, str):
        trimmed_url = raw_source_url.strip()
        if trimmed_url.startswith("http://") or trimmed_url.startswith("https://"):
            source_url = trimmed_url

    if raw_source and str(raw_source).strip():
        source = str(raw_source).strip()
    elif not source_is_default and source_url:
        source = f"{source_name} ({source_url})"
    else:
        source = source_name

    # 2. Last Updated & Freshness Calculation
    raw_last_updated = d.get("last_updated")
    dt, age_days = parse_last_updated_date(raw_last_updated)
    last_updated_display = format_last_updated_display(raw_last_updated)
    is_outdated = is_hiring_guide_outdated(
        raw_last_updated,
        stale_months=configured_stale_months,
    )

    if not raw_last_updated or dt is None:
        freshness_status = "unconfirmed"
        freshness_label = "Date Unconfirmed"
        freshness_badge = "secondary"
        outdated_warning = "The last updated date is unconfirmed for this company guide. Hiring criteria may differ for the current recruitment season."
    elif is_outdated:
        month_word = "month" if configured_stale_months == 1 else "months"
        freshness_status = "outdated"
        freshness_label = "Stale / Needs Refresh"
        freshness_badge = "warning"
        outdated_warning = (
            f"This hiring guide was last updated on {last_updated_display} (over {configured_stale_months} {month_word} ago). "
            "Campus recruitment patterns and eligibility cutoffs may vary for the current season. "
            "Please cross-reference with the official company careers portal before applying."
        )
    else:
        freshness_status = "current"
        freshness_label = "Current Season"
        freshness_badge = "success"
        outdated_warning = None

    # 3. Verification Distinction
    is_verified = bool(d.get("is_verified") or d.get("verification_status") == "verified")
    verification_status = "verified" if is_verified else "general_guidance"
    verification_badge = "Verified Hiring Criteria" if is_verified else "General Preparation Suggestions"
    verified_by = d.get("verified_by") or ("Campus Placement Cell & Industry Archives" if is_verified else None)

    # 4. Structured Division between Verified Criteria and Preparation Suggestions
    verified_info = {
        "eligibility": d.get("eligibility") or "Eligibility criteria not officially specified. Consult your college placement cell for current cutoffs.",
        "hiring_process": d.get("hiring_process") or "Hiring process stages currently undergoing season update.",
        "technical_rounds": d.get("technical_rounds") or "Technical round details currently being updated.",
        "hr_rounds": d.get("hr_rounds") or "HR and cultural evaluation details not specified.",
        "source": source,
        "source_name": source_name,
        "source_url": source_url,
        "last_updated": last_updated_display,
        "verified_by": verified_by,
        "is_verified": is_verified,
        "is_outdated": is_outdated,
    }

    general_suggestions = {
        "frequent_topics": d.get("frequent_topics") or [],
        "required_skills": d.get("required_skills") or [],
        "prep_tips": d.get("prep_tips") or "Review standard computer science fundamentals and practice coding problems.",
        "disclaimer": "Preparation tips and frequent topics represent aggregated interview experiences and community-guided suggestions; company assessment patterns may evolve per recruitment cycle.",
        "is_general_guidance": True,
    }

    # Update dictionary with enriched values while keeping all existing keys
    d["company_name"] = company_name
    d["source"] = source
    d["source_name"] = source_name
    d["source_url"] = source_url
    d["source_is_default"] = source_is_default
    d["last_updated"] = raw_last_updated or "Not specified"
    d["last_updated_display"] = last_updated_display
    d["age_days"] = age_days
    d["stale_threshold_months"] = configured_stale_months
    d["is_outdated"] = is_outdated
    d["freshness_status"] = freshness_status
    d["freshness_label"] = freshness_label
    d["freshness_badge"] = freshness_badge
    d["outdated_warning"] = outdated_warning
    d["is_verified"] = is_verified
    d["verification_status"] = verification_status
    d["verification_badge"] = verification_badge
    d["verified_by"] = verified_by
    d["verified_info"] = verified_info
    d["general_suggestions"] = general_suggestions
    d["assessment"] = normalize_assessment_pattern(raw_details.get("assessment"), default_source_name=source_name)

    return d


def load_company_assessment_lookup(companies_file: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    """Load normalized `assessment` blocks keyed by lowercased company name from `data/companies.json`."""
    target_path = companies_file or (Path(config.BASE_DIR) / "data" / "companies.json")
    return _load_assessment_lookup(target_path)


# ============================================================================
# USER COMPANY PROFILE SUGGESTION & REVIEW SYSTEM (#450)
# ============================================================================

def _normalize_string_list(data: Any) -> List[str]:
    """Helper to parse a list, comma-separated, or newline-separated string into List[str]."""
    if not data:
        return []
    if isinstance(data, list):
        return [str(item).strip() for item in data if str(item).strip()]
    if isinstance(data, str):
        # Support both comma-separated and newline-separated inputs
        raw_items = [line for line in data.replace("\r", "\n").split("\n")]
        results = []
        for line in raw_items:
            for part in line.split(","):
                cleaned = part.strip()
                if cleaned and cleaned not in results:
                    results.append(cleaned)
        return results
    return []


def create_company_suggestion(
    company_name: str,
    suggestion_type: str = "new",
    target_company_id: Optional[str] = None,
    existing_company_name: Optional[str] = None,
    industry: Optional[str] = None,
    website_url: Optional[str] = None,
    careers_url: Optional[str] = None,
    hiring_tier: Optional[str] = None,
    hiring_workflow: Optional[Any] = None,
    primary_tech_stack: Optional[Any] = None,
    typical_ctc_range: Optional[str] = None,
    headquarters: Optional[str] = None,
    overview: Optional[str] = None,
    notes: Optional[str] = None,
    submitter_name: Optional[str] = None,
    submitter_email: Optional[str] = None,
    submitter_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Submits a user suggestion for a new company profile or an update to an existing profile (#450).
    Suggestions are initially unverified (status='pending') and must be reviewed by maintainers.
    """
    name = (company_name or "").strip()
    if not name:
        raise ValueError("Company name is required.")

    stype = str(suggestion_type or "new").strip().lower()
    if stype not in ("new", "update"):
        stype = "new"

    # For update suggestions, verify target company context
    target_id = (target_company_id or "").strip() or None
    existing_name = (existing_company_name or "").strip() or None

    if stype == "update":
        if target_id:
            existing = get_company_profile_by_id(target_id)
            if existing:
                existing_name = existing.get("company_name", existing_name)
        elif existing_name:
            existing = get_company_profile_by_name(existing_name)
            if existing:
                target_id = existing.get("id")

    workflow_list = _normalize_string_list(hiring_workflow)
    tech_stack_list = _normalize_string_list(primary_tech_stack)

    # Sanitize tier
    tier = (hiring_tier or "Tier 1").strip()
    if tier not in VALID_HIRING_TIERS and tier:
        tier = tier if len(tier) <= 50 else "Tier 1"

    suggestion_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    with get_db_connection() as conn:
        ensure_company_profile_suggestions_table(conn)
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO company_profile_suggestions (
                id, company_name, suggestion_type, target_company_id, existing_company_name,
                industry, website_url, careers_url, hiring_tier, hiring_workflow_json,
                primary_tech_stack_json, typical_ctc_range, headquarters, overview, notes,
                submitter_name, submitter_email, submitter_id, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
        """, (
            suggestion_id,
            name,
            stype,
            target_id,
            existing_name,
            (industry or "Technology").strip(),
            (website_url or "").strip() or None,
            (careers_url or "").strip() or None,
            tier or "Tier 1",
            json.dumps(workflow_list),
            json.dumps(tech_stack_list),
            (typical_ctc_range or "").strip() or None,
            (headquarters or "").strip() or None,
            (overview or "").strip() or None,
            (notes or "").strip() or None,
            (submitter_name or "Anonymous Student").strip() or "Anonymous Student",
            (submitter_email or "").strip() or None,
            (submitter_id or "default_student").strip() or "default_student",
            now_iso,
            now_iso,
        ))
        conn.commit()

    logger.info(f"Recorded company profile suggestion '{suggestion_id}' ({stype}) for '{name}'")
    return get_company_suggestion_by_id(suggestion_id) or {}


def get_company_suggestion_by_id(suggestion_id: str) -> Optional[Dict[str, Any]]:
    """Fetches a company suggestion by ID, attaching verified target profile data if it is an update request."""
    if not suggestion_id:
        return None

    with get_db_connection() as conn:
        ensure_company_profile_suggestions_table(conn)
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM company_profile_suggestions WHERE id = ?", (suggestion_id.strip(),))
        row = cursor.fetchone()
        if not row:
            return None

        d = dict(row)
        try:
            d["hiring_workflow"] = json.loads(d.get("hiring_workflow_json") or "[]")
        except Exception:
            d["hiring_workflow"] = []
        try:
            d["primary_tech_stack"] = json.loads(d.get("primary_tech_stack_json") or "[]")
        except Exception:
            d["primary_tech_stack"] = []

        # If update request, attach current verified company data for side-by-side comparison
        target_id = d.get("target_company_id")
        existing_name = d.get("existing_company_name") or d.get("company_name")
        verified_profile = None
        if target_id:
            verified_profile = get_company_profile_by_id(target_id)
        elif existing_name and d.get("suggestion_type") == "update":
            verified_profile = get_company_profile_by_name(existing_name)
        d["current_verified_profile"] = verified_profile

        return d


def list_company_suggestions(
    status: Optional[str] = None,
    suggestion_type: Optional[str] = None,
    limit: int = 100
) -> List[Dict[str, Any]]:
    """
    Lists company suggestions for maintainers/reviewers (#450).
    Allows filtering by status ('pending', 'approved', 'rejected', or 'all') and suggestion_type ('new', 'update').
    """
    with get_db_connection() as conn:
        ensure_company_profile_suggestions_table(conn)
        cursor = conn.cursor()

        conditions = []
        params: List[Any] = []

        if status and status.lower() not in ("all", "any"):
            conditions.append("LOWER(status) = LOWER(?)")
            params.append(status.strip())

        if suggestion_type and suggestion_type.lower() not in ("all", "any"):
            conditions.append("LOWER(suggestion_type) = LOWER(?)")
            params.append(suggestion_type.strip())

        from utils.sql_safety import build_select_sql, build_where_sql

        where_clause = build_where_sql(conditions)
        query = build_select_sql(
            "company_profile_suggestions",
            where_sql=where_clause,
            order_by_sql="ORDER BY created_at DESC",
            limit_sql="LIMIT ?",
        )
        params.append(max(int(limit), 1))

        cursor.execute(query, tuple(params))
        rows = cursor.fetchall()

        results = []
        for r in rows:
            d = dict(r)
            try:
                d["hiring_workflow"] = json.loads(d.get("hiring_workflow_json") or "[]")
            except Exception:
                d["hiring_workflow"] = []
            try:
                d["primary_tech_stack"] = json.loads(d.get("primary_tech_stack_json") or "[]")
            except Exception:
                d["primary_tech_stack"] = []

            # If update request, link existing company profile
            if d.get("suggestion_type") == "update":
                t_id = d.get("target_company_id")
                e_name = d.get("existing_company_name") or d.get("company_name")
                if t_id:
                    d["current_verified_profile"] = get_company_profile_by_id(t_id)
                elif e_name:
                    d["current_verified_profile"] = get_company_profile_by_name(e_name)
                else:
                    d["current_verified_profile"] = None
            else:
                d["current_verified_profile"] = None

            results.append(d)

        return results


def approve_company_suggestion(
    suggestion_id: str,
    moderator_notes: str = "",
    moderated_by: str = "admin"
) -> Dict[str, Any]:
    """
    Approves a company suggestion and applies it to the verified company directory (#450).
    - If new: creates the company profile or updates if already existing.
    - If update: updates the target company profile with the suggested fields.
    - Marks suggestion as 'approved' with moderator audit notes.
    """
    suggestion = get_company_suggestion_by_id(suggestion_id)
    if not suggestion:
        raise ValueError(f"Suggestion '{suggestion_id}' not found.")

    now_iso = datetime.now(timezone.utc).isoformat()

    # Apply to company_profiles
    if suggestion.get("suggestion_type") == "new":
        comp_name = suggestion["company_name"].strip()
        existing = get_company_profile_by_name(comp_name, include_unapproved=True)
        if existing:
            # Update existing profile
            update_company_profile(existing["id"], {
                "industry": suggestion.get("industry") or existing.get("industry"),
                "website_url": suggestion.get("website_url") or existing.get("website_url"),
                "careers_url": suggestion.get("careers_url") or existing.get("careers_url"),
                "overview": suggestion.get("overview") or existing.get("overview"),
                "hiring_tier": suggestion.get("hiring_tier") or existing.get("hiring_tier"),
                "hiring_workflow": suggestion.get("hiring_workflow") or existing.get("hiring_workflow"),
                "primary_tech_stack": suggestion.get("primary_tech_stack") or existing.get("primary_tech_stack"),
                "typical_ctc_range": suggestion.get("typical_ctc_range") or existing.get("typical_ctc_range"),
                "headquarters": suggestion.get("headquarters") or existing.get("headquarters"),
            }, author_id=moderated_by, reason=moderator_notes or f"Approved company suggestion {suggestion_id}", require_review=False)
        else:
            # Insert brand new verified company profile
            create_company_profile(
                company_name=comp_name,
                industry=suggestion.get("industry") or "Technology",
                website_url=suggestion.get("website_url"),
                careers_url=suggestion.get("careers_url"),
                overview=suggestion.get("overview") or f"{comp_name} campus recruitment hiring profile.",
                hiring_tier=suggestion.get("hiring_tier") or "Tier 1",
                hiring_workflow=suggestion.get("hiring_workflow") or [],
                primary_tech_stack=suggestion.get("primary_tech_stack") or [],
                typical_ctc_range=suggestion.get("typical_ctc_range"),
                headquarters=suggestion.get("headquarters"),
                author_id=moderated_by,
                reason=moderator_notes or f"Approved new company suggestion {suggestion_id}",
                require_review=False,
            )
    else:
        # Update request
        target_id = suggestion.get("target_company_id")
        target_name = suggestion.get("existing_company_name") or suggestion.get("company_name")
        target_profile = None
        if target_id:
            target_profile = get_company_profile_by_id(target_id)
        if not target_profile and target_name:
            target_profile = get_company_profile_by_name(target_name)

        if target_profile:
            updates = {}
            for field in ["industry", "website_url", "careers_url", "overview", "hiring_tier",
                          "typical_ctc_range", "headquarters"]:
                if suggestion.get(field):
                    updates[field] = suggestion[field]
            if suggestion.get("hiring_workflow"):
                updates["hiring_workflow"] = suggestion["hiring_workflow"]
            if suggestion.get("primary_tech_stack"):
                updates["primary_tech_stack"] = suggestion["primary_tech_stack"]

            if updates:
                update_company_profile(
                    target_profile["id"],
                    updates,
                    author_id=moderated_by,
                    reason=moderator_notes or f"Approved update suggestion {suggestion_id}",
                    require_review=False,
                )
                try:
                    from utils.company_watchlist_service import CompanyWatchlistService
                    CompanyWatchlistService().notify_followers_of_change(
                        company_id=target_profile["id"],
                        company_name=target_profile.get("company_name", "Company"),
                        change_type="profile_update",
                        change_summary=f"{target_profile.get('company_name', 'Company')} updated their hiring profile and recruitment criteria.",
                        details={"updated_fields": list(updates.keys())}
                    )
                except Exception:
                    pass

    # Update suggestion status
    with get_db_connection() as conn:
        ensure_company_profile_suggestions_table(conn)
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE company_profile_suggestions
            SET status = 'approved',
                moderator_notes = ?,
                moderated_by = ?,
                moderated_at = ?,
                updated_at = ?
            WHERE id = ?
        """, (
            moderator_notes.strip() if moderator_notes else "Approved by maintainer",
            moderated_by,
            now_iso,
            now_iso,
            suggestion_id
        ))
        conn.commit()

    logger.info(f"Approved company profile suggestion '{suggestion_id}' by {moderated_by}")
    return get_company_suggestion_by_id(suggestion_id) or {}


def reject_company_suggestion(
    suggestion_id: str,
    moderator_notes: str = "",
    moderated_by: str = "admin"
) -> Dict[str, Any]:
    """Rejects a company suggestion with moderator explanation (#450)."""
    suggestion = get_company_suggestion_by_id(suggestion_id)
    if not suggestion:
        raise ValueError(f"Suggestion '{suggestion_id}' not found.")

    now_iso = datetime.now(timezone.utc).isoformat()
    with get_db_connection() as conn:
        ensure_company_profile_suggestions_table(conn)
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE company_profile_suggestions
            SET status = 'rejected',
                moderator_notes = ?,
                moderated_by = ?,
                moderated_at = ?,
                updated_at = ?
            WHERE id = ?
        """, (
            moderator_notes.strip() if moderator_notes else "Rejected by maintainer",
            moderated_by,
            now_iso,
            now_iso,
            suggestion_id
        ))
        conn.commit()

    logger.info(f"Rejected company profile suggestion '{suggestion_id}' by {moderated_by}")
    return get_company_suggestion_by_id(suggestion_id) or {}


def get_suggestion_stats() -> Dict[str, int]:
    """Returns aggregated counts of pending, approved, and rejected suggestions (#450)."""
    with get_db_connection() as conn:
        ensure_company_profile_suggestions_table(conn)
        cursor = conn.cursor()
        cursor.execute("SELECT status, COUNT(*) FROM company_profile_suggestions GROUP BY status")
        counts = {str(r[0]).lower(): int(r[1]) for r in cursor.fetchall()}
        pending = counts.get("pending", 0)
        approved = counts.get("approved", 0)
        rejected = counts.get("rejected", 0)
        return {
            "pending": pending,
            "approved": approved,
            "rejected": rejected,
            "total": pending + approved + rejected,
        }
