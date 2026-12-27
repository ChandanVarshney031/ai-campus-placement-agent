"""Offline format-only audit for resume email, phone, LinkedIn, GitHub, and placeholders."""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional


_EMAIL_CANDIDATE_RE = re.compile(r"[^\s<>()\[\],;\"']+@(?:[^\s<>()\[\],;\"']+)?")
_VALID_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

_UNPROFESSIONAL_EMAIL_TOKENS = (
    "coolboy", "coolgirl", "cutie", "sexy", "hotgirl", "hotboy", "swag",
    "devil", "angel", "killer", "noob", "gamer", "babe", "princess",
    "rockstar", "handsome", "party", "crazy", "xxx", "420", "69",
)

_PLACEHOLDER_PATTERNS = (
    re.compile(r"\[(?:your\s+)?(?:email|phone|linkedin|github|name|address)[^\]]*\]", re.IGNORECASE),
    re.compile(r"<(?:your[-_\s]?)?(?:email|phone|linkedin|github|username|handle)[^>]*>", re.IGNORECASE),
    re.compile(r"\b(?:your\.?email|example@email\.com|youremail@|your-?name|your-?username|placeholder)\b", re.IGNORECASE),
)

_PHONE_CANDIDATE_RE = re.compile(r"(?:(?:\+|00)\d{1,3}[\s.-]?)?(?:\(?\d{2,5}\)?[\s.-]?){1,4}\d{2,6}")
_PHONE_LABEL_RE = re.compile(r"\b(?:phone|mobile|tel|contact)\s*[:\-]\s*([^\n|,;]+)", re.IGNORECASE)

_LINKEDIN_TOKEN_RE = re.compile(r"(?:https?://|htp://|www\.)?(?:[a-z]{2,3}\.)?linkedin\.com[^\s,;)\]]*", re.IGNORECASE)
_VALID_LINKEDIN_RE = re.compile(
    r"^(?:https?://)?(?:www\.|[a-z]{2}\.)?linkedin\.com/in/[A-Za-z0-9][A-Za-z0-9_-]{1,99}/?$",
    re.IGNORECASE,
)

_GITHUB_TOKEN_RE = re.compile(r"(?:https?://|htp://|www\.)?github\.com[^\s,;)\]]*", re.IGNORECASE)
_VALID_GITHUB_RE = re.compile(
    r"^(?:https?://)?(?:www\.)?github\.com/[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?(?:/[A-Za-z0-9._-]+)?/?$",
    re.IGNORECASE,
)

_PLACEHOLDER_SLUGS = frozenset({
    "username", "your-username", "yourname", "your-name", "yourprofile",
    "your-profile", "handle", "user", "example", "placeholder",
})


def _format_extra_annotation_text(extra_annotations: Optional[Iterable[Any]]) -> str:
    if not extra_annotations:
        return ""
    lines: List[str] = []
    for item in extra_annotations:
        if isinstance(item, dict):
            uri = str(item.get("uri") or item.get("url") or "").strip()
            label = str(item.get("display_text") or "").strip()
            if uri:
                lines.append(f"{label}: {uri}" if label and uri not in label else uri)
        elif isinstance(item, str) and item.strip():
            lines.append(item.strip())
    return "\n".join(lines)


