import re
import time
from typing import Any, Dict, List, Optional, Tuple

MAX_PATTERN_CHARS = 512
MAX_INPUT_CHARS = 10_000
MAX_MATCHES_RETURNED = 200

# Heuristic detector for nested quantifiers such as `(a+)+`, `(a*)+`, `(.+)+`
NESTED_QUANTIFIER_RE = re.compile(
    r"\((?:[^()\\]|\\.)*[+*](?:[^()\\]|\\.)*\)[+*?{]"
)

PLACEMENT_REGEX_PRESETS: Tuple[Dict[str, Any], ...] = (
    {
        "id": "email_addresses",
        "label": "Email Addresses",
        "category": "Input Validation",
        "pattern": r"(?P<local>[A-Za-z0-9._%+-]+)@(?P<domain>[A-Za-z0-9.-]+\.[A-Za-z]{2,})",
        "flags": ["IGNORECASE"],
        "sample_text": (
            "Shortlist notifications sent to aditya.mahajan@college.edu, "
            "careers+sde@atlassian.com, and invalid@@domain."
        ),
        "notes": "Separates local-part and domain into named capture groups for validation rounds.",
    },
    {
        "id": "ipv4_addresses",
        "label": "IPv4 Addresses",
        "category": "Networking & Logs",
        "pattern": (
            r"\b(?P<o1>25[0-5]|2[0-4]\d|1?\d{1,2})\."
            r"(?P<o2>25[0-5]|2[0-4]\d|1?\d{1,2})\."
            r"(?P<o3>25[0-5]|2[0-4]\d|1?\d{1,2})\."
            r"(?P<o4>25[0-5]|2[0-4]\d|1?\d{1,2})\b"
        ),
        "flags": [],
        "sample_text": (
            "Upstream healthcheck passed on 10.24.0.15 and 192.168.10.254; "
            "rejected malformed octet 999.10.0.1."
        ),
        "notes": "Validates 0–255 octet bounds and captures each octet individually.",
    },
    {
        "id": "iso_dates",
        "label": "ISO 8601 Dates",
        "category": "OA Parsing",
        "pattern": r"\b(?P<year>\d{4})-(?P<month>0[1-9]|1[0-2])-(?P<day>0[1-9]|[12]\d|3[01])\b",
        "flags": [],
        "sample_text": (
            "Drive registration opens 2026-12-20, OA scheduled on 2027-01-08, "
            "ignoring invalid month 2026-13-45."
        ),
        "notes": "Extracts year, month, and day groups while rejecting out-of-range months/days.",
    },
    {
        "id": "log_timestamps",
        "label": "Application Log Timestamps",
        "category": "Log Parsing",
        "pattern": (
            r"\[(?P<date>\d{4}-\d{2}-\d{2})\s+(?P<time>\d{2}:\d{2}:\d{2}(?:\.\d{3})?)\]\s+"
            r"(?P<level>INFO|WARN|ERROR|DEBUG)\s+(?P<message>[^\n]+)"
        ),
        "flags": ["MULTILINE"],
        "sample_text": (
            "[2026-12-25 12:10:04.128] INFO Started Flask worker PID=4421\n"
            "[2026-12-25 12:10:05.004] WARN Slow SQL query (142ms) on study_blocks\n"
            "[2026-12-25 12:10:06.912] ERROR Connection reset by upstream"
        ),
        "notes": "Common backend OA pattern for structured log parsing and severity extraction.",
    },
    {
        "id": "semver_tags",
        "label": "Semantic Versions (SemVer)",
        "category": "DevOps & Tooling",
        "pattern": r"\bv?(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)(?:-(?P<prerelease>[A-Za-z0-9.-]+))?\b",
        "flags": [],
        "sample_text": (
            "Upgraded Flask 3.0.3, Python v3.13.1, and release candidate 2.4.0-rc.1."
        ),
        "notes": "Captures major, minor, patch, and optional pre-release tags.",
    },
)

FLAG_MAP: Dict[str, int] = {
    "IGNORECASE": re.IGNORECASE,
    "MULTILINE": re.MULTILINE,
    "DOTALL": re.DOTALL,
    "ASCII": re.ASCII,
}


