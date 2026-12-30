import logging
import os
import tempfile
from typing import Mapping, Optional
from pathlib import Path
try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional in lightweight test/CLI environments
    def load_dotenv(*args, **kwargs):
        return False

# Project version
__version__ = "1.0.0"

# Load environment variables from .env
load_dotenv()

class Config:
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "dev-secret-key-change-in-production")
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    DATABASE_PATH = os.getenv("DATABASE_PATH", os.path.join("data", "campus_agent.db"))
    SQLITE_BUSY_TIMEOUT_MS = max(1000, int(os.getenv("SQLITE_BUSY_TIMEOUT_MS", "10000")))
    SQLITE_CONNECTION_TIMEOUT = max(10.0, SQLITE_BUSY_TIMEOUT_MS / 1000.0)
    DATABASE_URL = (
        os.getenv("DATABASE_URL")
        or os.getenv("POSTGRES_URL")
        or os.getenv("POSTGRES_PRISMA_URL")
        or ""
    ).strip()

    # Resume Upload & Pasted Text Bounds
    MAX_UPLOAD_SIZE_MB = int(os.getenv("MAX_UPLOAD_SIZE_MB", "5"))
    MIN_PDF_TEXT_CHARS = int(os.getenv("MIN_PDF_TEXT_CHARS", "100"))
    MAX_PASTED_RESUME_CHARS = int(os.getenv("MAX_PASTED_RESUME_CHARS", "15000"))
    MIN_PASTED_RESUME_CHARS = int(os.getenv("MIN_PASTED_RESUME_CHARS", "100"))
    TIMELINE_GAP_THRESHOLD_MONTHS = max(1, int(os.getenv("TIMELINE_GAP_THRESHOLD_MONTHS", "6")))
    MAX_DOCX_ENTRIES = int(os.getenv("MAX_DOCX_ENTRIES", "500"))
    MAX_DOCX_UNCOMPRESSED_BYTES = int(os.getenv("MAX_DOCX_UNCOMPRESSED_BYTES", "26214400"))
    MAX_DOCX_COMPRESSION_RATIO = float(os.getenv("MAX_DOCX_COMPRESSION_RATIO", "100.0"))

    # Structured Logging Configuration (DEBUG, INFO, WARNING, ERROR, CRITICAL)
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

    # Prompt Version & User-Isolated Analysis Cache Settings
    PROMPT_VERSION = os.getenv("PROMPT_VERSION", "2026.12.1")
    ANALYSIS_CACHE_ENABLED = os.getenv("ANALYSIS_CACHE_ENABLED", "true").lower() == "true"
    ANALYSIS_CACHE_TTL_SECONDS = int(os.getenv("ANALYSIS_CACHE_TTL_SECONDS", "86400"))
    # Environment & Demo Isolation Controls (fail-closed outside development/test)
    APP_ENV = os.getenv("APP_ENV", os.getenv("FLASK_ENV", "production")).lower()
    ALLOW_DEMO_RESET = os.getenv("ALLOW_DEMO_RESET", "true").lower() == "true"
    # Flask Debug Configuration (fail-closed in production)
    _raw_debug = os.getenv("FLASK_DEBUG", "").strip().lower()
    _is_prod = (
        os.getenv("VERCEL") == "1"
        or APP_ENV == "production"
    )
    if _is_prod:
        DEBUG = False
    elif _raw_debug in ("1", "true", "yes", "on"):
        DEBUG = True
    elif APP_ENV == "development":
        DEBUG = True
    else:
        DEBUG = False

    # Performance Monitoring Configuration
    PERF_MONITORING_ENABLED = os.getenv("PERF_MONITORING_ENABLED", "true").lower() == "true"
    SLOW_REQUEST_THRESHOLD_MS = float(os.getenv("SLOW_REQUEST_THRESHOLD_MS", "1500.0"))
    SLOW_DB_THRESHOLD_MS = float(os.getenv("SLOW_DB_THRESHOLD_MS", "100.0"))
    PERF_WINDOW_SIZE = int(os.getenv("PERF_WINDOW_SIZE", "250"))
    SLOW_QUERY_LOGGING_ENABLED = os.getenv("SLOW_QUERY_LOGGING_ENABLED", "false").lower() in ("true", "1", "yes")
    SLOW_QUERY_THRESHOLD_MS = float(os.getenv("SLOW_QUERY_THRESHOLD_MS", "100.0"))
# Base project directory
BASE_DIR = Path(__file__).resolve().parent


def is_serverless_environment(environ: Optional[Mapping[str, str]] = None) -> bool:
    """Returns True when running on Vercel, AWS Lambda, or other ephemeral serverless hosts (#2078)."""
    env = environ if environ is not None else os.environ
    return (
        env.get("VERCEL") == "1"
        or bool(env.get("AWS_LAMBDA_FUNCTION_NAME"))
        or bool(env.get("NETLIFY"))
        or env.get("SERVERLESS", "").strip().lower() in ("1", "true", "yes")
    )


