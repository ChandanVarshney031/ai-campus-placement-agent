"""Internship Relevance Score & Skill Gap Analysis Service.

Deterministic, explainable decision-support engine that compares internship
requirements against a student's existing resume analysis, explicitly declared
skills, or selected career role.

Design principles:
- Reuses existing authoritative utilities and datasets:
  - ``utils.skill_alias_service`` (``data/skill_aliases.json``)
  - ``utils.required_preferred_skills.classify_jd_skills_required_vs_preferred``
  - ``utils.negated_skill_filter.extract_claimed_skills_excluding_negations``
  - ``utils.job_feed_service.JobFeedService`` (``data/campus_jobs.json``)
  - ``data/learning_resources.json``
  - ``analyses`` table (zero duplicate resume parsing or storage)
- Never claims selection probability or blocks applications for low scores.
- Transparently redistributes weights when optional categories (e.g., preferred
  skills or project evidence) have no data instead of penalizing students.
- Student-isolated in-memory cache invalidated by profile, resume version,
  internship requirement fingerprint, or algorithm version changes.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import config
from db.connection import create_connection
from utils.job_dedup_expiration import process_jobs_feed_with_expiration_and_dedup
from utils.job_feed_service import JobFeedService, extract_job_filter_metadata
from utils.negated_skill_filter import extract_claimed_skills_excluding_negations
from utils.required_preferred_skills import classify_jd_skills_required_vs_preferred
from utils.skill_alias_service import get_canonical_skill, normalize_skill_token
from utils.utc_datetime import utc_now_iso

logger = logging.getLogger(__name__)

ALGORITHM_VERSION = "1.0.0"
DISCLAIMER_TEXT = (
    "The score represents the estimated alignment between your available skills "
    "and this internship's requirements. It does not represent your probability "
    "of selection."
)

BASE_WEIGHTS: Dict[str, float] = {
    "required_skills": 0.60,
    "preferred_skills": 0.20,
    "role_alignment": 0.10,
    "project_evidence": 0.10,
}

# Controlled technical vocabulary for safe free-text extraction (never treats random prose as skills)
TECH_CATEGORIES: Dict[str, Tuple[str, ...]] = {
    "programming_languages": (
        "Python", "JavaScript", "TypeScript", "Java", "C++", "C#", "C", "Go", "Rust",
        "Ruby", "PHP", "Kotlin", "Swift", "Scala", "R", "SQL", "Bash", "HTML", "CSS",
    ),
    "frameworks_libraries": (
        "React", "Next.js", "Vue", "Angular", "Node.js", "Express.js", "Flask",
        "Django", "FastAPI", "Spring Boot", "Tailwind CSS", "Bootstrap", "PyTorch",
        "TensorFlow", "Scikit-learn", "Pandas", "NumPy", "GraphQL", "REST APIs",
    ),
    "databases": (
        "PostgreSQL", "MySQL", "SQLite", "MongoDB", "Redis", "Oracle",
        "Elasticsearch", "DynamoDB", "Firebase", "NoSQL", "DBMS",
    ),
    "dev_tools": (
        "Git", "GitHub", "GitHub Actions", "GitLab", "Docker", "Kubernetes", "AWS",
        "Azure", "GCP", "Linux", "CI/CD", "Jenkins", "Terraform", "Postman",
        "VS Code", "Jira", "Prometheus", "Grafana", "Nginx",
    ),
    "cs_concepts": (
        "Data Structures", "Algorithms", "System Design", "Object-Oriented Design",
        "Microservices", "Distributed Systems", "Cloud Architecture", "Machine Learning",
        "Deep Learning", "API Design", "Testing", "Unit Testing", "Security",
    ),
}

_ALL_KNOWN_SKILLS: Tuple[str, ...] = tuple(
    skill for skills in TECH_CATEGORIES.values() for skill in skills
)

_SKILL_TO_CATEGORY: Dict[str, str] = {
    get_canonical_skill(skill).lower(): cat
    for cat, skills in TECH_CATEGORIES.items()
    for skill in skills
}

# Strict non-equivalence guardrails (canonical lowercase pairs)
_NON_EQUIVALENT_PAIRS: Set[frozenset] = {
    frozenset({"python", "java"}),
    frozenset({"java", "javascript"}),
    frozenset({"mysql", "mongodb"}),
    frozenset({"mysql", "postgresql"}),
    frozenset({"html", "react"}),
    frozenset({"c", "c++"}),
    frozenset({"c", "c#"}),
    frozenset({"c++", "c#"}),
    frozenset({"c", "css"}),
}

_PRACTICE_PROJECTS: Dict[str, str] = {
    "Docker": "Containerize a Flask or FastAPI service with a multi-stage Dockerfile and docker-compose.",
    "AWS": "Deploy a small REST API on AWS EC2 or Elastic Beanstalk with health checks and IAM basics.",
    "CI/CD": "Create a GitHub Actions workflow that runs lint, pytest, and Docker build checks on push.",
    "GitHub Actions": "Automate unit tests and formatting checks on pull requests with GitHub Actions.",
    "Redis": "Add response caching and simple rate limiting to an API endpoint using Redis.",
    "Kubernetes": "Write Deployment and Service YAML manifests and run a web service on Minikube or Kind.",
    "PostgreSQL": "Migrate a SQLite schema to PostgreSQL with parameterized queries and B-tree indexes.",
    "FastAPI": "Build a typed CRUD API with Pydantic validation and automatic OpenAPI docs in FastAPI.",
    "Flask": "Build a blueprint-structured REST API with session auth and pytest route tests in Flask.",
    "React": "Create a responsive search-and-filter interface using React hooks and accessible form controls.",
    "TypeScript": "Convert a small JavaScript API client module to strict TypeScript interfaces.",
    "GraphQL": "Expose a read-only GraphQL schema over an existing relational data model.",
    "System Design": "Draft a 1-page design doc covering API schema, caching, bottlenecks, and trade-offs.",
    "REST APIs": "Design versioned REST endpoints with validation, pagination, and proper HTTP status codes.",
}

_ROLE_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "backend": ("backend", "api", "server", "systems", "platform", "flask", "fastapi", "django", "spring", "node"),
    "frontend": ("frontend", "front-end", "ui", "react", "angular", "vue", "typescript", "web"),
    "fullstack": ("full stack", "fullstack", "full-stack", "sde", "software engineer", "software development"),
    "data": ("data", "ml", "machine learning", "ai", "analytics", "science", "research", "analyst"),
    "devops": ("devops", "cloud", "sre", "infrastructure", "kubernetes", "docker", "platform"),
}

_CACHE_MAX_SIZE = 256
_MATCH_CACHE: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
_CACHE_LOCK = threading.Lock()
_LEARNING_RESOURCES_CACHE: Optional[Dict[str, List[Dict[str, Any]]]] = None


def clear_relevance_cache() -> None:
    """Clear the student-isolated relevance cache (useful in tests or refreshes)."""
    with _CACHE_LOCK:
        _MATCH_CACHE.clear()


def _load_learning_resources() -> Dict[str, List[Dict[str, Any]]]:
    global _LEARNING_RESOURCES_CACHE
    if _LEARNING_RESOURCES_CACHE is not None:
        return _LEARNING_RESOURCES_CACHE
    path = Path(config.BASE_DIR) / "data" / "learning_resources.json"
    if not path.exists():
        _LEARNING_RESOURCES_CACHE = {}
        return _LEARNING_RESOURCES_CACHE
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        res = raw.get("resources", {}) if isinstance(raw, dict) else {}
        _LEARNING_RESOURCES_CACHE = {
            get_canonical_skill(k).lower(): v for k, v in res.items() if isinstance(v, list)
        }
    except Exception as exc:
        logger.warning("Could not load learning_resources.json: %s", exc)
        _LEARNING_RESOURCES_CACHE = {}
    return _LEARNING_RESOURCES_CACHE


def _get_resources_for_skill(canonical_skill: str) -> List[Dict[str, Any]]:
    catalog = _load_learning_resources()
    items = catalog.get(canonical_skill.lower(), [])
    return [
        {
            "title": str(item.get("title", "")),
            "link": str(item.get("link", "")),
            "type": str(item.get("type", "resource")),
            "estimated_hours": item.get("estimated_hours"),
        }
        for item in items[:2]
        if item.get("title")
    ]


def normalize_skill(raw_skill: Any) -> Dict[str, str]:
    """Normalize a skill via ``data/skill_aliases.json`` while recording match metadata."""
    cleaned = str(raw_skill or "").strip()
    if not cleaned:
        return {"raw": "", "canonical": "", "key": "", "category": "other_technical"}
    canonical = get_canonical_skill(cleaned)
    # Explicit override for common spacing variant not always present in JSON
    lower_tok = normalize_skill_token(cleaned)
    if lower_tok == "git hub":
        canonical = get_canonical_skill("github")
    elif lower_tok in {"ci cd", "cicd"}:
        canonical = get_canonical_skill("ci/cd")
    key = canonical.lower()
    return {
        "raw": cleaned,
        "canonical": canonical,
        "key": key,
        "category": _SKILL_TO_CATEGORY.get(key, "other_technical"),
    }


def match_skill_pair(student_skill_raw: str, required_skill_raw: str) -> Optional[Dict[str, str]]:
    """Return match explanation if two skills match by exact or validated alias; else ``None``.

    Explicitly prevents false equivalences (e.g., Java vs JavaScript, MySQL vs MongoDB).
    """
    s_norm = normalize_skill(student_skill_raw)
    r_norm = normalize_skill(required_skill_raw)
    if not s_norm["key"] or not r_norm["key"]:
        return None
    if frozenset({s_norm["key"], r_norm["key"]}) in _NON_EQUIVALENT_PAIRS:
        return None
    if s_norm["key"] != r_norm["key"]:
        return None
    exact = s_norm["raw"].strip().lower() == r_norm["raw"].strip().lower()
    return {
        "canonical_skill": r_norm["canonical"],
        "matched_via": "exact" if exact else "alias",
        "student_token": s_norm["raw"],
        "requirement_token": r_norm["raw"],
        "explanation": (
            f"Exact match on {r_norm['canonical']}."
            if exact
            else f"Matched '{s_norm['raw']}' to '{r_norm['raw']}' via canonical skill alias '{r_norm['canonical']}'."
        ),
    }


def _extract_skills_from_free_text(text: str) -> List[str]:
    """Extract only validated technical skills from free text (no arbitrary prose)."""
    if not text or not text.strip():
        return []
    found: List[str] = []
    seen: Set[str] = set()
    # Match longest skill tokens first so C++ beats C, JavaScript beats Java, etc.
    candidates = sorted(_ALL_KNOWN_SKILLS, key=len, reverse=True)
    for skill in candidates:
        escaped = re.escape(skill)
        pattern = re.compile(rf"(?<![A-Za-z0-9_+#]){escaped}(?![A-Za-z0-9_+#])", re.IGNORECASE)
        if pattern.search(text):
            canon = normalize_skill(skill)
            if canon["key"] and canon["key"] not in seen:
                seen.add(canon["key"])
                found.append(canon["canonical"])
    # Also detect common aliases in free text (JS, Postgres, ReactJS, Mongo, Node)
    alias_checks = [
        (r"(?<![A-Za-z0-9_])js(?![A-Za-z0-9_])", "JavaScript"),
        (r"(?<![A-Za-z0-9_])reactjs(?![A-Za-z0-9_])", "React"),
        (r"(?<![A-Za-z0-9_])postgres(?![A-Za-z0-9_])", "PostgreSQL"),
        (r"(?<![A-Za-z0-9_])mongo(?![A-Za-z0-9_])", "MongoDB"),
        (r"(?<![A-Za-z0-9_])nodejs(?![A-Za-z0-9_])", "Node.js"),
        (r"(?<![A-Za-z0-9_])git\s+hub(?![A-Za-z0-9_])", "GitHub"),
        (r"(?<![A-Za-z0-9_])rest\s*apis?(?![A-Za-z0-9_])", "REST APIs"),
    ]
    for pat, canon_name in alias_checks:
        if re.search(pat, text, re.IGNORECASE):
            key = canon_name.lower()
            if key not in seen:
                seen.add(key)
                found.append(canon_name)
    return found


def _dedupe_canonical(skills: Iterable[str]) -> List[str]:
    result: List[str] = []
    seen: Set[str] = set()
    for s in skills or []:
        norm = normalize_skill(s)
        if norm["key"] and norm["key"] not in seen:
            seen.add(norm["key"])
            result.append(norm["canonical"])
    return result


def _categorize_skills(skills: Iterable[str]) -> Dict[str, List[str]]:
    buckets: Dict[str, List[str]] = {
        "programming_languages": [],
        "frameworks_libraries": [],
        "databases": [],
        "dev_tools": [],
        "cs_concepts": [],
        "other_technical": [],
    }
    for skill in _dedupe_canonical(skills):
        cat = _SKILL_TO_CATEGORY.get(skill.lower(), "other_technical")
        buckets[cat].append(skill)
    return {k: v for k, v in buckets.items() if v}


def _extract_responsibilities(description: str) -> List[str]:
    lines = [ln.strip(" -*\t") for ln in (description or "").splitlines() if ln.strip()]
    resp_lines: List[str] = []
    in_resp = False
    for line in lines:
        low = line.lower()
        if "responsibilit" in low:
            in_resp = True
            continue
        if in_resp and any(hdr in low for hdr in ("required", "preferred", "qualif", "eligib")):
            in_resp = False
            continue
        if in_resp and len(line) >= 6:
            resp_lines.append(line[:200])
    if not resp_lines and description:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", description.strip()) if len(s.strip()) > 15]
        resp_lines = sentences[:3]
    return resp_lines[:6]


def _extract_education_and_eligibility(listing: Dict[str, Any]) -> Tuple[List[str], List[Dict[str, str]]]:
    desc = str(listing.get("description") or "")
    education: List[str] = []
    for pat, label in (
        (r"\bb\.?\s?tech\b|\bb\.?\s?e\.?\b", "B.Tech / B.E."),
        (r"\bm\.?\s?tech\b|\bm\.?\s?s\.?\b", "M.Tech / M.S."),
        (r"\bbca\b|\bmca\b", "BCA / MCA"),
        (r"\bcomputer science\b|\bcs\b|\bit\b", "CS / IT or related branch"),
    ):
        if re.search(pat, desc, re.IGNORECASE) and label not in education:
            education.append(label)

    items: List[Dict[str, str]] = []
    batch = str(listing.get("batch_eligibility") or "").strip()
    if batch and batch.lower() not in {"not specified", "open"}:
        items.append({"type": "batch_eligibility", "tier": "mandatory", "label": f"Batch: {batch}"})
    else:
        items.append({"type": "batch_eligibility", "tier": "unavailable", "label": "Batch eligibility not specified."})

    location = str(listing.get("location") or "").strip()
    work_mode = str(listing.get("work_mode") or "").strip()
    if location and work_mode and work_mode.lower() not in {"not specified"}:
        items.append({"type": "location", "tier": "mandatory" if "on-site" in work_mode.lower() else "preferred", "label": f"{location} ({work_mode})"})
    elif location:
        items.append({"type": "location", "tier": "preferred", "label": f"Location: {location}"})
    else:
        items.append({"type": "location", "tier": "unavailable", "label": "Location restrictions not specified."})

    duration = str(listing.get("duration") or "").strip()
    if duration and duration.lower() not in {"not specified"}:
        items.append({"type": "duration", "tier": "mandatory", "label": f"Duration: {duration}"})
    else:
        items.append({"type": "duration", "tier": "unavailable", "label": "Internship duration not specified."})

    deadline = str(listing.get("deadline") or "").strip()
    if deadline and deadline.lower() not in {"not specified", "open"}:
        items.append({"type": "deadline", "tier": "mandatory", "label": f"Deadline: {deadline}"})
    else:
        items.append({"type": "deadline", "tier": "unavailable", "label": "Application deadline not confirmed."})

    exp = str(listing.get("experience_level") or "").strip()
    if exp:
        items.append({"type": "experience", "tier": "preferred", "label": f"Experience level: {exp}"})

    for edu in education:
        items.append({"type": "education", "tier": "mandatory", "label": f"Qualification: {edu}"})

    return education, items


def extract_internship_requirements(listing: Dict[str, Any]) -> Dict[str, Any]:
    """Extract separated required/preferred skills, categories, responsibilities, and eligibility."""
    desc = str(listing.get("description") or "")
    raw_req = listing.get("required_skills") or []
    raw_pref = listing.get("preferred_skills") or []

    if raw_req or raw_pref:
        required_skills = _dedupe_canonical(raw_req)
        req_keys = {s.lower() for s in required_skills}
        preferred_skills = [s for s in _dedupe_canonical(raw_pref) if s.lower() not in req_keys]
    else:
        detected = _extract_skills_from_free_text(desc)
        classified = classify_jd_skills_required_vs_preferred(desc, detected)
        required_skills = _dedupe_canonical(
            list(classified["required_skills"]) + list(classified["uncertain_skills"])
        )
        req_keys = {s.lower() for s in required_skills}
        preferred_skills = [
            s for s in _dedupe_canonical(classified["preferred_skills"]) if s.lower() not in req_keys
        ]

    education, eligibility_items = _extract_education_and_eligibility(listing)
    responsibilities = _extract_responsibilities(desc)

    return {
        "required_skills": required_skills,
        "preferred_skills": preferred_skills,
        "required_by_category": _categorize_skills(required_skills),
        "preferred_by_category": _categorize_skills(preferred_skills),
        "experience_required": str(listing.get("experience_level") or "Not specified"),
        "education_qualifications": education,
        "responsibilities": responsibilities,
        "eligibility_items": eligibility_items,
    }


def _extract_section_strings(
    primary: Dict[str, Any],
    fallback: Dict[str, Any],
    keys: Tuple[str, ...],
    item_fields: Tuple[str, ...] = ("title", "name", "description"),
    max_len: int = 220,
) -> List[str]:
    out: List[str] = []
    for key in keys:
        vals = primary.get(key) or fallback.get(key)
        if not isinstance(vals, list):
            continue
        for item in vals[:10]:
            if isinstance(item, dict):
                txt = str(next((item.get(f) for f in item_fields if item.get(f)), "")).strip()
            else:
                txt = str(item).strip()
            if txt:
                out.append(txt[:max_len])
    return out


def _collect_skills_from_analysis(results: Dict[str, Any]) -> Tuple[List[Dict[str, str]], List[str], List[str], List[str]]:
    """Extract skills (with provenance), projects, experience, and certifications from analysis JSON."""
    skills: List[Dict[str, str]] = []
    seen_keys: Set[str] = set()

    def _add(skill_name: Any, source: str, trust: str) -> None:
        norm = normalize_skill(skill_name)
        if norm["key"] and norm["key"] not in seen_keys:
            seen_keys.add(norm["key"])
            skills.append(
                {
                    "raw": norm["raw"],
                    "canonical": norm["canonical"],
                    "category": norm["category"],
                    "source": source,
                    "verification": trust,
                }
            )

    resume_block = results.get("resume_analysis") if isinstance(results.get("resume_analysis"), dict) else {}
    job_match = results.get("job_match") if isinstance(results.get("job_match"), dict) else {}

    for field_name, source_label in (
        ("matched_keywords", "Resume analysis (matched)"),
        ("keywords_found", "Resume analysis"),
        ("verified_skills", "Verified skill assessment"),
        ("skills", "Resume extracted"),
        ("technical_skills", "Resume extracted"),
    ):
        trust = "verified" if field_name == "verified_skills" else "resume_extracted"
        for src_obj in (resume_block, job_match, results):
            vals = src_obj.get(field_name)
            if isinstance(vals, list):
                for item in vals:
                    _add(item.get("skill") if isinstance(item, dict) else item, source_label, trust)

    raw_text = str(results.get("resume_text") or results.get("extracted_resume_text") or "")
    if raw_text and not raw_text.startswith("gAAAAA"):
        for sk in extract_claimed_skills_excluding_negations(raw_text, _ALL_KNOWN_SKILLS):
            _add(sk, "Resume text", "resume_extracted")

    projects = _extract_section_strings(resume_block, results, ("projects", "project_highlights"))
    experience = _extract_section_strings(resume_block, results, ("experience",), ("role", "title", "description"))
    certifications = _extract_section_strings(resume_block, results, ("certifications",), ("name",), 160)
    return skills, projects, experience, certifications


def list_student_analyses(student_id: str, db_path: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
    """List analysis versions strictly owned by ``student_id`` for resume selector."""
    clean_sid = str(student_id or "").strip()
    if not clean_sid:
        return []
    conn = create_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT id, resume_filename, company_name, target_role, version_number, created_at
            FROM analyses
            WHERE student_id = ?
            ORDER BY created_at DESC, version_number DESC
            LIMIT ?
            """,
            (clean_sid, max(1, min(50, int(limit)))),
        ).fetchall()
        return [
            {
                "id": r["id"],
                "resume_filename": r["resume_filename"],
                "company_name": r["company_name"],
                "target_role": r["target_role"],
                "version_number": r["version_number"],
                "created_at": str(r["created_at"] or ""),
            }
            for r in rows
        ]
    except Exception:
        return []
    finally:
        conn.close()


