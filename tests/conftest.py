"""
Shared pytest fixtures and Gemini API client mocking utilities for agent test suite.
"""

import atexit
import json
import os
import tempfile
from pathlib import Path
import shutil
import sys
import tempfile

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from utils.test_storage_guard import (
    ProjectStorageLeakError,
    apply_temp_storage_paths,
    assert_no_directory_mutations,
    capture_directory_snapshot,
    seed_session_temp_env,
)

# Seed isolated session temp directories BEFORE importing config or app so
# module-level writable path resolution never creates files inside the repo.
_SESSION_STORAGE_DIR = Path(tempfile.mkdtemp(prefix="agy_pytest_session_"))
atexit.register(shutil.rmtree, _SESSION_STORAGE_DIR, ignore_errors=True)
seed_session_temp_env(_SESSION_STORAGE_DIR)

os.environ.setdefault("FLASK_SECRET_KEY", "test-secret-key-12345")
os.environ.setdefault("GEMINI_API_KEY", "")
os.environ.setdefault("GEMINI_RETRY_INITIAL_DELAY", "0.001")
os.environ.setdefault("GEMINI_RETRY_MAX_DELAY", "10.0")

# Isolate SQLite default DB path per pytest-xdist worker so parallel tests do not contend (#2941).
_XDIST_WORKER = (os.environ.get("PYTEST_XDIST_WORKER") or "").strip()
_DB_URL = (os.environ.get("DATABASE_URL") or "").strip().lower()
if _XDIST_WORKER and not _DB_URL.startswith(("postgresql://", "postgres://")):
    _worker_dir = os.path.join(tempfile.gettempdir(), f"aicpa_{_XDIST_WORKER}_{os.getpid()}")
    os.makedirs(_worker_dir, exist_ok=True)
    os.environ.setdefault("DATABASE_PATH", os.path.join(_worker_dir, "placement_agent.db"))

import json
import pytest
from google.genai.errors import APIError


@pytest.fixture(scope="session", autouse=True)
def guard_project_data_folders():
    """Fail the test session if any test creates or modifies files in data/uploads/reports/backups (#2940)."""
    before_snapshot = capture_directory_snapshot(_PROJECT_ROOT)
    yield
    try:
        assert_no_directory_mutations(_PROJECT_ROOT, before_snapshot)
    except ProjectStorageLeakError as exc:
        pytest.fail(str(exc), pytrace=False)


@pytest.fixture(autouse=True)
def isolated_storage_paths(tmp_path):
    """Redirect all configurable storage paths to an isolated temp directory per test (#2940)."""
    import config

    app_mod = sys.modules.get("app")
    app_obj = getattr(app_mod, "app", None) if app_mod is not None else None
    with apply_temp_storage_paths(tmp_path, config_module=config, app=app_obj) as paths:
        yield paths


@pytest.fixture(autouse=True)
def reset_rate_limiter_fixture():
    """Reset rate limiter state before each test to prevent 429 rate limit leakage across tests."""
    from utils.rate_limiter import limiter
    from utils.submission_guard import clear_submission_tokens
    limiter.reset()
    clear_submission_tokens()
    yield
    limiter.reset()
    clear_submission_tokens()


@pytest.fixture(autouse=True)
def reset_csrf_testing_state():
    """Ensure CSRF is disabled by default across unit tests unless explicitly enabled."""
    from app import app
    prev_state = app.config.get("WTF_CSRF_ENABLED")
    app.config["WTF_CSRF_ENABLED"] = False
    yield
    if prev_state is not None:
        app.config["WTF_CSRF_ENABLED"] = prev_state
    else:
        app.config.pop("WTF_CSRF_ENABLED", None)