def resolve_writable_paths(
    environ: Optional[Mapping[str, str]] = None,
    base_dir: Optional[Path] = None,
    create_dirs: bool = True,
) -> dict:
    """
    Resolves writable storage paths (`STORAGE_DIR`, `UPLOAD_FOLDER`, `REPORT_FOLDER`,
    `BACKUP_DIR`, `DATABASE_PATH`) with explicit env overrides and a temporary directory
    default on serverless/read-only filesystems (#2078).
    """
    env = environ if environ is not None else os.environ
    root_dir = Path(base_dir) if base_dir is not None else BASE_DIR
    serverless = is_serverless_environment(env)

    if env.get("STORAGE_DIR"):
        storage_dir = Path(env["STORAGE_DIR"])
    elif serverless:
        if os.name == "nt":
            storage_dir = Path(tempfile.gettempdir()) / "placement_agent_serverless"
        else:
            storage_dir = Path(tempfile.gettempdir())
    else:
        storage_dir = root_dir

    def _pick_dir(env_name: str, subdir: str, base: Path) -> Path:
        raw = (env.get(env_name) or "").strip()
        return Path(raw) if raw else (base / subdir)

    upload_dir = _pick_dir("UPLOAD_FOLDER", "uploads", storage_dir)
    report_dir = _pick_dir("REPORT_FOLDER", "reports", storage_dir)
    backup_dir = _pick_dir("BACKUP_DIR", "backups", storage_dir)
    db_path = Path((env.get("DATABASE_PATH") or "").strip() or str(storage_dir / "placement_agent.db"))
    dev_db_path = storage_dir / "placement_agent_dev.db"
    used_temp_fallback = False

    if create_dirs:
        try:
            for d in (upload_dir, report_dir, backup_dir, db_path.parent):
                d.mkdir(parents=True, exist_ok=True)
        except (PermissionError, OSError):
            used_temp_fallback = True
            storage_dir = Path(tempfile.gettempdir()) / "placement_agent_fallback"
            upload_dir = storage_dir / "uploads"
            report_dir = storage_dir / "reports"
            backup_dir = storage_dir / "backups"
            db_path = storage_dir / "placement_agent.db"
            dev_db_path = storage_dir / "placement_agent_dev.db"
            for d in (upload_dir, report_dir, backup_dir, db_path.parent):
                d.mkdir(parents=True, exist_ok=True)

    return {
        "IS_SERVERLESS": serverless,
        "STORAGE_DIR": storage_dir,
        "UPLOAD_FOLDER": upload_dir,
        "REPORT_FOLDER": report_dir,
        "BACKUP_DIR": backup_dir,
        "DATABASE_PATH": db_path,
        "DEV_DATABASE_PATH": dev_db_path,
        "USED_TEMP_FALLBACK": used_temp_fallback or serverless,
    }


# Detect Vercel / serverless environment
IS_VERCEL = os.getenv("VERCEL") == "1"
IS_SERVERLESS = is_serverless_environment()

_resolved_paths = resolve_writable_paths(create_dirs=True)
STORAGE_DIR = _resolved_paths["STORAGE_DIR"]
UPLOAD_FOLDER = _resolved_paths["UPLOAD_FOLDER"]
REPORT_FOLDER = _resolved_paths["REPORT_FOLDER"]
BACKUP_DIR = _resolved_paths["BACKUP_DIR"]
DATABASE_PATH = _resolved_paths["DATABASE_PATH"]
DEV_DATABASE_PATH = _resolved_paths["DEV_DATABASE_PATH"]
USED_TEMP_STORAGE_FALLBACK = _resolved_paths["USED_TEMP_FALLBACK"]
SQLITE_BUSY_TIMEOUT_MS = Config.SQLITE_BUSY_TIMEOUT_MS
SQLITE_CONNECTION_TIMEOUT = Config.SQLITE_CONNECTION_TIMEOUT
DATABASE_URL = (
    os.getenv("DATABASE_URL")
    or os.getenv("POSTGRES_URL")
    or os.getenv("POSTGRES_PRISMA_URL")
    or ""
).strip()

# API & Security Keys
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
AI_STUB_ENABLED = (
    os.getenv("AI_STUB_ENABLED", os.getenv("USE_AI_STUB", "false")).strip().lower()
    in ("1", "true", "yes", "on")
)
LLM_PROVIDER = (
    "stub"
    if AI_STUB_ENABLED
    else (os.getenv("LLM_PROVIDER", os.getenv("AI_PROVIDER", "gemini")).strip().lower() or "gemini")
)
AI_PROVIDER = LLM_PROVIDER
AI_STUB_RESPONSE = os.getenv("AI_STUB_RESPONSE", os.getenv("FAKE_LLM_RESPONSE", ""))
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
LLM_API_KEY = os.getenv("LLM_API_KEY", OPENAI_API_KEY)
LLM_BASE_URL = os.getenv("LLM_BASE_URL", OPENAI_BASE_URL).strip()
LLM_MODEL = os.getenv("LLM_MODEL", OPENAI_MODEL).strip()
FLASK_SECRET_KEY = os.getenv("FLASK_SECRET_KEY") or os.getenv("SECRET_KEY")
MIN_SECRET_KEY_BYTES = 32
WEAK_SECRET_PREFIXES = (
    "replace_",
    "change-",
    "changeme",
    "your_",
    "your-",
    "dev-secret",
    "default-secret",
    "fallback-dev-secret",
    "placeholder",
    "example",
)
WEAK_EXACT_SECRETS = frozenset({
    "secret",
    "secret-key",
    "secret_key",
    "ai-campus-placement-agent",
})


def is_weak_secret_key(secret_value: Optional[str]) -> bool:
    """Returns True when a session signing key is missing, default/placeholder, or < 32 bytes."""
    cleaned = (secret_value or "").strip()
    lowered = cleaned.lower()
    return (
        len(cleaned.encode("utf-8")) < MIN_SECRET_KEY_BYTES
        or len(set(cleaned)) < 2
        or lowered.startswith(WEAK_SECRET_PREFIXES)
        or lowered in WEAK_EXACT_SECRETS
    )


