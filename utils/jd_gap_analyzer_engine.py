import re
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, List, Set, Tuple

MAX_INPUT_CHARS = 20_000

# Canonical technical skill taxonomy grouped by engineering domain
TECH_SKILL_TAXONOMY: Dict[str, Tuple[str, ...]] = {
    "Languages": (
        "python",
        "java",
        "c++",
        "c",
        "javascript",
        "typescript",
        "go",
        "rust",
        "sql",
        "bash",
    ),
    "Frontend & UI": (
        "react",
        "next.js",
        "angular",
        "vue",
        "html",
        "css",
        "tailwind",
        "bootstrap",
        "redux",
        "vite",
        "webpack",
    ),
    "Backend & APIs": (
        "flask",
        "django",
        "fastapi",
        "node.js",
        "express",
        "spring boot",
        "rest",
        "graphql",
        "grpc",
        "microservices",
        "websockets",
    ),
    "Databases & Storage": (
        "postgresql",
        "mysql",
        "sqlite",
        "mongodb",
        "redis",
        "elasticsearch",
        "chromadb",
        "dynamodb",
    ),
    "Cloud & DevOps": (
        "docker",
        "kubernetes",
        "aws",
        "gcp",
        "azure",
        "terraform",
        "ci/cd",
        "github actions",
        "gitlab ci",
        "linux",
        "nginx",
        "git",
    ),
    "Data & AI/ML": (
        "pandas",
        "numpy",
        "scikit-learn",
        "pytorch",
        "tensorflow",
        "llm",
        "rag",
        "nlp",
        "machine learning",
        "data structures",
        "algorithms",
    ),
    "Core CS & Quality": (
        "system design",
        "oop",
        "dbms",
        "operating systems",
        "computer networks",
        "pytest",
        "junit",
        "unit testing",
        "security",
        "oauth",
        "jwt",
    ),
}

# Maps common abbreviations / variations to canonical taxonomy terms
SKILL_ALIASES: Dict[str, str] = {
    "js": "javascript",
    "ts": "typescript",
    "golang": "go",
    "py": "python",
    "postgres": "postgresql",
    "psql": "postgresql",
    "mongo": "mongodb",
    "k8s": "kubernetes",
    "reactjs": "react",
    "nextjs": "next.js",
    "nodejs": "node.js",
    "tailwindcss": "tailwind",
    "google cloud": "gcp",
    "amazon web services": "aws",
    "restful": "rest",
    "rest api": "rest",
    "rest apis": "rest",
    "dsa": "data structures",
    "ml": "machine learning",
    "cicd": "ci/cd",
    "ci cd": "ci/cd",
}

SKILL_TO_CATEGORY: Dict[str, str] = {
    skill: category
    for category, skills in TECH_SKILL_TAXONOMY.items()
    for skill in skills
}

ALL_MATCH_TERMS: List[str] = sorted(
    set(SKILL_TO_CATEGORY.keys()) | set(SKILL_ALIASES.keys()),
    key=len,
    reverse=True,
)


def _compile_term_pattern(term: str) -> re.Pattern[str]:
    escaped = re.escape(term)
    # Use custom boundary checks so terms with symbols (`c++`, `node.js`, `ci/cd`) match accurately
    return re.compile(rf"(?<![A-Za-z0-9_]){escaped}(?![A-Za-z0-9_])", re.IGNORECASE)


COMPILED_SKILL_PATTERNS: Tuple[Tuple[str, str, re.Pattern[str]], ...] = tuple(
    (
        term,
        SKILL_ALIASES.get(term, term),
        _compile_term_pattern(term),
    )
    for term in ALL_MATCH_TERMS
)