@pytest.fixture(autouse=True)
def reset_shared_app_and_module_state():
    """Restore mutable app config keys and clear in-memory caches between tests (#3393)."""
    from app import app

    tracked_keys = (
        "ALLOWED_EMAIL_DOMAINS",
        "TESTING_BYPASS_VERIFICATION",
        "ENFORCE_CONSENT_IN_TESTS",
        "SECRET_KEY",
    )
    sentinel = object()
    saved_config = {k: app.config.get(k, sentinel) for k in tracked_keys}

    def _clear_in_memory_stores():
        store_targets = (
            ("routes.common", "_RESUME_REVIEW_CACHE"),
            ("utils.format_checker", "_UPLOAD_FORMAT_CACHE"),
            ("utils.question_difficulty_feedback", "_FEEDBACK_STORE"),
            ("utils.interview_mistake_journal", "_MISTAKE_STORE"),
            ("utils.unsaved_work_recovery", "_DRAFTS_STORE"),
        )
        for mod_name, attr_name in store_targets:
            mod = sys.modules.get(mod_name)
            if mod is not None:
                store = getattr(mod, attr_name, None)
                if hasattr(store, "clear"):
                    store.clear()

    _clear_in_memory_stores()
    yield
    _clear_in_memory_stores()
    for key, orig_val in saved_config.items():
        if orig_val is sentinel:
            app.config.pop(key, None)
        else:
            app.config[key] = orig_val


@pytest.fixture(autouse=True)
def reset_login_testing_state():
    """Ensure login enforcement is reset between tests to prevent test pollution."""
    from app import app
    prev_enforce_login = app.config.get("ENFORCE_LOGIN_IN_TESTS")
    prev_student_isolation = app.config.get("ENFORCE_STUDENT_ISOLATION")
    app.config["TESTING"] = True
    app.config["ENFORCE_LOGIN_IN_TESTS"] = False
    yield
    if prev_enforce_login is not None:
        app.config["ENFORCE_LOGIN_IN_TESTS"] = prev_enforce_login
    else:
        app.config.pop("ENFORCE_LOGIN_IN_TESTS", None)
    if prev_student_isolation is not None:
        app.config["ENFORCE_STUDENT_ISOLATION"] = prev_student_isolation
    else:
        app.config.pop("ENFORCE_STUDENT_ISOLATION", None)


@pytest.fixture
def app_factory():
    """Returns the Flask application factory `create_app` for isolated configuration tests (#2081)."""
    from routes import create_app

    return create_app


@pytest.fixture
def app(app_factory):
    """Creates a configured Flask test app instance via the application factory (#2081)."""
    return app_factory(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "ENFORCE_LOGIN_IN_TESTS": False,
        }
    )


@pytest.fixture
def client(app):
    """Provides a fresh, isolated test client created from the factory app (#2081)."""
    with app.test_client() as c:
        yield c


@pytest.fixture(autouse=True)
def reset_in_memory_session_comparisons():
    """Ensure in-memory resume comparisons are reset between tests to prevent cross-test leakage."""
    try:
        from utils.session_resume_comparator import _SESSION_COMPARISON_CACHE
        _SESSION_COMPARISON_CACHE.clear()
    except (ImportError, AttributeError):
        pass
    yield
    try:
        from utils.session_resume_comparator import _SESSION_COMPARISON_CACHE
        _SESSION_COMPARISON_CACHE.clear()
    except (ImportError, AttributeError):
        pass