def validate_secret_key(secret_value: Optional[str], is_production: bool, target_logger=None) -> None:
    """Enforces strong SECRET_KEY in production and logs a warning in development."""
    if not is_weak_secret_key(secret_value):
        return
    if is_production:
        raise RuntimeError(
            "Production requires FLASK_SECRET_KEY (or SECRET_KEY) with at least "
            "32 bytes of random secret material, not a default or placeholder."
        )
    log = target_logger or logging.getLogger(__name__)
    log.warning(
        "Weak or default FLASK_SECRET_KEY / SECRET_KEY detected in development mode "
        "(missing, placeholder, or shorter than 32 bytes). Generate a strong random key before production."
    )


_IS_SECRET_PROD_ENV = (
    IS_VERCEL
    or os.getenv("FLASK_ENV", "").strip().lower() == "production"
    or os.getenv("APP_ENV", "").strip().lower() == "production"
)

if _IS_SECRET_PROD_ENV:
    # A production deployment must never sign sessions with a missing, short, or default secret.
    validate_secret_key(FLASK_SECRET_KEY, is_production=True)
elif not FLASK_SECRET_KEY:
    FLASK_SECRET_KEY = os.getenv("DEFAULT_SECRET_KEY", "dev-secret-key-12345")

if not _IS_SECRET_PROD_ENV:
    validate_secret_key(FLASK_SECRET_KEY, is_production=False)

ADMIN_SECRET_KEY = os.getenv("ADMIN_SECRET_KEY", "admin-default-secret-key-2026")
REQUIRE_ADMIN_2FA = os.getenv("REQUIRE_ADMIN_2FA", "false").lower() == "true"

# Centralized model & deterministic generation settings (#2003, #2076)
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
# Ordered Gemini / AI model list for automatic fallback after retry exhaustion (#2076)
# Example: GEMINI_MODELS=gemini-2.5-flash,gemini-2.5-flash-lite,gemini-2.0-flash
GEMINI_MODELS = os.getenv(
    "GEMINI_MODELS",
    os.getenv("GEMINI_MODEL_LIST", os.getenv("AI_MODELS", os.getenv("AI_MODEL_LIST", ""))),
).strip()
GEMINI_MODEL_LIST = GEMINI_MODELS
GEMINI_FALLBACK_MODELS = os.getenv(
    "GEMINI_FALLBACK_MODELS",
    os.getenv("AI_FALLBACK_MODELS", ""),
).strip()


def _parse_bounded_float_env(env_names, default: float, min_val: float, max_val: float) -> float:
    for name in env_names:
        raw = os.getenv(name, "").strip()
        if raw:
            try:
                parsed = float(raw)
                return max(min_val, min(max_val, parsed))
            except ValueError:
                pass
    return default


GEMINI_TEMPERATURE = _parse_bounded_float_env(
    ("AI_TEMPERATURE", "GEMINI_TEMPERATURE"),
    default=0.0,
    min_val=0.0,
    max_val=2.0,
)
AI_TEMPERATURE = GEMINI_TEMPERATURE

GEMINI_TOP_P = _parse_bounded_float_env(
    ("AI_TOP_P", "GEMINI_TOP_P"),
    default=0.1,
    min_val=0.01,
    max_val=1.0,
)
AI_TOP_P = GEMINI_TOP_P

# Documented maximum acceptable score spread across repeated identical analyses (#2003)
ANALYSIS_MAX_SCORE_SPREAD = max(
    0.0,
    _parse_bounded_float_env(
        ("ANALYSIS_MAX_SCORE_SPREAD",),
        default=3.0,
        min_val=0.0,
        max_val=100.0,
    ),
)

# Centralized debug mode & environment setting (fail-closed in production)
APP_ENV = Config.APP_ENV
ALLOW_DEMO_RESET = Config.ALLOW_DEMO_RESET
DEBUG = Config.DEBUG

# Upload file size limit (default: 5MB, configurable via MAX_UPLOAD_SIZE_MB or MAX_RESUME_SIZE_MB) (Issue #153)
MAX_UPLOAD_SIZE_MB = int(os.getenv("MAX_UPLOAD_SIZE_MB", os.getenv("MAX_RESUME_SIZE_MB", "5")))
MAX_RESUME_FILE_SIZE_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024
MAX_FILE_SIZE_BYTES = MAX_RESUME_FILE_SIZE_BYTES

# DOCX archive-bomb protection limits (#2071)
MAX_DOCX_ENTRIES = int(os.getenv("MAX_DOCX_ENTRIES", "500"))
MAX_DOCX_UNCOMPRESSED_BYTES = int(os.getenv("MAX_DOCX_UNCOMPRESSED_BYTES", "26214400"))
MAX_DOCX_COMPRESSION_RATIO = float(os.getenv("MAX_DOCX_COMPRESSION_RATIO", "100.0"))

# API Request Size Limits & Diagnostics (#784)
MAX_JSON_PAYLOAD_MB = int(os.getenv("MAX_JSON_PAYLOAD_MB", "2"))
MAX_JSON_PAYLOAD_BYTES = int(os.getenv("MAX_JSON_PAYLOAD_BYTES", str(MAX_JSON_PAYLOAD_MB * 1024 * 1024)))
MAX_CSV_FILE_SIZE_MB = int(os.getenv("MAX_CSV_FILE_SIZE_MB", "5"))
MAX_CSV_FILE_SIZE_BYTES = MAX_CSV_FILE_SIZE_MB * 1024 * 1024

