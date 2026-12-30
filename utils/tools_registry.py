"""Unified Tools Directory Registry (#3407).

Single source of truth mapping every registered Flask blueprint to its
user-facing feature metadata (category, short description, keywords, and URL)
so the Tools Directory UI, JSON API, and navigation helpers do not duplicate
feature lists by hand.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple


CATEGORY_ORDER: Tuple[str, ...] = (
    "Resume & Profile",
    "Analysis & Readiness",
    "Practice & Coding",
    "Interview & Communication",
    "Applications & Offers",
    "Planning & Habits",
    "Guides & Community",
    "Account & System",
    "Admin & TPO",
)


@dataclass(frozen=True)
class ToolRegistryEntry:
    """Metadata describing one feature area backed by a registered blueprint."""

    id: str
    blueprint: str
    title: str
    category: str
    description: str
    keywords: Tuple[str, ...]
    url: str
    icon: str = "fa-screwdriver-wrench"

    def to_dict(self) -> Dict[str, Any]:
        """Serialize entry into a plain JSON-friendly dictionary."""
        return {
            "id": self.id,
            "blueprint": self.blueprint,
            "title": self.title,
            "category": self.category,
            "description": self.description,
            "keywords": list(self.keywords),
            "url": self.url,
            "icon": self.icon,
        }


TOOLS_REGISTRY: Tuple[ToolRegistryEntry, ...] = (
    # --- Resume & Profile ---
    ToolRegistryEntry(
        id="resume_builder",
        blueprint="resume",
        title="Resume Builder & Format Review",
        category="Resume & Profile",
        description="Build ATS-friendly single-column resumes, inspect section previews, and fix formatting issues.",
        keywords=("resume", "builder", "ats", "docx", "pdf", "format", "templates"),
        url="/resume-builder",
        icon="fa-file-lines",
    ),
    ToolRegistryEntry(
        id="resume_diff",
        blueprint="resume_diff",
        title="Resume Version Diff",
        category="Resume & Profile",
        description="Compare two resume revisions line by line to track improvements before applying.",
        keywords=("resume", "diff", "compare", "versions", "revisions"),
        url="/resume-diff",
        icon="fa-code-compare",
    ),
    ToolRegistryEntry(
        id="recruiter_skim",
        blueprint="recruiter_skim",
        title="6-Second Recruiter Skim",
        category="Resume & Profile",
        description="Preview what recruiters spot in a six-second scan above the fold on your resume.",
        keywords=("skim", "recruiter", "scan", "layout", "readability"),
        url="/resume-skim",
        icon="fa-eye",
    ),
    ToolRegistryEntry(
        id="international_resume",
        blueprint="international_resume",
        title="International CV Check (US/UK/EU)",
        category="Resume & Profile",
        description="Check regional resume expectations for US, UK, and European applications.",
        keywords=("international", "us", "uk", "eu", "cv", "global", "visa"),
        url="/international-resume",
        icon="fa-globe",
    ),
    ToolRegistryEntry(
        id="bullet_quantifier",
        blueprint="bullet_quantifier",
        title="Resume Bullet Quantifier",
        category="Resume & Profile",
        description="Rewrite vague project and internship bullets with measurable outcomes and metrics.",
        keywords=("bullets", "metrics", "impact", "numbers", "rewrite"),
        url="/bullet-quantifier",
        icon="fa-wand-magic-sparkles",
    ),
    ToolRegistryEntry(
        id="language_checker",
        blueprint="language_checker",
        title="Language & English Score Checker",
        category="Resume & Profile",
        description="Flag vague proficiency claims and format language skills with CEFR levels or test scores.",
        keywords=("languages", "english", "cefr", "ielts", "toefl", "fluent"),
        url="/language-check",
        icon="fa-language",
    ),
    ToolRegistryEntry(
        id="linkedin_visual_guide",
        blueprint="linkedin_visual_guide",
        title="LinkedIn Photo & Banner Guide",
        category="Resume & Profile",
        description="Review text-based best practices and checklists for recruiter-ready LinkedIn visuals.",
        keywords=("linkedin", "photo", "banner", "profile", "visual"),
        url="/linkedin-visual-guide",
        icon="fa-image",
    ),
    ToolRegistryEntry(
        id="digital_footprint",
        blueprint="digital_footprint",
        title="Digital Footprint Audit",
        category="Resume & Profile",
        description="Audit public profiles, links, and portfolio hygiene before recruiter background checks.",
        keywords=("footprint", "github", "links", "social", "audit", "cleanup"),
        url="/digital-footprint-audit",
        icon="fa-magnifying-glass",
    ),
    ToolRegistryEntry(
        id="branding_consistency",
        blueprint="branding_consistency",
        title="Branding Consistency Check",
        category="Resume & Profile",
        description="Verify consistent naming, headlines, and role positioning across resume and profiles.",
        keywords=("branding", "headline", "consistency", "portfolio", "linkedin"),
        url="/branding-consistency",
        icon="fa-badge-check",
    ),
    ToolRegistryEntry(
        id="portfolio",
        blueprint="portfolio",
        title="Public Showcase Portfolio",
        category="Resume & Profile",
        description="Configure and share a public candidate portfolio page with projects and achievements.",
        keywords=("portfolio", "showcase", "projects", "public", "profile"),
        url="/portfolio/settings",
        icon="fa-briefcase",
    ),
    ToolRegistryEntry(
        id="skill_endorsements",
        blueprint="skill_endorsements",
        title="Peer & Teacher Skill Endorsements",
        category="Resume & Profile",
        description="Request and moderate skill endorsements from peers, mentors, and faculty members.",
        keywords=("endorsements", "recommendations", "faculty", "peers", "skills"),
        url="/profile",
        icon="fa-award",
    ),

    # --- Analysis & Readiness ---
    ToolRegistryEntry(
        id="analysis",
        blueprint="analysis",
        title="AI Resume Analyzer & Roadmap",
        category="Analysis & Readiness",
        description="Run full ATS analysis against a target company and job description with a study roadmap.",
        keywords=("analyze", "ats", "score", "jd", "roadmap", "skill gap", "weak topics"),
        url="/",
        icon="fa-chart-line",
    ),
    ToolRegistryEntry(
        id="ats_percentile",
        blueprint="ats_percentile",
        title="ATS Peer Percentile Benchmark",
        category="Analysis & Readiness",
        description="Opt in to anonymized college/branch ATS score percentiles when cohorts meet minimum size.",
        keywords=("ats", "percentile", "benchmark", "cohort", "privacy", "score"),
        url="/profile",
        icon="fa-chart-column",
    ),
    ToolRegistryEntry(
        id="skill_confidence",
        blueprint="skill_confidence",
        title="Skill Confidence Tracker",
        category="Analysis & Readiness",
        description="Rate confidence per detected skill and prioritize revision topics around weak areas.",
        keywords=("skills", "confidence", "ratings", "gaps", "revision"),
        url="/skill-confidence",
        icon="fa-gauge-high",
    ),
    ToolRegistryEntry(
        id="career_goals",
        blueprint="career_goals",
        title="5-Year Career Goals Planner",
        category="Analysis & Readiness",
        description="Map short- and long-term role milestones to align early career offers with growth paths.",
        keywords=("goals", "career", "5-year", "milestones", "growth"),
        url="/career-goals",
        icon="fa-compass",
    ),
    ToolRegistryEntry(
        id="degree_tracks",
        blueprint="degree_tracks",
        title="Branch & Degree Tracks",
        category="Analysis & Readiness",
        description="Explore branch-tailored roadmaps across CSE, ECE, EEE, Mechanical, and Civil streams.",
        keywords=("degree", "branch", "tracks", "cse", "ece", "mechanical", "core"),
        url="/degree-tracks",
        icon="fa-graduation-cap",
    ),

    # --- Practice & Coding ---
    ToolRegistryEntry(
        id="coding_practice",
        blueprint="coding_practice",
        title="Coding Practice & Submissions",
        category="Practice & Coding",
        description="Solve curated DSA coding problems, save bookmarks, and review past submissions.",
        keywords=("coding", "dsa", "problems", "sandbox", "bookmarks", "practice"),
        url="/coding-practice",
        icon="fa-code",
    ),
    ToolRegistryEntry(
        id="dsa_pattern_mastery",
        blueprint="dsa_pattern_mastery",
        title="DSA Pattern Mastery",
        category="Practice & Coding",
        description="Master core algorithmic patterns such as sliding window, two pointers, trees, and DP.",
        keywords=("dsa", "patterns", "algorithms", "dp", "trees", "graphs"),
        url="/dsa-pattern-mastery",
        icon="fa-diagram-project",
    ),
    ToolRegistryEntry(
        id="oa_test_series",
        blueprint="oa_test_series",
        title="Online Assessment (OA) Test Series",
        category="Practice & Coding",
        description="Simulate timed company-style online coding and aptitude assessment rounds.",
        keywords=("oa", "online assessment", "timed", "test", "coding", "mock"),
        url="/oa-test-series",
        icon="fa-stopwatch",
    ),
    ToolRegistryEntry(
        id="clean_code",
        blueprint="clean_code",
        title="Clean Code Evaluator",
        category="Practice & Coding",
        description="Evaluate code modularity, naming, edge cases, and maintainability in submissions.",
        keywords=("clean code", "readability", "refactor", "style", "quality"),
        url="/clean-code-evaluator",
        icon="fa-broom",
    ),
    ToolRegistryEntry(
        id="code_review_practice",
        blueprint="code_review_practice",
        title="Code Review Practice",
        category="Practice & Coding",
        description="Inspect realistic pull requests to spot bugs, security flaws, and performance traps.",
        keywords=("code review", "bugs", "security", "pr", "review"),
        url="/coding-practice/code-review",
        icon="fa-code-pull-request",
    ),
    ToolRegistryEntry(
        id="coding_debrief",
        blueprint="coding_debrief",
        title="Coding Debrief Journal",
        category="Practice & Coding",
        description="Log post-solve takeaways, failed invariants, and complexity notes after coding rounds.",
        keywords=("debrief", "journal", "postmortem", "dsa", "mistakes"),
        url="/coding-debrief-journal",
        icon="fa-book-journal-whills",
    ),
    ToolRegistryEntry(
        id="system_design",
        blueprint="system_design",
        title="System Design Whiteboard",
        category="Practice & Coding",
        description="Practice distributed architecture diagrams, bottlenecks, scaling trade-offs, and APIs.",
        keywords=("system design", "whiteboard", "architecture", "scaling", "distributed"),
        url="/system-design-whiteboard",
        icon="fa-sitemap",
    ),
    ToolRegistryEntry(
        id="oop_drills",
        blueprint="oop_drills",
        title="OOP & Design Pattern Drills",
        category="Practice & Coding",
        description="Sharpen SOLID principles, object modeling, and classic software design patterns.",
        keywords=("oop", "solid", "design patterns", "classes", "architecture"),
        url="/oop-pattern-drills",
        icon="fa-cubes",
    ),
    ToolRegistryEntry(
        id="rest_api_trainer",
        blueprint="rest_api_trainer",
        title="REST API Design Trainer",
        category="Practice & Coding",
        description="Practice HTTP semantics, status codes, idempotency, pagination, and endpoint design.",
        keywords=("rest", "api", "http", "status codes", "backend"),
        url="/rest-api-trainer",
        icon="fa-server",
    ),
    ToolRegistryEntry(
        id="devtools_lab",
        blueprint="devtools_lab",
        title="DevTools Debugging Lab",
        category="Practice & Coding",
        description="Walk through practical debugging workflows with logs, network traces, and breakpoints.",
        keywords=("devtools", "debugging", "network", "console", "troubleshooting"),
        url="/devtools-debugging-lab",
        icon="fa-bug",
    ),
    ToolRegistryEntry(
        id="cloud_fundamentals",
        blueprint="cloud_fundamentals",
        title="Cloud Fundamentals Drills",
        category="Practice & Coding",
        description="Revise core cloud compute, storage, IAM, containers, and deployment concepts.",
        keywords=("cloud", "aws", "containers", "docker", "iam", "devops"),
        url="/cloud-fundamentals",
        icon="fa-cloud",
    ),
    ToolRegistryEntry(
        id="web_fundamentals",
        blueprint="web_fundamentals",
        title="Web Fundamentals Drills",
        category="Practice & Coding",
        description="Review browser rendering, CORS, cookies, caching, and web security fundamentals.",
        keywords=("web", "frontend", "browser", "http", "cors", "security"),
        url="/web-fundamentals",
        icon="fa-window-maximize",
    ),
    ToolRegistryEntry(
        id="adaptive_aptitude",
        blueprint="adaptive_aptitude",
        title="Adaptive Aptitude Trainer",
        category="Practice & Coding",
        description="Answer quantitative and logical questions that adjust difficulty dynamically.",
        keywords=("aptitude", "adaptive", "quant", "reasoning", "math"),
        url="/aptitude/adaptive",
        icon="fa-brain",
    ),
    ToolRegistryEntry(
        id="non_verbal_aptitude",
        blueprint="non_verbal_aptitude",
        title="Non-Verbal & Visual Reasoning",
        category="Practice & Coding",
        description="Practise pattern matrices, spatial rotations, and visual sequence reasoning.",
        keywords=("aptitude", "non-verbal", "patterns", "spatial", "visual"),
        url="/aptitude/non-verbal",
        icon="fa-shapes",
    ),
    ToolRegistryEntry(
        id="typing_test",
        blueprint="typing_test",
        title="Timed Assessment Typing Test",
        category="Practice & Coding",
        description="Practise timed keyboard typing speed and accuracy with error breakdown.",
        keywords=("typing", "wpm", "accuracy", "speed", "assessment"),
        url="/typing-test",
        icon="fa-keyboard",
    ),

    # --- Interview & Communication ---
    ToolRegistryEntry(
        id="interview",
        blueprint="interview",
        title="Mock Interviews & Question Bank",
        category="Interview & Communication",
        description="Run role- or JD-tailored AI mock interviews, STAR evaluations, flashcards, and notes.",
        keywords=("interview", "mock", "star", "jd", "questions", "flashcards", "readiness"),
        url="/interview/readiness-check",
        icon="fa-microphone",
    ),
    ToolRegistryEntry(
        id="practice",
        blueprint="practice",
        title="Case, Extempore & Email Practice",
        category="Interview & Communication",
        description="Practise structured case rounds, impromptu extempore speaking, and business emails.",
        keywords=("case", "extempore", "email", "speaking", "communication"),
        url="/case-practice",
        icon="fa-comments",
    ),
    ToolRegistryEntry(
        id="elevator_pitch",
        blueprint="elevator_pitch",
        title="Elevator Pitch Trainer",
        category="Interview & Communication",
        description="Build, time, and refine a crisp 30- to 60-second introduction pitch for recruiters.",
        keywords=("pitch", "introduction", "elevator", "30s", "60s", "speaking"),
        url="/elevator-pitch-trainer",
        icon="fa-bullhorn",
    ),
    ToolRegistryEntry(
        id="intro_video",
        blueprint="intro_video",
        title="Intro Video Script & Teleprompter",
        category="Interview & Communication",
        description="Generate a structured intro video script from your resume and rehearse locally on camera.",
        keywords=("video", "intro", "teleprompter", "rehearsal", "script"),
        url="/intro-video",
        icon="fa-video",
    ),
    ToolRegistryEntry(
        id="phone_screening",
        blueprint="phone_screening",
        title="Phone Screening Simulator",
        category="Interview & Communication",
        description="Prepare concise answers for initial HR and recruiter phone screening calls.",
        keywords=("phone", "hr", "screening", "recruiter", "call"),
        url="/phone-screening",
        icon="fa-phone",
    ),
    ToolRegistryEntry(
        id="situational_judgement",
        blueprint="situational_judgement",
        title="Situational Judgement Test (SJT)",
        category="Interview & Communication",
        description="Practise workplace dilemma scenarios tested in campus behavioral assessments.",
        keywords=("sjt", "situational", "behavioral", "ethics", "workplace"),
        url="/situational-judgement",
        icon="fa-scale-balanced",
    ),
    ToolRegistryEntry(
        id="vocabulary_practice",
        blueprint="vocabulary_practice",
        title="Professional Vocabulary Practice",
        category="Interview & Communication",
        description="Strengthen precise technical and business vocabulary for interviews and GD rounds.",
        keywords=("vocabulary", "words", "english", "communication", "verbal"),
        url="/vocabulary",
        icon="fa-spell-check",
    ),
    ToolRegistryEntry(
        id="answer_shortener",
        blueprint="answer_shortener",
        title="Portal Answer Shortener",
        category="Interview & Communication",
        description="Trim verbose motivation and project answers to fit strict application character caps.",
        keywords=("shorten", "character limit", "essays", "portal", "answers"),
        url="/answer-shortener",
        icon="fa-scissors",
    ),
    ToolRegistryEntry(
        id="answer_blocks",
        blueprint="answer_blocks",
        title="Reusable Answer Blocks",
        category="Interview & Communication",
        description="Save and reuse polished bio, availability, and project blurbs on job portals.",
        keywords=("answer blocks", "snippets", "copy", "portal", "forms"),
        url="/answer-blocks",
        icon="fa-paste",
    ),
    ToolRegistryEntry(
        id="interview_optimizer",
        blueprint="interview_optimizer",
        title="Interview Slot Optimizer",
        category="Interview & Communication",
        description="Plan and schedule interview slots around peak energy windows and avoiding clashes.",
        keywords=("slots", "schedule", "timing", "energy", "calendar"),
        url="/interview-slot-optimizer",
        icon="fa-calendar-check",
    ),
    ToolRegistryEntry(
        id="exam_hall",
        blueprint="exam_hall",
        title="Exam Hall & Drive Logistics Checklist",
        category="Interview & Communication",
        description="Verify documents, dress code, device readiness, and reporting checklist before drive day.",
        keywords=("checklist", "exam hall", "drive day", "documents", "logistics"),
        url="/exam-hall-logistics",
        icon="fa-clipboard-check",
    ),
    ToolRegistryEntry(
        id="reasonable_adjustments",
        blueprint="reasonable_adjustments",
        title="Reasonable Adjustments Guide",
        category="Interview & Communication",
        description="Templates and guidance for requesting accessibility accommodations during hiring drives.",
        keywords=("accessibility", "accommodations", "adjustments", "disability", "support"),
        url="/adjustments-guide",
        icon="fa-universal-access",
    ),

    # --- Applications & Offers ---
    ToolRegistryEntry(
        id="tracker",
        blueprint="tracker",
        title="Job Application Tracker & Streak",
        category="Applications & Offers",
        description="Track campus and off-campus applications, interview rounds, streaks, and CSV imports.",
        keywords=("applications", "tracker", "pipeline", "csv", "streak", "leaderboard"),
        url="/applications",
        icon="fa-list-check",
    ),
    ToolRegistryEntry(
        id="tracker_forwarding",
        blueprint="tracker_forwarding",
        title="Application Email Forwarding Drafts",
        category="Applications & Offers",
        description="Parse recruiter emails into tracked application updates and follow-up drafts.",
        keywords=("email", "forwarding", "parser", "applications", "follow-up"),
        url="/tracker/forwarding",
        icon="fa-envelope-open-text",
    ),
    ToolRegistryEntry(
        id="jobs",
        blueprint="jobs",
        title="Career Tools, Eligibility & Offer Decoder",
        category="Applications & Offers",
        description="Check company eligibility criteria, decode CTC components, and explore career hubs.",
        keywords=("eligibility", "cgpa", "offer decoder", "salary", "career tools", "outreach"),
        url="/career-tools",
        icon="fa-toolbox",
    ),
    ToolRegistryEntry(
        id="boolean_search",
        blueprint="boolean_search",
        title="Boolean Job Search Builder",
        category="Applications & Offers",
        description="Generate exact Boolean search queries for LinkedIn, Indeed, and Google Jobs.",
        keywords=("boolean", "search", "linkedin", "indeed", "google jobs", "operators"),
        url="/boolean-job-search",
        icon="fa-filter",
    ),
    ToolRegistryEntry(
        id="careers_watcher",
        blueprint="careers_watcher",
        title="Company Careers Page Watcher",
        category="Applications & Offers",
        description="Monitor target company career pages for newly posted fresher and intern roles.",
        keywords=("watcher", "alerts", "careers", "openings", "monitor"),
        url="/careers-watcher",
        icon="fa-binoculars",
    ),
    ToolRegistryEntry(
        id="drive_registration",
        blueprint="drive_registration",
        title="Campus Drive Registration",
        category="Applications & Offers",
        description="View open campus placement drives and manage drive registration submissions.",
        keywords=("drives", "campus", "registration", "placement", "apply"),
        url="/drive-registration",
        icon="fa-id-card",
    ),
    ToolRegistryEntry(
        id="company_culture_fit",
        blueprint="company_culture_fit",
        title="Company Culture Fit Explorer",
        category="Applications & Offers",
        description="Compare engineering pace, work style, and mentorship preferences across companies.",
        keywords=("culture", "fit", "company", "work life", "preferences"),
        url="/company-culture-fit",
        icon="fa-sliders",
    ),
    ToolRegistryEntry(
        id="ctc_benchmarks",
        blueprint="ctc_benchmarks",
        title="CTC & Compensation Benchmarks",
        category="Applications & Offers",
        description="Explore verified fresher CTC ranges, base-vs-bonus splits, and city cost context.",
        keywords=("ctc", "salary", "compensation", "benchmarks", "package"),
        url="/ctc-benchmarks",
        icon="fa-indian-rupee-sign",
    ),
    ToolRegistryEntry(
        id="internship_stipend",
        blueprint="internship_stipend",
        title="Internship Stipend & Expense Calculator",
        category="Applications & Offers",
        description="Compare monthly internship stipends against relocation, rent, and travel expenses.",
        keywords=("internship", "stipend", "calculator", "relocation", "negotiation"),
        url="/internship-stipend",
        icon="fa-calculator",
    ),
    ToolRegistryEntry(
        id="offer_safety",
        blueprint="offer_safety",
        title="Offer Safety & Bond Red-Flag Check",
        category="Applications & Offers",
        description="Spot risky clauses, training bonds, unclear probation rules, and job scam signals.",
        keywords=("offer safety", "scam", "bond", "red flags", "contract"),
        url="/offer-safety",
        icon="fa-shield-halved",
    ),
    ToolRegistryEntry(
        id="offer_extension",
        blueprint="offer_extension",
        title="Offer Deadline Extension Composer",
        category="Applications & Offers",
        description="Draft polite, professional requests for additional decision time without burning bridges.",
        keywords=("offer", "extension", "deadline", "email", "negotiate"),
        url="/offer-extension",
        icon="fa-hourglass-half",
    ),
    ToolRegistryEntry(
        id="reference_check",
        blueprint="reference_check",
        title="Reference Check & Referee Prep",
        category="Applications & Offers",
        description="Track referee confirmations and generate briefing notes ahead of employer checks.",
        keywords=("references", "referees", "briefing", "background check"),
        url="/reference-check",
        icon="fa-user-check",
    ),
    ToolRegistryEntry(
        id="rejection_feedback",
        blueprint="rejection_feedback",
        title="Post-Rejection Feedback Composer",
        category="Applications & Offers",
        description="Send courteous recruiter or interviewer follow-ups asking for constructive feedback.",
        keywords=("rejection", "feedback", "email", "follow-up", "interview"),
        url="/rejection-feedback",
        icon="fa-envelope",
    ),
    ToolRegistryEntry(
        id="offer_announcement",
        blueprint="offer_announcement",
        title="Offer Announcement Post Generator",
        category="Applications & Offers",
        description="Draft thoughtful thank-you and milestone announcement posts for placed students.",
        keywords=("announcement", "linkedin", "offer", "post", "milestone"),
        url="/offer-announcement",
        icon="fa-champagne-glasses",
    ),

    # --- Planning & Habits ---
    ToolRegistryEntry(
        id="weekly_targets",
        blueprint="weekly_targets",
        title="Weekly Application & Outreach Targets",
        category="Planning & Habits",
        description="Set weekly goals for applications and outreach messages and track goal streaks.",
        keywords=("targets", "weekly", "streak", "outreach", "applications", "goals"),
        url="/weekly-targets",
        icon="fa-bullseye",
    ),
    ToolRegistryEntry(
        id="weekly_review",
        blueprint="weekly_review",
        title="Weekly Prep Review & Reflection",
        category="Planning & Habits",
        description="Summarize weekly prep wins, blockers, and shareable accountability recaps.",
        keywords=("weekly", "review", "reflection", "summary", "progress"),
        url="/weekly-review",
        icon="fa-calendar-week",
    ),
    ToolRegistryEntry(
        id="roadmap_checkpoints",
        blueprint="roadmap_checkpoints",
        title="Roadmap Weekly Checkpoints",
        category="Planning & Habits",
        description="Take quick five-question mastery checkpoints tied to weekly roadmap skill topics.",
        keywords=("roadmap", "checkpoints", "quiz", "weekly", "revision"),
        url="/history",
        icon="fa-flag-checkered",
    ),
    ToolRegistryEntry(
        id="course_tracker",
        blueprint="course_tracker",
        title="Course & Certification Tracker",
        category="Planning & Habits",
        description="Track MOOCs, certifications, and project completion linked to roadmap skills.",
        keywords=("courses", "mooc", "certifications", "learning", "tracker"),
        url="/courses",
        icon="fa-certificate",
    ),
    ToolRegistryEntry(
        id="habit_stacking",
        blueprint="habit_stacking",
        title="Prep Habit Stacking",
        category="Planning & Habits",
        description="Attach short daily DSA and aptitude blocks to existing campus routines.",
        keywords=("habits", "routine", "consistency", "daily", "schedule"),
        url="/habit-stacking",
        icon="fa-repeat",
    ),
    ToolRegistryEntry(
        id="study_ritual",
        blueprint="study_ritual",
        title="Focused Study Rituals",
        category="Planning & Habits",
        description="Build repeatable warm-up and cooldown checklists for distraction-free study sessions.",
        keywords=("study", "ritual", "focus", "pomodoro", "routine"),
        url="/study-rituals",
        icon="fa-mug-hot",
    ),
    ToolRegistryEntry(
        id="distraction_analyzer",
        blueprint="distraction_analyzer",
        title="Focus & Distraction Analyzer",
        category="Planning & Habits",
        description="Identify common study interruptions and design environment guardrails.",
        keywords=("distraction", "focus", "productivity", "time management"),
        url="/distraction-analyzer",
        icon="fa-hourglass-start",
    ),
    ToolRegistryEntry(
        id="group_study",
        blueprint="group_study",
        title="Peer Group Study Rooms",
        category="Planning & Habits",
        description="Coordinate mock sessions, problem sets, and accountability with campus study peers.",
        keywords=("group study", "peers", "accountability", "partner", "team"),
        url="/group-study",
        icon="fa-users",
    ),
    ToolRegistryEntry(
        id="vark_quiz",
        blueprint="vark_quiz",
        title="VARK Learning Style Quiz",
        category="Planning & Habits",
        description="Discover whether visual, auditory, reading, or kinesthetic study aids help you fastest.",
        keywords=("vark", "learning style", "quiz", "study methods"),
        url="/vark-quiz",
        icon="fa-lightbulb",
    ),
    ToolRegistryEntry(
        id="sms_reminders",
        blueprint="sms_reminders",
        title="SMS & Deadline Reminder Preferences",
        category="Planning & Habits",
        description="Configure deadline alerts, streak reminders, and message quiet hours.",
        keywords=("sms", "reminders", "alerts", "deadlines", "notifications"),
        url="/sms-reminders",
        icon="fa-comment-sms",
    ),
    ToolRegistryEntry(
        id="dashboard_layout",
        blueprint="dashboard_layout",
        title="Customize Dashboard Cards",
        category="Planning & Habits",
        description="Reorder or hide dashboard widgets so your highest-priority tools stay up front.",
        keywords=("dashboard", "layout", "customize", "cards", "widgets"),
        url="/dashboard-layout",
        icon="fa-table-cells",
    ),

    # --- Guides & Community ---
    ToolRegistryEntry(
        id="tools_directory",
        blueprint="tools_directory",
        title="All Tools Directory",
        category="Guides & Community",
        description="Search and filter every placement feature across the platform from one registry.",
        keywords=("tools", "directory", "search", "catalog", "features", "hub"),
        url="/tools",
        icon="fa-grip",
    ),
    ToolRegistryEntry(
        id="role_explainers",
        blueprint="role_explainers",
        title="Tech Role Explainers",
        category="Guides & Community",
        description="Compare SDE, Data Analyst, ML, Product, and DevOps responsibilities and expectations.",
        keywords=("roles", "sde", "data", "ml", "devops", "career paths"),
        url="/roles",
        icon="fa-id-badge",
    ),
    ToolRegistryEntry(
        id="senior_stories",
        blueprint="senior_stories",
        title="Placed Senior Stories",
        category="Guides & Community",
        description="Read preparation timelines, mistakes, and candid advice from placed campus seniors.",
        keywords=("stories", "seniors", "alumni", "journeys", "advice", "experiences"),
        url="/senior-stories",
        icon="fa-book-open",
    ),
    ToolRegistryEntry(
        id="post_drive_feedback",
        blueprint="post_drive_feedback",
        title="Post-Drive Student Feedback",
        category="Guides & Community",
        description="Share structured drive feedback to help upcoming batches prepare accurately.",
        keywords=("feedback", "drive", "rounds", "experience", "campus"),
        url="/post-drive-feedback",
        icon="fa-comment-dots",
    ),
    ToolRegistryEntry(
        id="startup_hiring",
        blueprint="startup_hiring",
        title="Startup Hiring Guide",
        category="Guides & Community",
        description="Understand early-stage startup interviews, take-home tasks, equity, and outreach.",
        keywords=("startup", "equity", "take-home", "early-stage", "hiring"),
        url="/startup-hiring",
        icon="fa-rocket",
    ),
    ToolRegistryEntry(
        id="founder_path",
        blueprint="founder_path",
        title="Founder & Campus Incubator Path",
        category="Guides & Community",
        description="Compare startup vs. placement paths with validation checklists and campus incubators.",
        keywords=("founder", "entrepreneurship", "incubator", "funding", "startup"),
        url="/founder-path",
        icon="fa-seedling",
    ),
    ToolRegistryEntry(
        id="freelance_guide",
        blueprint="freelance_guide",
        title="Student Freelance Guide",
        category="Guides & Community",
        description="Review scoping, contracts, invoicing, and portfolio tips for student freelance work.",
        keywords=("freelance", "clients", "contracts", "gigs", "income"),
        url="/freelance-guide",
        icon="fa-laptop-code",
    ),
    ToolRegistryEntry(
        id="higher_studies",
        blueprint="higher_studies",
        title="MS / MBA / GATE Higher Studies Guide",
        category="Guides & Community",
        description="Weigh higher studies timelines, exams, and SOP prep alongside campus placements.",
        keywords=("ms", "mba", "gate", "gre", "higher studies", "masters"),
        url="/higher-studies",
        icon="fa-university",
    ),
    ToolRegistryEntry(
        id="funding_mentorship",
        blueprint="funding_mentorship",
        title="Fellowships, Grants & Mentorship",
        category="Guides & Community",
        description="Browse vetted student fellowships, research grants, and open-source mentorships.",
        keywords=("funding", "grants", "fellowships", "mentorship", "scholarships"),
        url="/funding-programmes",
        icon="fa-hand-holding-heart",
    ),

    # --- Account & System ---
    ToolRegistryEntry(
        id="auth",
        blueprint="auth",
        title="Profile, Security & Notifications",
        category="Account & System",
        description="Manage student profile, 2FA recovery, coding handles, privacy, and alert categories.",
        keywords=("profile", "login", "2fa", "settings", "privacy", "notifications"),
        url="/profile",
        icon="fa-user-gear",
    ),
    ToolRegistryEntry(
        id="reports",
        blueprint="reports",
        title="Downloadable Reports & Weekly Digest",
        category="Account & System",
        description="Export PDF, Markdown, JSON readiness reports, certificates, and summary digests.",
        keywords=("reports", "pdf", "markdown", "export", "certificate", "digest"),
        url="/reports/weekly-summary",
        icon="fa-file-export",
    ),
    ToolRegistryEntry(
        id="api",
        blueprint="api",
        title="Search, Health Status & OpenAPI Docs",
        category="Account & System",
        description="Search platform content, inspect live service uptime, and browse interactive API docs.",
        keywords=("search", "status", "health", "uptime", "openapi", "swagger"),
        url="/status",
        icon="fa-heart-pulse",
    ),
    ToolRegistryEntry(
        id="pwa",
        blueprint="pwa",
        title="Offline & Installable App Support",
        category="Account & System",
        description="Access cached practice checklists and installable PWA support on low connectivity.",
        keywords=("pwa", "offline", "mobile", "service worker", "install"),
        url="/offline",
        icon="fa-mobile-screen",
    ),
    ToolRegistryEntry(
        id="contributors",
        blueprint="contributors",
        title="Open-Source Contributors Hall",
        category="Account & System",
        description="Recognize community contributors who build and maintain placement features.",
        keywords=("contributors", "open source", "github", "community"),
        url="/contributors",
        icon="fa-code-branch",
    ),
    ToolRegistryEntry(
        id="email_preview",
        blueprint="email_preview",
        title="Notification Email Preview",
        category="Account & System",
        description="Inspect rendered reminder and digest email templates safely in the browser.",
        keywords=("email", "preview", "templates", "notifications", "digest"),
        url="/email-preview",
        icon="fa-envelope-circle-check",
    ),

    # --- Admin & TPO ---
    ToolRegistryEntry(
        id="admin",
        blueprint="admin",
        title="Admin Console & AI Telemetry",
        category="Admin & TPO",
        description="Manage feature flags, user moderation, backups, company guides, and AI usage metrics.",
        keywords=("admin", "metrics", "users", "moderation", "feature flags", "backups"),
        url="/admin/ai-metrics",
        icon="fa-user-shield",
    ),
    ToolRegistryEntry(
        id="tpo_analytics",
        blueprint="tpo_analytics",
        title="Institution & TPO Analytics",
        category="Admin & TPO",
        description="Inspect campus-wide placement readiness cohorts, company engagement, and drive trends.",
        keywords=("tpo", "institution", "analytics", "cohort", "placement cell"),
        url="/institution/analytics",
        icon="fa-chart-pie",
    ),
    ToolRegistryEntry(
        id="placement_broadcast",
        blueprint="placement_broadcast",
        title="Placement Cell Broadcasts",
        category="Admin & TPO",
        description="Publish urgent campus drive announcements and track student acknowledgement status.",
        keywords=("broadcast", "announcements", "tpo", "alerts", "drives"),
        url="/admin/broadcasts",
        icon="fa-tower-broadcast",
    ),
    ToolRegistryEntry(
        id="drive_student_export",
        blueprint="drive_student_export",
        title="Drive Student Shortlist Export",
        category="Admin & TPO",
        description="Export verified eligible student rosters cleanly for visiting recruiters.",
        keywords=("export", "shortlist", "csv", "recruiters", "drives"),
        url="/admin/drive-exports",
        icon="fa-file-csv",
    ),
    ToolRegistryEntry(
        id="admin_support_view",
        blueprint="admin_support_view",
        title="Read-Only Admin Support View",
        category="Admin & TPO",
        description="Troubleshoot student issues in audited read-only impersonation mode.",
        keywords=("support", "read-only", "impersonation", "troubleshooting", "admin"),
        url="/admin/support-view",
        icon="fa-headset",
    ),
    ToolRegistryEntry(
        id="admin_audit_log",
        blueprint="admin_audit_log",
        title="Admin Audit Log & CSV Export",
        category="Admin & TPO",
        description="Inspect chronological admin actions with user/date filters and CSV export.",
        keywords=("audit", "logs", "security", "compliance", "csv"),
        url="/admin/audit-log",
        icon="fa-clipboard-list",
    ),
    ToolRegistryEntry(
        id="question_difficulty",
        blueprint="question_difficulty",
        title="Question Difficulty Calibration",
        category="Admin & TPO",
        description="Review student difficulty ratings and resolve high-disagreement practice questions.",
        keywords=("difficulty", "calibration", "questions", "moderation", "ratings"),
        url="/admin/question-disagreements",
        icon="fa-sliders",
    ),
    ToolRegistryEntry(
        id="weekly_digest",
        blueprint="weekly_digest",
        title="Weekly Placement Officer Digest",
        category="Admin & TPO",
        description="Generate and send weekly cohort progress summaries for coordinators and staff.",
        keywords=("digest", "weekly", "tpo", "summary", "email"),
        url="/admin/weekly-digest",
        icon="fa-newspaper",
    ),
)


def get_all_tools() -> List[Dict[str, Any]]:
    """Return every tool entry from the single registry as plain dictionaries."""
    return [entry.to_dict() for entry in TOOLS_REGISTRY]


def get_tool_categories() -> List[Dict[str, Any]]:
    """Return ordered categories with per-category tool counts derived from the registry."""
    counts = Counter(entry.category for entry in TOOLS_REGISTRY)
    ordered = [cat for cat in CATEGORY_ORDER if counts.get(cat, 0) > 0]
    for cat in sorted(counts):
        if cat not in ordered:
            ordered.append(cat)
    return [{"name": cat, "count": counts[cat]} for cat in ordered]


def filter_tools(query: str = "", category: str = "") -> List[Dict[str, Any]]:
    """Filter registry entries by keyword query and optional category name."""
    q = str(query or "").strip().lower()
    cat = str(category or "").strip().lower()
    if cat == "all":
        cat = ""

    results: List[Dict[str, Any]] = []
    for entry in TOOLS_REGISTRY:
        if cat and entry.category.lower() != cat:
            continue
        if q:
            haystack = " ".join(
                [
                    entry.title,
                    entry.category,
                    entry.description,
                    entry.blueprint,
                    *entry.keywords,
                ]
            ).lower()
            terms = [t for t in q.split() if t]
            if not all(term in haystack for term in terms):
                continue
        results.append(entry.to_dict())
    return results


def discover_registered_blueprint_names_static(repo_root: Optional[Path] = None) -> List[str]:
    """Resolve all registered Flask blueprint names statically from ``routes/__init__.py``."""
    root = repo_root or Path(__file__).resolve().parents[1]
    init_path = root / "routes" / "__init__.py"
    init_txt = init_path.read_text(encoding="utf-8")

    imports: Dict[str, str] = {}
    for m in re.finditer(r"from\s+(\.?[\w\.]+)\s+import\s+([^\n(]+)", init_txt):
        mod, names = m.group(1), m.group(2)
        resolved_mod = ("routes." + mod[1:]) if mod.startswith(".") else mod
        for token in re.split(r"[,\s]+", names):
            if token.endswith("_bp"):
                imports[token] = resolved_mod
    for m in re.finditer(r"from\s+(\.?[\w\.]+)\s+import\s*\(([^)]+)\)", init_txt, re.S):
        mod, block = m.group(1), m.group(2)
        resolved_mod = ("routes." + mod[1:]) if mod.startswith(".") else mod
        for token in re.split(r"[,\s]+", block):
            if token.endswith("_bp"):
                imports[token] = resolved_mod

    bp_vars = re.findall(r"app\.register_blueprint\(\s*([a-zA-Z_][a-zA-Z0-9_]*)", init_txt)
    discovered: List[str] = []
    for var in bp_vars:
        mod = imports.get(var)
        if not mod:
            continue
        mod_file = root / (mod.replace(".", "/") + ".py")
        if not mod_file.exists():
            mod_file = root / mod.replace(".", "/") / "__init__.py"
        if not mod_file.exists():
            continue
        mod_txt = mod_file.read_text(encoding="utf-8", errors="ignore")
        bm = re.search(
            rf"{re.escape(var)}\s*=\s*Blueprint\(\s*[\"']([^\"']+)[\"']",
            mod_txt,
        )
        if bm:
            discovered.append(bm.group(1))
    return discovered


def audit_registry_against_blueprints(registered_blueprints: Iterable[str]) -> Dict[str, Any]:
    """Verify every registered blueprint appears exactly once in ``TOOLS_REGISTRY``."""
    registered_list = list(registered_blueprints)
    reg_counts = Counter(entry.blueprint for entry in TOOLS_REGISTRY)
    duplicates = sorted(bp for bp, count in reg_counts.items() if count > 1)
    registered_set = set(registered_list)
    registry_set = set(reg_counts.keys())
    missing = sorted(registered_set - registry_set)
    extra = sorted(registry_set - registered_set)
    return {
        "valid": not missing and not duplicates and not extra,
        "missing": missing,
        "duplicates": duplicates,
        "extra": extra,
        "total_blueprints": len(registered_set),
        "total_registry": len(TOOLS_REGISTRY),
    }