class JdGapAnalyzerError(Exception):
    """Raised when JD or resume gap-analysis inputs fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _validate_text_input(raw: Any, field_label: str) -> str:
    text = str(raw or "").strip()
    if not text:
        raise JdGapAnalyzerError(f"'{field_label}' cannot be empty.")
    if len(text) > MAX_INPUT_CHARS:
        raise JdGapAnalyzerError(
            f"'{field_label}' ({len(text)} chars) exceeds maximum limit of {MAX_INPUT_CHARS} chars."
        )
    return text


def _extract_skill_frequencies(text: str) -> Counter[str]:
    counts: Counter[str] = Counter()
    for _raw_term, canonical, pattern in COMPILED_SKILL_PATTERNS:
        hits = pattern.findall(text)
        if hits:
            counts[canonical] += len(hits)
    return counts


def _format_skill_display(skill: str) -> str:
    upper_acronyms = {
        "sql",
        "html",
        "css",
        "rest",
        "grpc",
        "aws",
        "gcp",
        "ci/cd",
        "llm",
        "rag",
        "nlp",
        "oop",
        "dbms",
        "jwt",
    }
    if skill in upper_acronyms:
        return skill.upper()
    if skill == "c++":
        return "C++"
    if skill == "node.js":
        return "Node.js"
    if skill == "next.js":
        return "Next.js"
    if skill == "javascript":
        return "JavaScript"
    if skill == "typescript":
        return "TypeScript"
    if skill == "postgresql":
        return "PostgreSQL"
    if skill == "mysql":
        return "MySQL"
    if skill == "sqlite":
        return "SQLite"
    if skill == "mongodb":
        return "MongoDB"
    if skill == "chromadb":
        return "ChromaDB"
    if skill == "dynamodb":
        return "DynamoDB"
    if skill == "fastapi":
        return "FastAPI"
    if skill == "graphql":
        return "GraphQL"
    if skill == "pytorch":
        return "PyTorch"
    if skill == "tensorflow":
        return "TensorFlow"
    return skill.title()


def analyze_jd_resume_gap(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Compares job description text against resume text to compute weighted ATS
    keyword match percentage, matched skills, missing high-frequency keywords,
    domain-by-domain coverage, and a downloadable Markdown gap report.
    """
    if not isinstance(payload, dict):
        raise JdGapAnalyzerError("Invalid request payload.")

    target_role = re.sub(
        r"\s+", " ", str(payload.get("target_role") or "Software Engineer")
    ).strip()[:100]
    jd_text = _validate_text_input(payload.get("jd_text"), "Job Description")
    resume_text = _validate_text_input(payload.get("resume_text"), "Resume Text")

    jd_counts = _extract_skill_frequencies(jd_text)
    resume_counts = _extract_skill_frequencies(resume_text)

    if not jd_counts:
        raise JdGapAnalyzerError(
            "No recognizable technical keywords were found in the Job Description. "
            "Paste the requirements/qualifications section containing specific skills."
        )

    matched_skills: List[Dict[str, Any]] = []
    missing_skills: List[Dict[str, Any]] = []

    total_jd_weight = sum(jd_counts.values())
    matched_jd_weight = 0

    for skill, jd_freq in sorted(jd_counts.items(), key=lambda kv: (-kv[1], kv[0])):
        res_freq = resume_counts.get(skill, 0)
        category = SKILL_TO_CATEGORY.get(skill, "Other")
        item = {
            "skill": skill,
            "display_name": _format_skill_display(skill),
            "category": category,
            "jd_frequency": jd_freq,
            "resume_frequency": res_freq,
            "priority": "HIGH" if jd_freq >= 2 else "MEDIUM",
        }
        if res_freq > 0:
            matched_skills.append(item)
            matched_jd_weight += jd_freq
        else:
            missing_skills.append(item)

    extra_resume_skills = [
        {
            "skill": skill,
            "display_name": _format_skill_display(skill),
            "category": SKILL_TO_CATEGORY.get(skill, "Other"),
            "resume_frequency": freq,
        }
        for skill, freq in sorted(resume_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        if skill not in jd_counts
    ]

    unique_total = len(jd_counts)
    unique_matched = len(matched_skills)
    raw_unique_pct = (unique_matched / unique_total) * 100.0
    weighted_pct = (matched_jd_weight / max(1, total_jd_weight)) * 100.0

    # Blend frequency-weighted relevance (60%) with unique keyword coverage (40%)
    ats_match_pct = round((0.6 * weighted_pct) + (0.4 * raw_unique_pct), 1)

    if ats_match_pct >= 80.0:
        verdict = "Strong ATS Alignment"
    elif ats_match_pct >= 55.0:
        verdict = "Moderate Match — Tailor Missing Keywords"
    else:
        verdict = "Low Match — High Skill Gap Detected"

    # Per-category coverage metrics
    category_breakdown: List[Dict[str, Any]] = []
    for cat in TECH_SKILL_TAXONOMY:
        cat_jd = [s for s in jd_counts if SKILL_TO_CATEGORY.get(s) == cat]
        if not cat_jd:
            continue
        cat_matched = [s for s in cat_jd if resume_counts.get(s, 0) > 0]
        cov_pct = round((len(cat_matched) / len(cat_jd)) * 100.0, 1)
        category_breakdown.append(
            {
                "category": cat,
                "matched": len(cat_matched),
                "total_in_jd": len(cat_jd),
                "coverage_pct": cov_pct,
            }
        )

    high_priority_missing = [m for m in missing_skills if m["priority"] == "HIGH"]

    md_lines: List[str] = [
        f"# JD vs. Resume ATS Skill-Gap Report ({target_role})",
        "",
        f"- **Generated At:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- **ATS Match Score:** **{ats_match_pct}%** ({verdict})",
        f"- **Unique Technical Keywords Matched:** `{unique_matched}/{unique_total}` ({round(raw_unique_pct, 1)}%)",
        f"- **Frequency-Weighted Coverage:** `{matched_jd_weight}/{total_jd_weight}` mentions ({round(weighted_pct, 1)}%)",
        "",
        "## Missing High-Frequency Keywords to Address",
        "",
    ]

    if missing_skills:
        md_lines.extend(
            [
                "| Priority | Keyword | Category | JD Mentions |",
                "| :---: | :--- | :--- | :---: |",
            ]
        )
        for m in missing_skills:
            md_lines.append(
                f"| **{m['priority']}** | `{m['display_name']}` | {m['category']} | {m['jd_frequency']} |"
            )
    else:
        md_lines.append("- No missing technical keywords detected!")

    md_lines.extend(["", "## Matched Technical Keywords", ""])
    if matched_skills:
        md_lines.append(
            ", ".join(f"`{m['display_name']}` ({m['resume_frequency']}x)" for m in matched_skills)
        )
    else:
        md_lines.append("- None matched yet.")
    md_lines.append("")

    return {
        "target_role": target_role,
        "summary": {
            "ats_match_pct": ats_match_pct,
            "unique_match_pct": round(raw_unique_pct, 1),
            "weighted_match_pct": round(weighted_pct, 1),
            "verdict": verdict,
            "jd_unique_skills": unique_total,
            "matched_count": unique_matched,
            "missing_count": len(missing_skills),
            "high_priority_missing_count": len(high_priority_missing),
            "extra_resume_count": len(extra_resume_skills),
        },
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "extra_resume_skills": extra_resume_skills[:20],
        "category_breakdown": category_breakdown,
        "markdown_export": "\n".join(md_lines),
    }