# Total HTTP request content length (includes multipart form boundaries and metadata)
DEFAULT_MAX_CONTENT_LENGTH = max(
    MAX_RESUME_FILE_SIZE_BYTES + 2 * 1024 * 1024,
    10 * 1024 * 1024
)
MAX_CONTENT_LENGTH = int(os.getenv("MAX_CONTENT_LENGTH", str(DEFAULT_MAX_CONTENT_LENGTH)))
MAX_FEEDBACK_COMMENT_LENGTH = int(os.getenv("MAX_FEEDBACK_COMMENT_LENGTH", "500"))

# Placement Cell Batch Resume Processing Limits (#763)
MAX_PLACEMENT_BATCH_SIZE = int(os.getenv("MAX_PLACEMENT_BATCH_SIZE", "50"))

# Structured Logging & Request Tracing Configurations (#301)
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
LOG_FORMAT = os.getenv("LOG_FORMAT", "key_value").lower()

# Rate Limiting & Abuse Prevention Configurations (Issue #160)
RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "true").lower() in ("true", "1", "yes")

# Configurable rate limit definitions (format: "<count>/<unit>" e.g. "5/hour", "30/hour", "100/minute")
# Stricter quotas apply to computationally expensive AI-backed endpoints to prevent API exhaustion:
RATE_LIMIT_ANALYZE = os.getenv("RATE_LIMIT_ANALYZE", "5/hour")
RATE_LIMIT_INTERVIEW = os.getenv("RATE_LIMIT_INTERVIEW", "30/hour")
RATE_LIMIT_BATCH = os.getenv("RATE_LIMIT_BATCH", "10/hour")
RATE_LIMIT_OUTREACH = os.getenv("RATE_LIMIT_OUTREACH", "20/hour")
RATE_LIMIT_STAR = os.getenv("RATE_LIMIT_STAR", "30/hour")
RATE_LIMIT_CSP_REPORT = os.getenv("RATE_LIMIT_CSP_REPORT", "30/minute")
RATE_LIMIT_DEFAULT = os.getenv("RATE_LIMIT_DEFAULT", "100/minute")

RATE_LIMITS = {
    "analyze": RATE_LIMIT_ANALYZE,
    "analyze_submission": RATE_LIMIT_ANALYZE,
    "interview_eval": RATE_LIMIT_INTERVIEW,
    "interview": RATE_LIMIT_INTERVIEW,
    "batch_compare": RATE_LIMIT_BATCH,
    "generate_outreach": RATE_LIMIT_OUTREACH,
    "outreach": RATE_LIMIT_OUTREACH,
    "star_eval": RATE_LIMIT_STAR,
    "csp_report": RATE_LIMIT_CSP_REPORT,
    "default": RATE_LIMIT_DEFAULT,
}

# Content-Security-Policy Report-Only & Strict Enforcement Configurations (#928, #3409)
CSP_REPORT_ONLY_ENABLED = os.getenv("CSP_REPORT_ONLY_ENABLED", "true").lower() in ("true", "1", "yes")
CSP_REPORT_MAX_BYTES = int(os.getenv("CSP_REPORT_MAX_BYTES", "16384"))
CSP_ENFORCEMENT_STAGE = os.getenv("CSP_ENFORCEMENT_STAGE", "enforce").strip().lower()

# Scanned / Image-Only PDF Detection & OCR Fallback (Issue #154)
# Detects image-only / scanned PDFs where PyPDF2 extracts fewer than MIN_PDF_TEXT_CHARS.
# Prevents meaningless analyses and wasted AI quota.
MIN_PDF_TEXT_CHARS = int(os.getenv("MIN_PDF_TEXT_CHARS", "100"))
MIN_PDF_EXTRACTED_CHARS = MIN_PDF_TEXT_CHARS
ENABLE_OCR_FALLBACK = os.getenv("ENABLE_OCR_FALLBACK", "false").lower() in ("true", "1", "yes")
OCR_MAX_PAGES = int(os.getenv("OCR_MAX_PAGES", "5"))
OCR_TIMEOUT_SECONDS = float(os.getenv("OCR_TIMEOUT_SECONDS", "20.0"))
OCR_MAX_FILE_BYTES = int(os.getenv("OCR_MAX_FILE_BYTES", str(5 * 1024 * 1024)))

# Gemini API Transient Error Retry & Exponential Backoff Configurations (Issue #155, #497, #1499)
# Transient errors (HTTP 429, 500, 503 and network timeouts) are retried with bounded attempts (max 3).
# Permanent errors (400, 401, 403, 404, 502, 504) fail fast without retry.
GEMINI_RETRY_ATTEMPTS = int(os.getenv("GEMINI_RETRY_ATTEMPTS", os.getenv("GEMINI_MAX_RETRIES", "2")))
GEMINI_MAX_RETRIES = GEMINI_RETRY_ATTEMPTS
GEMINI_MAX_ATTEMPTS = int(os.getenv("GEMINI_MAX_ATTEMPTS", str(min(3, max(1, GEMINI_RETRY_ATTEMPTS + 1)))))
GEMINI_RETRY_INITIAL_DELAY = float(os.getenv("GEMINI_RETRY_INITIAL_DELAY", "1.0"))  # in seconds (e.g. 1s, 2s, 4s)
GEMINI_RETRY_BACKOFF_FACTOR = float(os.getenv("GEMINI_RETRY_BACKOFF_FACTOR", "2.0"))
GEMINI_RETRY_MAX_DELAY = float(os.getenv("GEMINI_RETRY_MAX_DELAY", "10.0"))  # in seconds
GEMINI_RETRY_JITTER = os.getenv("GEMINI_RETRY_JITTER", "true").lower() in ("true", "1", "yes")