def _reset_postgres_tables_if_active() -> None:
    """Truncates application tables on PostgreSQL so CI tests run isolated."""
    url = (os.getenv("DATABASE_URL") or "").strip().lower()
    if not url.startswith(("postgresql://", "postgres://")):
        return
    try:
        from db.connection import create_connection, list_tables
        from db.migrations import init_db
        init_db()
        with create_connection() as conn:
            cur = conn.cursor()
            tables = [t for t in list_tables(cur) if t != "schema_migrations"]
            if tables:
                quoted = ", ".join(f'"{t}"' for t in tables)
                cur.execute(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE")
                from db.cohorts import _seed_cohort_benchmarks
                _seed_cohort_benchmarks(cur)
                conn.commit()
    except Exception:
        pass


@pytest.fixture(autouse=True)
def isolate_postgres_between_tests(request):
    """When running tests against PostgreSQL in CI, reset table state between tests."""
    mod_name = getattr(request.module, "__name__", "")
    if not mod_name.endswith("test_serverless_db_persistence"):
        _reset_postgres_tables_if_active()
    yield



class MockGeminiResponse:
    """Mock of google.genai.types.GenerateContentResponse."""
    def __init__(self, text: str):
        self.text = text


class MockGeminiModels:
    """Mock of google.genai.Client.models service."""
    def __init__(self, response_text: str = "", side_effect=None):
        self.response_text = response_text
        self.side_effect = side_effect
        self.last_prompt = None
        self.last_config = None
        self.call_count = 0

    def generate_content(self, model=None, contents=None, config=None):
        self.call_count += 1
        self.last_prompt = contents
        self.last_config = config
        if self.side_effect:
            if isinstance(self.side_effect, list):
                if self.side_effect:
                    item = self.side_effect.pop(0)
                    if isinstance(item, Exception) or (isinstance(item, type) and issubclass(item, Exception)):
                        raise item
                    if isinstance(item, str):
                        return MockGeminiResponse(item)
                    return item
            elif isinstance(self.side_effect, Exception) or (isinstance(self.side_effect, type) and issubclass(self.side_effect, Exception)):
                raise self.side_effect
            elif callable(self.side_effect):
                res = self.side_effect(model=model, contents=contents, config=config)
                if isinstance(res, Exception):
                    raise res
                return res
        return MockGeminiResponse(self.response_text)

    def generate_content_stream(self, model=None, contents=None, config=None):
        self.call_count += 1
        self.last_prompt = contents
        self.last_config = config
        if self.side_effect:
            if isinstance(self.side_effect, Exception) or (isinstance(self.side_effect, type) and issubclass(self.side_effect, Exception)):
                raise self.side_effect
            elif callable(self.side_effect):
                res = self.side_effect(model=model, contents=contents, config=config)
                if isinstance(res, Exception):
                    raise res
        yield MockGeminiResponse(self.response_text)


class MockGeminiClient:
    """Mock of google.genai.Client."""
    def __init__(self, response_text: str = "", side_effect: Exception = None):
        self.models = MockGeminiModels(response_text=response_text, side_effect=side_effect)


@pytest.fixture
def sample_coordinator_json():
    """Fixed JSON fixture representing a complete structured Gemini placement analysis response."""
    return {
        "resume_analysis": {
            "ats_score": 85,
            "summary": "Demonstrates strong foundational knowledge in backend software engineering.",
            "strengths": ["Python", "Flask", "REST APIs", "SQL"],
            "weaknesses": ["Kubernetes", "AWS Cloud Services"],
            "grammar_suggestions": ["Use stronger action verbs in bullet points."],
            "formatting_suggestions": ["Keep consistent font size across headings."],
            "project_feedback": "Projects show good understanding of API design and data modeling.",
            "experience_feedback": "Professional experience highlights relevant engineering contributions.",
            "missing_skills": ["Docker", "Kubernetes"],
            "overall_recommendation": "Tailor resume keywords to target enterprise roles."
        },
        "job_match": {
            "match_percentage": 78,
            "matched_skills": ["Python", "Flask", "SQL"],
            "missing_skills": ["Docker", "Kubernetes"],
            "required_certifications": ["AWS Certified Developer"],
            "recommended_improvements": ["Build a containerized microservice project."],
            "top_5_resume_changes": [
                "Highlight backend API project at the top.",
                "Quantify impact with percentage improvements.",
                "List Python and SQL in the primary skills section.",
                "Mention unit testing experience.",
                "Add link to GitHub repository."
            ]
        },
        "skill_gap": [
            {
                "skill": "Docker & Containerization",
                "importance": "High",
                "difficulty": "Medium",
                "learning_time": "2 weeks",
                "learning_resource": "Official Docker Documentation",
                "project_suggestion": "Containerize a Flask application with docker-compose.",
                "priority": "High"
            },
            {
                "skill": "Kubernetes Orchestration",
                "importance": "Medium",
                "difficulty": "Hard",
                "learning_time": "3 weeks",
                "learning_resource": "Kubernetes Basics Tutorial",
                "project_suggestion": "Deploy a container cluster on minikube.",
                "priority": "Medium"
            }
        ],
        "learning_roadmap": [
            {
                "week": "Week 1",
                "topics": ["Advanced Data Structures & Python Internals"],
                "coding_practice": ["LeetCode 1: Two Sum", "LeetCode 20: Valid Parentheses"],
                "mini_projects": ["In-memory caching utility"],
                "interview_questions": ["Explain Python GIL and memory management"],
                "revision_tasks": ["Review time complexities of Python dict operations"],
                "estimated_hours": 12
            },
            {
                "week": "Week 2",
                "topics": ["RESTful API Architecture & Authentication"],
                "coding_practice": ["LeetCode 206: Reverse Linked List"],
                "mini_projects": ["JWT-authenticated REST API"],
                "interview_questions": ["Explain idempotency in HTTP methods"],
                "revision_tasks": ["Practice HTTP status code selection"],
                "estimated_hours": 10
            },
            {
                "week": "Week 3",
                "topics": ["Relational Database Design & Indexing"],
                "coding_practice": ["LeetCode 146: LRU Cache"],
                "mini_projects": ["Database schema design for e-commerce"],
                "interview_questions": ["Explain B-tree indexing and query optimization"],
                "revision_tasks": ["Write complex SQL joins and aggregations"],
                "estimated_hours": 14
            },
            {
                "week": "Week 4",
                "topics": ["Docker & Microservices Architecture"],
                "coding_practice": ["LeetCode 200: Number of Islands"],
                "mini_projects": ["Multi-container web service"],
                "interview_questions": ["Difference between container and virtual machine"],
                "revision_tasks": ["Practice writing optimized Dockerfiles"],
                "estimated_hours": 12
            },
            {
                "week": "Week 5",
                "topics": ["System Design & Scalability Patterns"],
                "coding_practice": ["LeetCode 23: Merge k Sorted Lists"],
                "mini_projects": ["URL shortener system design"],
                "interview_questions": ["How would you design a distributed rate limiter?"],
                "revision_tasks": ["Review CAP theorem and consistency models"],
                "estimated_hours": 15
            },
            {
                "week": "Week 6",
                "topics": ["Mock Interviews & Behavioral STAR Stories"],
                "coding_practice": ["Timed technical mock interview problems"],
                "mini_projects": ["Portfolio presentation polish"],
                "interview_questions": ["Tell me about a time you handled a production outage."],
                "revision_tasks": ["Rehearse STAR responses for past accomplishments"],
                "estimated_hours": 10
            }
        ],
        "interview_questions": {
            "hr": [
                "Tell me about yourself and your technical background.",
                "Why are you interested in this engineering role?",
                "What are your greatest technical strengths and areas for growth?",
                "Where do you see yourself technically in three to five years?",
                "How do you prioritize competing deadlines during project crunches?"
            ],
            "technical": [
                "Explain how Python handles memory allocation and garbage collection.",
                "What are the differences between optimistic and pessimistic concurrency control?",
                "How does database indexing impact write performance versus read latency?",
                "Describe the architecture of a resilient microservice system.",
                "How would you diagnose and resolve a memory leak in a Flask service?"
            ],
            "behavioral": [
                "Describe a time you had a technical disagreement with a team member.",
                "Tell me about a challenging bug you diagnosed under strict deadline pressure.",
                "Give an example of when you had to quickly learn a new language or framework.",
                "Describe a project deliverable that did not go according to plan.",
                "How do you handle critical code review feedback on your pull requests?"
            ]
        },
        "overall_recommendation_summary": "The candidate has strong backend engineering foundations with clear progression paths in containerization and system design."
    }


@pytest.fixture
def sample_interview_eval_json():
    """Fixed JSON fixture representing Gemini live interview answer evaluation response."""
    return {
        "confidence_score": 88,
        "communication_score": 85,
        "technical_accuracy": 92,
        "verbal_clarity_score": 86,
        "filler_words_detected": ["um", "like"],
        "filler_word_count": 2,
        "star_method_analysis": {
            "used_star": True,
            "feedback": "STAR method clearly observed with structured situation and measurable impact."
        },
        "suggestions": [
            "Elaborate more on distributed caching trade-offs.",
            "Quantify throughput improvements in numbers."
        ],
        "feedback": "Articulate explanation of caching strategies with solid technical reasoning."
    }


@pytest.fixture
def mock_gemini_client(monkeypatch):
    """
    Factory fixture to mock utils.gemini.get_gemini_client with fixed JSON or exceptions.
    Returns a helper function configure_mock(payload=..., side_effect=...).
    """
    def _configure(payload=None, text=None, side_effect=None):
        if payload is not None:
            response_text = json.dumps(payload)
        elif text is not None:
            response_text = text
        else:
            response_text = "{}"

        fake_client = MockGeminiClient(response_text=response_text, side_effect=side_effect)
        monkeypatch.setattr("utils.gemini.get_gemini_client", lambda: fake_client)
        return fake_client

    return _configure