class RegexSandboxError(Exception):
    """Raised when regex sandbox pattern, flags, or input text fail validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _build_flag_bitmask(raw_flags: Any) -> Tuple[int, List[str]]:
    if not raw_flags:
        return 0, []
    if isinstance(raw_flags, str):
        items = [tok.strip().upper() for tok in raw_flags.split(",") if tok.strip()]
    elif isinstance(raw_flags, list):
        items = [str(tok).strip().upper() for tok in raw_flags if str(tok).strip()]
    else:
        raise RegexSandboxError("flags must be a list of flag names (e.g., ['IGNORECASE']).")

    bitmask = 0
    enabled: List[str] = []
    for name in items:
        if name not in FLAG_MAP:
            raise RegexSandboxError(
                f"Unsupported regex flag '{name}'. Allowed: {', '.join(sorted(FLAG_MAP.keys()))}."
            )
        if name not in enabled:
            bitmask |= FLAG_MAP[name]
            enabled.append(name)
    return bitmask, enabled


def _build_highlighted_segments(
    text: str,
    spans: List[Tuple[int, int]],
) -> List[Dict[str, Any]]:
    """
    Produces non-overlapping `{text, is_match, match_index}` segments so the UI
    can escape every segment safely and highlight matches without XSS risks.
    """
    segments: List[Dict[str, Any]] = []
    cursor = 0
    for idx, (start, end) in enumerate(spans, start=1):
        if start < cursor:
            continue
        if start > cursor:
            segments.append({"text": text[cursor:start], "is_match": False, "match_index": None})
        segments.append({"text": text[start:end], "is_match": True, "match_index": idx})
        cursor = end
    if cursor < len(text):
        segments.append({"text": text[cursor:], "is_match": False, "match_index": None})
    return segments


def test_regex_pattern(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Evaluates a bounded regex pattern against bounded input text, returning
    matches, numbered and named capture groups, highlight segments, static
    ReDoS risk status, and execution time in microseconds (`us`).
    """
    if not isinstance(payload, dict):
        raise RegexSandboxError("Invalid request payload.")

    pattern_str = str(payload.get("pattern") or "")
    if not pattern_str:
        raise RegexSandboxError("Enter a regular expression pattern to test.")
    if len(pattern_str) > MAX_PATTERN_CHARS:
        raise RegexSandboxError(
            f"Pattern length ({len(pattern_str)} chars) exceeds limit of {MAX_PATTERN_CHARS} chars."
        )

    test_text = str(payload.get("text") or "")
    if len(test_text) > MAX_INPUT_CHARS:
        raise RegexSandboxError(
            f"Input text ({len(test_text)} chars) exceeds sandbox limit of {MAX_INPUT_CHARS} chars."
        )

    has_redos_risk = bool(NESTED_QUANTIFIER_RE.search(pattern_str))
    allow_risky = bool(payload.get("allow_high_risk", False))
    if has_redos_risk and not allow_risky:
        raise RegexSandboxError(
            "Pattern rejected: nested quantifier detected (potential ReDoS backtracking risk). "
            "Simplify the pattern (e.g., avoid `(a+)+`)."
        )

    bitmask, enabled_flags = _build_flag_bitmask(payload.get("flags"))

    try:
        compiled = re.compile(pattern_str, bitmask)
    except re.error as exc:
        raise RegexSandboxError(f"Invalid regular expression syntax: {exc}") from exc

    group_index_to_name = {idx: name for name, idx in compiled.groupindex.items()}

    t0 = time.perf_counter()
    matches: List[Dict[str, Any]] = []
    spans: List[Tuple[int, int]] = []
    truncated = False

    for match_idx, m in enumerate(compiled.finditer(test_text), start=1):
        if match_idx > MAX_MATCHES_RETURNED:
            truncated = True
            break

        span_start, span_end = m.span()
        spans.append((span_start, span_end))

        groups_detail: List[Dict[str, Any]] = []
        for g_idx in range(1, compiled.groups + 1):
            g_start, g_end = m.span(g_idx)
            groups_detail.append(
                {
                    "index": g_idx,
                    "name": group_index_to_name.get(g_idx),
                    "value": m.group(g_idx),
                    "start": g_start,
                    "end": g_end,
                }
            )

        matches.append(
            {
                "match_index": match_idx,
                "full_match": m.group(0),
                "start": span_start,
                "end": span_end,
                "groups": groups_detail,
            }
        )

    elapsed_us = round((time.perf_counter() - t0) * 1_000_000.0, 2)

    return {
        "pattern": pattern_str,
        "flags": enabled_flags,
        "input_chars": len(test_text),
        "max_input_chars": MAX_INPUT_CHARS,
        "group_count": compiled.groups,
        "named_groups": sorted(compiled.groupindex.keys()),
        "match_count": len(matches),
        "truncated": truncated,
        "execution_time_us": elapsed_us,
        "redos_risk_level": "HIGH" if has_redos_risk else "LOW",
        "matches": matches,
        "segments": _build_highlighted_segments(test_text, spans),
    }