def audit_contact_details(
    resume_text: str,
    extra_annotations: Optional[Iterable[Any]] = None,
) -> Dict[str, Any]:
    """
    Validate presence and format of email, phone, LinkedIn, and GitHub links,
    and flag unprofessional emails or leftover placeholder text.

    Performs format checks strictly offline without making any network requests.
    """
    extra_text = _format_extra_annotation_text(extra_annotations)
    base_text = (resume_text or "").strip()
    text = f"{base_text}\n{extra_text}".strip() if extra_text else base_text
    warnings: List[str] = []
    checks: Dict[str, Dict[str, Any]] = {}

    if not text:
        return {
            "status": "missing",
            "has_warnings": True,
            "checks": {},
            "warnings": ["Resume text is empty; contact details could not be verified."],
            "network_requests_made": 0,
        }

    # 1. Leftover placeholder text check
    found_placeholders: List[str] = []
    for rx in _PLACEHOLDER_PATTERNS:
        for m in rx.finditer(text):
            found_placeholders.append(m.group(0))
    if found_placeholders:
        warnings.append(
            f"Leftover placeholder text detected ({', '.join(found_placeholders[:3])}). Replace it with your real details."
        )

    # 2. Email check
    email_candidates = [m.group(0).strip(".,;:") for m in _EMAIL_CANDIDATE_RE.finditer(text)]
    if not email_candidates:
        checks["email"] = {"present": False, "valid": False, "value": None}
        warnings.append("Missing email address.")
    else:
        email_val = email_candidates[0]
        is_valid_email = bool(_VALID_EMAIL_RE.match(email_val)) and ".." not in email_val.split("@")[0]
        if not is_valid_email:
            checks["email"] = {"present": True, "valid": False, "value": email_val}
            warnings.append(f"Malformed email address '{email_val}'.")
        else:
            local_part = email_val.split("@")[0].lower()
            bad_tokens = [tok for tok in _UNPROFESSIONAL_EMAIL_TOKENS if tok in local_part]
            if bad_tokens:
                checks["email"] = {"present": True, "valid": False, "value": email_val, "unprofessional": True}
                warnings.append(
                    f"Email address '{email_val}' may look unprofessional to recruiters. "
                    "Use a simple firstname.lastname format."
                )
            else:
                checks["email"] = {"present": True, "valid": True, "value": email_val}

    # 3. Phone check
    phone_candidates: List[str] = []
    for m in _PHONE_LABEL_RE.finditer(text):
        val = m.group(1).strip()
        if any(c.isdigit() for c in val):
            phone_candidates.append(val)
    if not phone_candidates:
        for m in _PHONE_CANDIDATE_RE.finditer(text):
            cand = m.group(0).strip()
            digits = re.sub(r"\D", "", cand)
            # Ignore 4-digit graduation years or date ranges
            if len(digits) >= 7 and not re.fullmatch(r"(?:19|20)\d{2}", digits):
                phone_candidates.append(cand)

    if not phone_candidates:
        checks["phone"] = {"present": False, "valid": False, "value": None}
        warnings.append("Missing phone number.")
    else:
        phone_val = phone_candidates[0]
        digits = re.sub(r"\D", "", phone_val)
        is_placeholder_phone = len(set(digits)) == 1 or digits in ("1234567890", "0123456789")
        if is_placeholder_phone:
            checks["phone"] = {"present": True, "valid": False, "value": phone_val}
            warnings.append(f"Phone number '{phone_val}' looks like placeholder digits.")
        elif not (10 <= len(digits) <= 15):
            checks["phone"] = {"present": True, "valid": False, "value": phone_val}
            warnings.append(f"Malformed phone number '{phone_val}' (expected 10 to 15 digits).")
        else:
            checks["phone"] = {"present": True, "valid": True, "value": phone_val}

    # 4. LinkedIn check (format-only)
    li_matches = [m.group(0).rstrip(".,;:") for m in _LINKEDIN_TOKEN_RE.finditer(text)]
    if not li_matches:
        checks["linkedin"] = {"present": False, "valid": False, "value": None}
        warnings.append("Missing LinkedIn profile link.")
    else:
        li_val = li_matches[0]
        if li_val.lower().startswith("htp://") or not _VALID_LINKEDIN_RE.match(li_val):
            checks["linkedin"] = {"present": True, "valid": False, "value": li_val}
            warnings.append(f"Malformed LinkedIn link '{li_val}' (expected linkedin.com/in/<username>).")
        else:
            slug = li_val.rstrip("/").split("/")[-1].lower()
            if slug in _PLACEHOLDER_SLUGS:
                checks["linkedin"] = {"present": True, "valid": False, "value": li_val}
                warnings.append(f"LinkedIn link '{li_val}' uses a placeholder username.")
            else:
                checks["linkedin"] = {"present": True, "valid": True, "value": li_val}

    # 5. GitHub check (format-only)
    gh_matches = [m.group(0).rstrip(".,;:") for m in _GITHUB_TOKEN_RE.finditer(text)]
    if not gh_matches:
        checks["github"] = {"present": False, "valid": False, "value": None}
        warnings.append("Missing GitHub profile link.")
    else:
        gh_val = gh_matches[0]
        if gh_val.lower().startswith("htp://") or not _VALID_GITHUB_RE.match(gh_val) or "--" in gh_val:
            checks["github"] = {"present": True, "valid": False, "value": gh_val}
            warnings.append(f"Malformed GitHub link '{gh_val}' (expected github.com/<username>).")
        else:
            parts = [p for p in gh_val.rstrip("/").split("/") if p]
            username = parts[1].lower() if len(parts) >= 2 and "github.com" in parts[0].lower() else (parts[2].lower() if len(parts) >= 3 else "")
            if username in _PLACEHOLDER_SLUGS:
                checks["github"] = {"present": True, "valid": False, "value": gh_val}
                warnings.append(f"GitHub link '{gh_val}' uses a placeholder username.")
            else:
                checks["github"] = {"present": True, "valid": True, "value": gh_val}

    return {
        "status": "valid" if not warnings else "needs_attention",
        "has_warnings": bool(warnings),
        "checks": checks,
        "warnings": warnings,
        "network_requests_made": 0,
    }