def resolve_student_skill_profile(
    *,
    student_id: str,
    analysis_id: Optional[str] = None,
    declared_skills: Optional[Iterable[str]] = None,
    selected_role: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a provenance-tracked student skill profile strictly owned by ``student_id``."""
    clean_sid = str(student_id or "").strip()
    skills: List[Dict[str, str]] = []
    projects: List[str] = []
    experience: List[str] = []
    certifications: List[str] = []
    target_role = str(selected_role or "").strip()
    resolved_analysis_id: Optional[str] = None
    analysis_meta: Optional[Dict[str, Any]] = None
    batch_year: Optional[str] = None

    if analysis_id and clean_sid:
        conn = create_connection(db_path)
        try:
            row = conn.execute(
                """
                SELECT id, student_id, resume_filename, company_name, target_role,
                       version_number, results_json, created_at
                FROM analyses
                WHERE id = ?
                """,
                (str(analysis_id).strip(),),
            ).fetchone()
            if row is not None:
                owner = str(row["student_id"] or "").strip()
                if owner and owner != "default_student" and owner != clean_sid:
                    raise PermissionError("You may only match against your own resume analysis.")
                resolved_analysis_id = row["id"]
                if not target_role:
                    target_role = str(row["target_role"] or "").strip()
                analysis_meta = {
                    "id": row["id"],
                    "resume_filename": row["resume_filename"],
                    "version_number": row["version_number"],
                    "target_role": row["target_role"],
                    "created_at": str(row["created_at"] or ""),
                }
                raw_json = row["results_json"]
                parsed = json.loads(raw_json) if isinstance(raw_json, str) and raw_json.strip() else (raw_json or {})
                if isinstance(parsed, dict):
                    skills, projects, experience, certifications = _collect_skills_from_analysis(parsed)
        finally:
            conn.close()

    # Student-declared skills / manual corrections (explicitly labeled as student_declared)
    existing_keys = {s["canonical"].lower() for s in skills}
    for raw in declared_skills or []:
        norm = normalize_skill(raw)
        if norm["key"] and norm["key"] not in existing_keys:
            existing_keys.add(norm["key"])
            skills.append(
                {
                    "raw": norm["raw"],
                    "canonical": norm["canonical"],
                    "category": norm["category"],
                    "source": "Student declared",
                    "verification": "student_declared",
                }
            )

    grouped: Dict[str, List[str]] = {}
    for entry in skills:
        grouped.setdefault(entry["category"], []).append(entry["canonical"])

    return {
        "student_id": clean_sid,
        "analysis_id": resolved_analysis_id,
        "analysis_meta": analysis_meta,
        "selected_role": target_role or None,
        "batch_year": batch_year,
        "skills": skills,
        "skills_by_category": grouped,
        "projects": projects,
        "experience": experience,
        "certifications": certifications,
        "has_project_evidence": bool(projects or experience),
    }


def _detect_role_family(text: str) -> Set[str]:
    low = (text or "").lower()
    matched: Set[str] = set()
    for family, keywords in _ROLE_KEYWORDS.items():
        if any(kw in low for kw in keywords):
            matched.add(family)
    return matched


def _compute_role_alignment(selected_role: Optional[str], listing: Dict[str, Any]) -> Tuple[Optional[float], str]:
    if not selected_role or not selected_role.strip():
        return None, "No target career role selected; weight redistributed."
    student_fams = _detect_role_family(selected_role)
    listing_text = f"{listing.get('title', '')} {listing.get('description', '')}"
    listing_fams = _detect_role_family(listing_text)
    if not student_fams or not listing_fams:
        return None, "Insufficient role information to compute alignment; weight redistributed."
    overlap = student_fams & listing_fams
    if overlap:
        return 100.0 if len(overlap) == len(listing_fams) else 85.0, (
            f"Career role aligns with internship track ({', '.join(sorted(overlap))})."
        )
    if "fullstack" in student_fams and ({"backend", "frontend"} & listing_fams):
        return 75.0, "Full-stack goal partially overlaps this specialized internship track."
    return 30.0, f"Internship track differs from selected role '{selected_role}'."


def _compute_project_evidence(
    profile: Dict[str, Any],
    target_skills: List[str],
) -> Tuple[Optional[float], str]:
    evidence_texts = list(profile.get("projects") or []) + list(profile.get("experience") or [])
    if not evidence_texts:
        return None, "No project or experience entries available; weight redistributed."
    if not target_skills:
        return None, "No technical skills available to cross-check project evidence."
    blob = " ".join(evidence_texts)
    hit_count = 0
    for skill in target_skills:
        escaped = re.escape(skill)
        if re.search(rf"(?<![A-Za-z0-9_+#]){escaped}(?![A-Za-z0-9_+#])", blob, re.IGNORECASE):
            hit_count += 1
    pct = round(min(100.0, (hit_count / len(target_skills)) * 100.0), 1)
    return pct, f"{hit_count} of {len(target_skills)} target skill(s) referenced in project/experience entries."


def _build_learning_roadmap(missing_required: List[Dict[str, Any]], missing_preferred: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    ordered = missing_required + missing_preferred
    roadmap: List[Dict[str, Any]] = []
    for idx, item in enumerate(ordered[:6]):
        week_num = idx + 1
        skill = item["skill"]
        tasks = [
            f"Review core fundamentals of {skill} ({'required' if item['tier'] == 'required' else 'preferred'}).",
            item["practice_project"],
        ]
        roadmap.append(
            {
                "week": week_num,
                "skill": skill,
                "tier": item["tier"],
                "priority": item["priority"],
                "tasks": tasks,
                "resources": item["learning_resources"],
            }
        )
    return roadmap


def _build_cache_key(profile: Dict[str, Any], listing: Dict[str, Any], requirements: Dict[str, Any]) -> str:
    payload = {
        "v": ALGORITHM_VERSION,
        "sid": profile.get("student_id", ""),
        "aid": profile.get("analysis_id", ""),
        "role": profile.get("selected_role", ""),
        "skills": sorted(s["canonical"] for s in profile.get("skills", [])),
        "proj_hash": hashlib.sha256("|".join(profile.get("projects", []) + profile.get("experience", [])).encode()).hexdigest()[:12],
        "iid": listing.get("id", ""),
        "req": sorted(requirements.get("required_skills", [])),
        "pref": sorted(requirements.get("preferred_skills", [])),
        "desc_hash": hashlib.sha256(str(listing.get("description", "")).encode()).hexdigest()[:12],
    }
    raw = json.dumps(payload, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _match_skill_list(
    student_skills: List[Dict[str, str]],
    target_skills: List[str],
    tier: str,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    matched: List[Dict[str, Any]] = []
    missing: List[Dict[str, Any]] = []
    for req_skill in target_skills:
        hit = None
        student_entry = None
        for entry in student_skills:
            res = match_skill_pair(entry["raw"], req_skill) or match_skill_pair(entry["canonical"], req_skill)
            if res:
                hit = res
                student_entry = entry
                break
        if hit and student_entry:
            matched.append(
                {
                    "skill": hit["canonical_skill"],
                    "tier": tier,
                    "evidence_source": student_entry["source"],
                    "verification": student_entry["verification"],
                    "matched_via": hit["matched_via"],
                    "explanation": f"{hit['explanation']} Found in {student_entry['source']}.",
                }
            )
        else:
            canon = normalize_skill(req_skill)["canonical"]
            missing.append(
                {
                    "skill": canon,
                    "tier": tier,
                    "priority": "High" if tier == "required" else "Medium",
                    "why_needed": (
                        "Listed as a required skill for this internship."
                        if tier == "required"
                        else "Listed as a preferred skill that strengthens readiness."
                    ),
                    "learning_resources": _get_resources_for_skill(canon),
                    "practice_project": _PRACTICE_PROJECTS.get(
                        canon,
                        f"Build a small focused project demonstrating {canon} fundamentals.",
                    ),
                }
            )
    return matched, missing


def calculate_internship_relevance(
    profile: Dict[str, Any],
    listing: Dict[str, Any],
    *,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """Compute an explainable, deterministic 0–100 internship relevance analysis."""
    requirements = extract_internship_requirements(listing)
    cache_key = _build_cache_key(profile, listing, requirements)

    if use_cache:
        with _CACHE_LOCK:
            cached = _MATCH_CACHE.get(cache_key)
            if cached is not None:
                _MATCH_CACHE.move_to_end(cache_key)
                return cached

    student_skills = profile.get("skills", [])
    req_skills = requirements["required_skills"]
    pref_skills = requirements["preferred_skills"]

    matched_req, missing_req = _match_skill_list(student_skills, req_skills, "required")
    matched_pref, missing_pref = _match_skill_list(student_skills, pref_skills, "preferred")

    # Skills matched only via student_declared (no resume/verified backing) flagged clearly
    insufficient_evidence = [
        m for m in (matched_req + matched_pref) if m["verification"] == "student_declared"
    ]

    req_pct = round((len(matched_req) / len(req_skills)) * 100.0, 1) if req_skills else None
    pref_pct = round((len(matched_pref) / len(pref_skills)) * 100.0, 1) if pref_skills else None
    role_pct, role_note = _compute_role_alignment(profile.get("selected_role"), listing)
    proj_pct, proj_note = _compute_project_evidence(profile, req_skills + pref_skills)

    raw_components = [
        ("required_skills", "Required Skill Coverage", req_pct, BASE_WEIGHTS["required_skills"],
         f"{len(matched_req)}/{len(req_skills)} required skills matched." if req_skills else "No required skills listed; weight redistributed."),
        ("preferred_skills", "Preferred Skill Coverage", pref_pct, BASE_WEIGHTS["preferred_skills"],
         f"{len(matched_pref)}/{len(pref_skills)} preferred skills matched." if pref_skills else "No preferred skills listed; weight redistributed."),
        ("role_alignment", "Role Alignment", role_pct, BASE_WEIGHTS["role_alignment"], role_note),
        ("project_evidence", "Project & Experience Evidence", proj_pct, BASE_WEIGHTS["project_evidence"], proj_note),
    ]

    available_weight_sum = sum(w for _, _, val, w, _ in raw_components if val is not None)
    breakdown: List[Dict[str, Any]] = []
    final_score: Optional[float] = None

    if available_weight_sum > 0:
        total = 0.0
        for key, label, val, base_w, note in raw_components:
            if val is not None:
                eff_w = base_w / available_weight_sum
                contrib = round(val * eff_w, 1)
                total += val * eff_w
                breakdown.append(
                    {
                        "key": key,
                        "label": label,
                        "raw_pct": val,
                        "base_weight": base_w,
                        "effective_weight": round(eff_w, 4),
                        "weight_pct": round(eff_w * 100.0, 1),
                        "contribution": contrib,
                        "max_contribution": round(eff_w * 100.0, 1),
                        "available": True,
                        "note": note,
                    }
                )
            else:
                breakdown.append(
                    {
                        "key": key,
                        "label": label,
                        "raw_pct": None,
                        "base_weight": base_w,
                        "effective_weight": 0.0,
                        "weight_pct": 0.0,
                        "contribution": None,
                        "max_contribution": 0.0,
                        "available": False,
                        "note": note,
                    }
                )
        final_score = round(max(0.0, min(100.0, total)), 1)
    else:
        for key, label, _, base_w, note in raw_components:
            breakdown.append(
                {
                    "key": key,
                    "label": label,
                    "raw_pct": None,
                    "base_weight": base_w,
                    "effective_weight": 0.0,
                    "weight_pct": 0.0,
                    "contribution": None,
                    "max_contribution": 0.0,
                    "available": False,
                    "note": note,
                }
            )

    eligibility_warnings: List[str] = []
    if missing_req:
        eligibility_warnings.append(
            f"{len(missing_req)} mandatory required skill(s) are currently missing: "
            f"{', '.join(m['skill'] for m in missing_req[:5])}."
        )
    if str(listing.get("work_mode") or "").lower() == "on-site" and listing.get("location"):
        eligibility_warnings.append(f"On-site location requirement: {listing['location']}.")

    result = {
        "algorithm_version": ALGORITHM_VERSION,
        "internship": {
            "id": listing.get("id"),
            "title": listing.get("title"),
            "company": listing.get("company"),
            "location": listing.get("location") or "Not specified",
            "work_mode": listing.get("work_mode") or "Not specified",
            "duration": listing.get("duration") or "Not specified",
            "salary_range": listing.get("salary_range") or "Not specified",
            "batch_eligibility": listing.get("batch_eligibility") or "Not specified",
            "deadline": listing.get("deadline") or "Not confirmed",
            "apply_url": listing.get("apply_url") or "#",
            "description": listing.get("description") or "",
            "role_type": listing.get("role_type") or "Internship",
        },
        "relevance_score": final_score,
        "has_sufficient_data": final_score is not None,
        "disclaimer": DISCLAIMER_TEXT,
        "can_apply": True,
        "matched_skills": matched_req + matched_pref,
        "missing_required_skills": missing_req,
        "missing_preferred_skills": missing_pref,
        "insufficient_evidence_skills": [m["skill"] for m in insufficient_evidence],
        "requirements": requirements,
        "important_requirements": {
            "mandatory": [i for i in requirements["eligibility_items"] if i["tier"] == "mandatory"],
            "preferred": [i for i in requirements["eligibility_items"] if i["tier"] == "preferred"],
            "unavailable": [i for i in requirements["eligibility_items"] if i["tier"] == "unavailable"],
            "warnings": eligibility_warnings,
        },
        "score_breakdown": breakdown,
        "improvement_roadmap": _build_learning_roadmap(missing_req, missing_pref),
        "profile_summary": {
            "analysis_id": profile.get("analysis_id"),
            "selected_role": profile.get("selected_role"),
            "total_skills": len(student_skills),
            "has_project_evidence": profile.get("has_project_evidence", False),
        },
    }

    if use_cache:
        with _CACHE_LOCK:
            _MATCH_CACHE[cache_key] = result
            _MATCH_CACHE.move_to_end(cache_key)
            while len(_MATCH_CACHE) > _CACHE_MAX_SIZE:
                _MATCH_CACHE.popitem(last=False)

    return result


def get_internship_listings(feed_service: Optional[JobFeedService] = None) -> List[Dict[str, Any]]:
    """Load real internship listings from the existing job feed service."""
    svc = feed_service or JobFeedService()
    raw_jobs = svc.get_all_jobs()
    processed = process_jobs_feed_with_expiration_and_dedup(raw_jobs, hide_expired=False)
    all_jobs = processed.get("jobs", [])
    internships = [
        j for j in all_jobs
        if "intern" in str(j.get("role_type") or "").lower()
        or "intern" in str(j.get("title") or "").lower()
    ]
    return internships if internships else all_jobs


def score_internships_for_student(
    profile: Dict[str, Any],
    *,
    role_filter: Optional[str] = None,
    location_filter: Optional[str] = None,
    sort_by: str = "relevance",
    feed_service: Optional[JobFeedService] = None,
) -> List[Dict[str, Any]]:
    """Score all internships for ``profile`` without hiding low-score opportunities."""
    listings = get_internship_listings(feed_service=feed_service)
    scored: List[Dict[str, Any]] = []
    rf = (role_filter or "").strip().lower()
    lf = (location_filter or "").strip().lower()

    for opp in listings:
        if rf and rf != "all":
            hay = f"{opp.get('title', '')} {opp.get('description', '')}".lower()
            if rf not in hay:
                continue
        if lf and lf != "all":
            if lf not in str(opp.get("location") or "").lower():
                continue
        meta = extract_job_filter_metadata(opp)
        analysis = calculate_internship_relevance(profile, opp)
        scored.append(
            {
                "id": opp.get("id"),
                "title": opp.get("title"),
                "company": opp.get("company"),
                "location": opp.get("location") or "Not specified",
                "work_mode": opp.get("work_mode") or meta.get("work_mode", "Not specified"),
                "salary_range": opp.get("salary_range") or "Not specified",
                "deadline": opp.get("deadline") or "Not confirmed",
                "apply_url": opp.get("apply_url") or "#",
                "required_skills": analysis["requirements"]["required_skills"],
                "preferred_skills": analysis["requirements"]["preferred_skills"],
                "relevance_score": analysis["relevance_score"],
                "has_sufficient_data": analysis["has_sufficient_data"],
                "matched_count": len(analysis["matched_skills"]),
                "missing_required_count": len(analysis["missing_required_skills"]),
                "missing_preferred_count": len(analysis["missing_preferred_skills"]),
                "eligibility_warnings": analysis["important_requirements"]["warnings"],
                "can_apply": True,
                "disclaimer": DISCLAIMER_TEXT,
            }
        )

    if sort_by == "relevance":
        scored.sort(key=lambda item: (item["relevance_score"] is not None, item["relevance_score"] or -1), reverse=True)
    elif sort_by == "title":
        scored.sort(key=lambda item: str(item.get("title") or "").lower())
    return scored


def compare_internships(
    profile: Dict[str, Any],
    internship_ids: List[str],
    *,
    feed_service: Optional[JobFeedService] = None,
) -> List[Dict[str, Any]]:
    """Return side-by-side relevance analyses for up to 5 internships."""
    listings = {str(item.get("id")): item for item in get_internship_listings(feed_service=feed_service)}
    clean_ids = [str(i).strip() for i in internship_ids if str(i).strip()][:5]
    return [calculate_internship_relevance(profile, listings[iid]) for iid in clean_ids if iid in listings]


def save_recommendations_to_roadmap(
    *,
    student_id: str,
    analysis_id: str,
    internship_id: str,
    tasks: List[str],
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist selected improvement tasks into existing ``roadmap_task_progress`` table."""
    clean_sid = str(student_id or "").strip()
    clean_aid = str(analysis_id or "").strip()
    if not clean_sid or not clean_aid:
        raise ValueError("student_id and analysis_id are required to save roadmap tasks.")

    conn = create_connection(db_path)
    try:
        owner_row = conn.execute("SELECT student_id FROM analyses WHERE id = ?", (clean_aid,)).fetchone()
        if not owner_row:
            raise KeyError("Selected analysis not found.")
        owner = str(owner_row["student_id"] or "").strip()
        if owner and owner != "default_student" and owner != clean_sid:
            raise PermissionError("You may only save recommendations to your own analysis roadmap.")

        saved = 0
        now_iso = utc_now_iso()
        for idx, raw_task in enumerate(tasks[:10]):
            title = str(raw_task or "").strip()[:160]
            if not title:
                continue
            task_id = f"intern_{re.sub(r'[^a-zA-Z0-9_-]', '_', str(internship_id))[:24]}_{idx + 1}"
            existing = conn.execute(
                "SELECT id FROM roadmap_task_progress WHERE student_id = ? AND analysis_id = ? AND task_id = ?",
                (clean_sid, clean_aid, task_id),
            ).fetchone()
            if existing:
                continue
            conn.execute(
                """
                INSERT INTO roadmap_task_progress
                    (id, student_id, analysis_id, task_id, completed, completed_at, updated_at)
                VALUES (?, ?, ?, ?, 0, NULL, ?)
                """,
                (f"rtp_{uuid.uuid4().hex[:12]}", clean_sid, clean_aid, task_id, now_iso),
            )
            saved += 1
        conn.commit()
        return {"saved_count": saved, "analysis_id": clean_aid, "internship_id": str(internship_id)}
    finally:
        conn.close()