# Gemini API Request Timeout (in seconds) (#497)
# Sets a request timeout on every AI call to prevent hanging when the AI provider is slow or down.
GEMINI_REQUEST_TIMEOUT = float(os.getenv("GEMINI_REQUEST_TIMEOUT", "30.0"))
AI_REQUEST_TIMEOUT = GEMINI_REQUEST_TIMEOUT

# Session Expiration & Inactivity Tracking Configurations
SESSION_TIMEOUT_MINUTES = int(os.getenv("SESSION_TIMEOUT_MINUTES", "30"))
SESSION_TIMEOUT_SECONDS = int(os.getenv("SESSION_TIMEOUT_SECONDS", str(SESSION_TIMEOUT_MINUTES * 60)))
SESSION_WARNING_SECONDS = int(os.getenv("SESSION_WARNING_SECONDS", "120"))
SESSION_KEEPALIVE_INTERVAL_SECONDS = int(os.getenv("SESSION_KEEPALIVE_INTERVAL_SECONDS", "60"))
SESSION_DRAFT_AUTOSAVE_MS = int(os.getenv("SESSION_DRAFT_AUTOSAVE_MS", "400"))

# Optional CAPTCHA Bot Protection (Cloudflare Turnstile or hCaptcha) (#653)
# Supported providers: 'turnstile', 'hcaptcha'
CAPTCHA_PROVIDER = os.getenv("CAPTCHA_PROVIDER", "").strip().lower()
CAPTCHA_SITE_KEY = os.getenv("CAPTCHA_SITE_KEY", "").strip()
CAPTCHA_SECRET_KEY = os.getenv("CAPTCHA_SECRET_KEY", "").strip()
CAPTCHA_FAIL_OPEN = os.getenv("CAPTCHA_FAIL_OPEN", "false").lower() in ("true", "1", "yes")
CAPTCHA_VERIFY_TIMEOUT = float(os.getenv("CAPTCHA_VERIFY_TIMEOUT", "5.0"))
CAPTCHA_ALWAYS_ENFORCE = os.getenv("CAPTCHA_ALWAYS_ENFORCE", "true").lower() in ("true", "1", "yes")
CAPTCHA_REQUIRE_AFTER_FAILURES = int(os.getenv("CAPTCHA_REQUIRE_AFTER_FAILURES", "0"))

# Optional Google OAuth Sign-In for Students (#994)
GOOGLE_OAUTH_CLIENT_ID = os.getenv("GOOGLE_OAUTH_CLIENT_ID", "").strip()
GOOGLE_OAUTH_CLIENT_SECRET = os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", "").strip()
GOOGLE_OAUTH_REDIRECT_URI = os.getenv("GOOGLE_OAUTH_REDIRECT_URI", "").strip()
GOOGLE_OAUTH_ENABLED = os.getenv("GOOGLE_OAUTH_ENABLED", "true").lower() in ("true", "1", "yes")

# Performance Monitoring & Latency Tracking Configurations (#task-performance-monitoring)
PERFORMANCE_MONITORING_ENABLED = os.getenv("PERFORMANCE_MONITORING_ENABLED", "true").lower() in ("true", "1", "yes")
SLOW_REQUEST_THRESHOLD_MS = float(os.getenv("SLOW_REQUEST_THRESHOLD_MS", "500.0"))
PERFORMANCE_RETENTION_DAYS = int(os.getenv("PERFORMANCE_RETENTION_DAYS", "30"))
EXCLUDE_STATIC_PERFORMANCE = os.getenv("EXCLUDE_STATIC_PERFORMANCE", "true").lower() in ("true", "1", "yes")

# Slow Query Logging Configurations (#926)
# Off by default. When enabled, queries exceeding the threshold are logged
# with their query shape and elapsed duration (parameter values are strictly excluded).
SLOW_QUERY_LOGGING_ENABLED = os.getenv("SLOW_QUERY_LOGGING_ENABLED", "false").lower() in ("true", "1", "yes")
SLOW_QUERY_THRESHOLD_MS = float(os.getenv("SLOW_QUERY_THRESHOLD_MS", "100.0"))

# Uploaded Resume & Generated Report Retention Settings (#1503)
# Files in uploads/ and reports/ older than FILE_RETENTION_DAYS are removed during
# retention cleanup unless still tied to a recent analysis or active interview session.
# Set to 0 to disable age-based file removal.
FILE_RETENTION_DAYS = max(0, int(os.getenv("FILE_RETENTION_DAYS", "7") or "7"))
UPLOAD_RETENTION_DAYS = max(0, int(os.getenv("UPLOAD_RETENTION_DAYS", str(FILE_RETENTION_DAYS)) or str(FILE_RETENTION_DAYS)))
REPORT_RETENTION_DAYS = max(0, int(os.getenv("REPORT_RETENTION_DAYS", str(FILE_RETENTION_DAYS)) or str(FILE_RETENTION_DAYS)))

# Inactive Account Lifecycle & Retention Settings (#888)
# Default is 0 (off / disabled). When set to a positive integer (e.g. 365),
# accounts with no login or activity for that period are warned and then deleted.
INACTIVE_ACCOUNT_DAYS = int(os.getenv("INACTIVE_ACCOUNT_DAYS", "0"))

# SMTP & Transactional Email Configurations (#186, #298)
SMTP_SERVER = os.getenv("SMTP_SERVER", "localhost")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
NOTIFICATION_SENDER_EMAIL = os.getenv("NOTIFICATION_SENDER_EMAIL", "placements@aicampus.edu")
EMAIL_DELIVERY_DISABLED = os.getenv("EMAIL_DELIVERY_DISABLED", "false").lower() in ("true", "1", "yes")

# Resume Personal Contact Details & PII Redaction Before AI Submission (#295)
ENABLE_PII_REDACTION = os.getenv("ENABLE_PII_REDACTION", "true").lower() in ("true", "1", "yes")
PII_REDACTION_ENABLED = ENABLE_PII_REDACTION

# Analysis Result Input Hash Caching Configurations (#296)
# Caches identical (resume, JD, company) submissions for 24 hours to conserve AI quota
ANALYSIS_CACHE_ENABLED = os.getenv("ANALYSIS_CACHE_ENABLED", "true").lower() in ("true", "1", "yes")
ANALYSIS_CACHE_TTL_HOURS = int(os.getenv("ANALYSIS_CACHE_TTL_HOURS", "24"))
ANALYSIS_CACHE_EXPIRY_SECONDS = int(os.getenv("ANALYSIS_CACHE_EXPIRY_SECONDS", str(ANALYSIS_CACHE_TTL_HOURS * 3600)))
ANALYSIS_CACHE_TTL_SECONDS = ANALYSIS_CACHE_EXPIRY_SECONDS
PROMPT_VERSION = os.getenv("PROMPT_VERSION", "2026.12.1")

# Optional Sentry Error Monitoring & Privacy-Preserving Observability (#562)
SENTRY_DSN = os.getenv("SENTRY_DSN", "").strip()
SENTRY_ENVIRONMENT = os.getenv("SENTRY_ENVIRONMENT", os.getenv("FLASK_ENV", "production")).strip()
SENTRY_RELEASE = os.getenv("SENTRY_RELEASE", f"ai-campus-placement-agent@{__version__}").strip()
SENTRY_TRACES_SAMPLE_RATE = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.0"))

# Timezone & Regional Localization Settings (#650)
# Default display timezone for all dates and times shown across pages and alerts.
# Database timestamps remain strictly in UTC.
DISPLAY_TIMEZONE = os.getenv("DISPLAY_TIMEZONE", os.getenv("TIMEZONE", "Asia/Kolkata")).strip() or "Asia/Kolkata"
TIMEZONE = DISPLAY_TIMEZONE

# IP Address Anonymization for User Privacy (#852)
# Truncates IPv4 to /24 and IPv6 to /48 in logs and security activity history
ANONYMIZE_IPS = os.getenv("ANONYMIZE_IPS", "true").lower() in ("true", "1", "yes")

# Daily User AI Quota & Operations Limits (#923)
# Configurable daily limits for expensive AI operations (analysis, interview evaluation, summaries)
DAILY_LIMIT_ANALYSIS = int(os.getenv("DAILY_LIMIT_ANALYSIS", "10"))
DAILY_LIMIT_INTERVIEW_EVAL = int(os.getenv("DAILY_LIMIT_INTERVIEW_EVAL", "30"))
DAILY_LIMIT_SUMMARY = int(os.getenv("DAILY_LIMIT_SUMMARY", "20"))
DAILY_LIMIT_DEFAULT = int(os.getenv("DAILY_LIMIT_DEFAULT", "50"))
DAILY_LIMIT_ENABLED = os.getenv("DAILY_LIMIT_ENABLED", "true").lower() in ("true", "1", "yes")



# HTTP Response Compression and Static Asset Caching (#857)
RESPONSE_COMPRESSION_ENABLED = os.getenv("RESPONSE_COMPRESSION_ENABLED", "true").lower() in ("true", "1", "yes")
RESPONSE_COMPRESSION_MIN_SIZE = int(os.getenv("RESPONSE_COMPRESSION_MIN_SIZE", "500"))
STATIC_CACHE_MAX_AGE_VERSIONED = int(os.getenv("STATIC_CACHE_MAX_AGE_VERSIONED", "31536000"))
STATIC_CACHE_MAX_AGE_DEFAULT = int(os.getenv("STATIC_CACHE_MAX_AGE_DEFAULT", "86400"))

# Extensible College & Branch Controlled Vocabulary Paths (#1149)
EXTRA_COLLEGES_PATH = os.getenv("EXTRA_COLLEGES_PATH", os.getenv("COLLEGES_EXTRA_PATH", "")).strip()
EXTRA_BRANCHES_PATH = os.getenv("EXTRA_BRANCHES_PATH", os.getenv("BRANCHES_EXTRA_PATH", "")).strip()

# RFC 9116 security.txt & Vulnerability Disclosure Policy Settings (#1141)
BASE_URL = os.getenv("BASE_URL", os.getenv("APP_BASE_URL", "http://localhost:5000")).strip().rstrip("/") or "http://localhost:5000"
SECURITY_TXT_CONTACT = os.getenv("SECURITY_TXT_CONTACT", "mailto:security@aicampus.edu").strip()
SECURITY_TXT_EXPIRES = os.getenv("SECURITY_TXT_EXPIRES", "2027-12-31T23:59:59Z").strip()
SECURITY_TXT_LANGUAGES = os.getenv("SECURITY_TXT_LANGUAGES", "en").strip() or "en"
SECURITY_TXT_POLICY_URL = os.getenv("SECURITY_TXT_POLICY_URL", "").strip()
SECURITY_TXT_CANONICAL_URL = os.getenv("SECURITY_TXT_CANONICAL_URL", "").strip()
SECURITY_TXT_ACKNOWLEDGMENTS_URL = os.getenv("SECURITY_TXT_ACKNOWLEDGMENTS_URL", "").strip()
SECURITY_TXT_ENCRYPTION_KEY_URL = os.getenv("SECURITY_TXT_ENCRYPTION_KEY_URL", "").strip()


def _configured_allowed_hosts(environ):
    hosts = [environ.get("ALLOWED_HOSTS", "")]
    if environ.get("VERCEL") == "1":
        hosts.extend(
            environ.get(name, "")
            for name in (
                "VERCEL_URL",
                "VERCEL_BRANCH_URL",
                "VERCEL_PROJECT_PRODUCTION_URL",
            )
        )
    return ",".join(host for host in hosts if host.strip())


ALLOWED_HOSTS = _configured_allowed_hosts(os.environ)

# Explicit CORS allowed origins for API routes (#1947); empty = same-origin only.
CORS_ALLOWED_ORIGINS = os.getenv("CORS_ALLOWED_ORIGINS", "").strip()

# Trusted proxy hop counts default to zero so forwarded headers are ignored unless configured.
TRUSTED_PROXY_COUNT = int(os.getenv("TRUSTED_PROXY_COUNT", "0"))
TRUSTED_PROXY_FOR = os.getenv("TRUSTED_PROXY_FOR")
TRUSTED_PROXY_PROTO = os.getenv("TRUSTED_PROXY_PROTO")
TRUSTED_PROXY_HOST = int(os.getenv("TRUSTED_PROXY_HOST", "0"))
TRUSTED_PROXY_PREFIX = int(os.getenv("TRUSTED_PROXY_PREFIX", "0"))

# Optional ClamAV Malware Scanning for Uploaded Files (#1812)
# Configure CLAMAV_HOST (and optional CLAMAV_PORT, default 3310) or CLAMAV_SOCKET to enable scanning.
# Set CLAMAV_STRICT_MODE=true to fail closed on scanner timeouts or connection errors.
CLAMAV_HOST = os.getenv("CLAMAV_HOST", "").strip()
CLAMAV_PORT = int(os.getenv("CLAMAV_PORT", "3310") or "3310")
CLAMAV_SOCKET = os.getenv("CLAMAV_SOCKET", "").strip()
CLAMAV_ENABLED = os.getenv("CLAMAV_ENABLED", "").strip().lower()
CLAMAV_TIMEOUT_SECONDS = float(
    os.getenv("CLAMAV_TIMEOUT_SECONDS", os.getenv("CLAMAV_TIMEOUT", "5.0")) or "5.0"
)
CLAMAV_STRICT_MODE = (
    os.getenv("CLAMAV_STRICT_MODE", os.getenv("CLAMAV_FAIL_CLOSED", "false"))
    .strip()
    .lower()
    in ("true", "1", "yes", "strict")
)


MAX_RESUME_VERSIONS_PER_USER = max(1, int(os.getenv("MAX_RESUME_VERSIONS_PER_USER", "10")))


# Question Bank Duplicate Similarity Threshold (#1800)
try:
    _q_thresh = float(os.getenv("QUESTION_SIMILARITY_THRESHOLD", "0.85"))
except ValueError:
    _q_thresh = 0.85
QUESTION_SIMILARITY_THRESHOLD = _q_thresh if 0.0 < _q_thresh <= 1.0 else 0.85


# Configurable Timeline Gap Notification Threshold (#1803)
TIMELINE_GAP_THRESHOLD_MONTHS = max(1, int(os.getenv("TIMELINE_GAP_THRESHOLD_MONTHS", "6")))

# Short-lived retention window for async analysis job status & results (#2080)
ANALYSIS_JOB_TTL_SECONDS = max(60, int(os.getenv("ANALYSIS_JOB_TTL_SECONDS", "1800")))

# Public coding profile snapshot cache & request timeout (#1941)
CODING_PROFILE_CACHE_TTL_SECONDS = max(60, int(os.getenv("CODING_PROFILE_CACHE_TTL_SECONDS", "3600")))
CODING_PROFILE_REQUEST_TIMEOUT_SECONDS = max(1.0, float(os.getenv("CODING_PROFILE_REQUEST_TIMEOUT_SECONDS", "5.0")))
# Coding profile snapshot cache TTL and timeout (#1941)
CODING_PROFILE_CACHE_TTL_SECONDS = max(60, int(os.getenv("CODING_PROFILE_CACHE_TTL_SECONDS", "3600")))
CODING_PROFILE_REQUEST_TIMEOUT_SECONDS = max(
    1, int(os.getenv("CODING_PROFILE_REQUEST_TIMEOUT_SECONDS", "5"))
)
# Public coding profile snapshot cache & request timeout (#1941)
CODING_PROFILE_CACHE_TTL_SECONDS = max(60, int(os.getenv("CODING_PROFILE_CACHE_TTL_SECONDS", "3600")))
CODING_PROFILE_REQUEST_TIMEOUT_SECONDS = max(1.0, float(os.getenv("CODING_PROFILE_REQUEST_TIMEOUT_SECONDS", "5.0")))
# GitHub/LeetCode profile fetcher cache & request timeout defaults
CODING_PROFILE_CACHE_TTL_SECONDS = max(60, int(os.getenv("CODING_PROFILE_CACHE_TTL_SECONDS", "900")))
CODING_PROFILE_REQUEST_TIMEOUT_SECONDS = max(1, int(os.getenv("CODING_PROFILE_REQUEST_TIMEOUT_SECONDS", "8")))

# SQLite Online Backup & Retention defaults (#2318)
BACKUP_RETENTION_DAYS = max(0, int(os.getenv("BACKUP_RETENTION_DAYS", "7")))
BACKUP_MIN_PRESERVED = max(0, int(os.getenv("BACKUP_MIN_PRESERVED", "3")))
BACKUP_MAX_BACKUPS = max(0, int(os.getenv("BACKUP_MAX_BACKUPS", "0")))

# Optional startup SQLite schema drift check (#3412)
ENABLE_SCHEMA_DRIFT_CHECK = (
    os.getenv("ENABLE_SCHEMA_DRIFT_CHECK", "false").strip().lower() in ("1", "true", "yes", "on")
)


# Compatibility alias for modules or tests importing `Config` class / namespace
class Config:
    IS_SERVERLESS = IS_SERVERLESS
    BACKUP_FOLDER = str(BACKUP_DIR)
    BACKUP_RETENTION_DAYS = BACKUP_RETENTION_DAYS
    BACKUP_MIN_PRESERVED = BACKUP_MIN_PRESERVED
    BACKUP_MAX_BACKUPS = BACKUP_MAX_BACKUPS
    DATABASE_PATH = str(DATABASE_PATH)
    UPLOAD_FOLDER = str(UPLOAD_FOLDER)
    REPORT_FOLDER = str(REPORT_FOLDER)
    GEMINI_API_KEY = GEMINI_API_KEY
    GEMINI_MODEL = GEMINI_MODEL
    GEMINI_MODELS = GEMINI_MODELS
    GEMINI_MODEL_LIST = GEMINI_MODEL_LIST
    GEMINI_FALLBACK_MODELS = GEMINI_FALLBACK_MODELS
    GEMINI_TEMPERATURE = GEMINI_TEMPERATURE
    AI_TEMPERATURE = AI_TEMPERATURE
    GEMINI_TOP_P = GEMINI_TOP_P
    AI_TOP_P = AI_TOP_P
    ANALYSIS_MAX_SCORE_SPREAD = ANALYSIS_MAX_SCORE_SPREAD
    GEMINI_REQUEST_TIMEOUT = GEMINI_REQUEST_TIMEOUT
    LLM_PROVIDER = LLM_PROVIDER
    AI_PROVIDER = AI_PROVIDER
    AI_STUB_ENABLED = AI_STUB_ENABLED
    AI_STUB_RESPONSE = AI_STUB_RESPONSE
    OPENAI_API_KEY = OPENAI_API_KEY
    OPENAI_BASE_URL = OPENAI_BASE_URL
    OPENAI_MODEL = OPENAI_MODEL
    LLM_API_KEY = LLM_API_KEY
    LLM_BASE_URL = LLM_BASE_URL
    LLM_MODEL = LLM_MODEL
    RATE_LIMIT_ENABLED = RATE_LIMIT_ENABLED
    RATE_LIMIT_DEFAULT = RATE_LIMIT_DEFAULT
    MAX_PLACEMENT_BATCH_SIZE = MAX_PLACEMENT_BATCH_SIZE
    MAX_JSON_PAYLOAD_BYTES = MAX_JSON_PAYLOAD_BYTES
    MAX_CSV_FILE_SIZE_BYTES = MAX_CSV_FILE_SIZE_BYTES
    MAX_CONTENT_LENGTH = MAX_CONTENT_LENGTH
    INACTIVE_ACCOUNT_DAYS = INACTIVE_ACCOUNT_DAYS
    FILE_RETENTION_DAYS = FILE_RETENTION_DAYS
    UPLOAD_RETENTION_DAYS = UPLOAD_RETENTION_DAYS
    REPORT_RETENTION_DAYS = REPORT_RETENTION_DAYS
    DEBUG = DEBUG
    APP_ENV = APP_ENV
    SECRET_KEY = FLASK_SECRET_KEY
    ALLOWED_HOSTS = ALLOWED_HOSTS
    CORS_ALLOWED_ORIGINS = CORS_ALLOWED_ORIGINS
    ALLOW_DEMO_RESET = ALLOW_DEMO_RESET
    EXTRA_COLLEGES_PATH = EXTRA_COLLEGES_PATH
    EXTRA_BRANCHES_PATH = EXTRA_BRANCHES_PATH
    BASE_URL = BASE_URL
    TRUSTED_PROXY_COUNT = TRUSTED_PROXY_COUNT
    TRUSTED_PROXY_FOR = TRUSTED_PROXY_FOR
    TRUSTED_PROXY_PROTO = TRUSTED_PROXY_PROTO
    TRUSTED_PROXY_HOST = TRUSTED_PROXY_HOST
    TRUSTED_PROXY_PREFIX = TRUSTED_PROXY_PREFIX
    PROMPT_VERSION = PROMPT_VERSION
    ANALYSIS_CACHE_ENABLED = ANALYSIS_CACHE_ENABLED
    ANALYSIS_CACHE_TTL_HOURS = ANALYSIS_CACHE_TTL_HOURS
    ANALYSIS_CACHE_TTL_SECONDS = ANALYSIS_CACHE_TTL_SECONDS
    CODING_PROFILE_CACHE_TTL_SECONDS = CODING_PROFILE_CACHE_TTL_SECONDS
    CODING_PROFILE_REQUEST_TIMEOUT_SECONDS = CODING_PROFILE_REQUEST_TIMEOUT_SECONDS
    ANALYSIS_CACHE_EXPIRY_SECONDS = ANALYSIS_CACHE_EXPIRY_SECONDS
    ANALYSIS_JOB_TTL_SECONDS = ANALYSIS_JOB_TTL_SECONDS
    MAX_DOCX_ENTRIES = MAX_DOCX_ENTRIES
    MAX_DOCX_UNCOMPRESSED_BYTES = MAX_DOCX_UNCOMPRESSED_BYTES
    MAX_DOCX_COMPRESSION_RATIO = MAX_DOCX_COMPRESSION_RATIO
    ENABLE_SCHEMA_DRIFT_CHECK = ENABLE_SCHEMA_DRIFT_CHECK
