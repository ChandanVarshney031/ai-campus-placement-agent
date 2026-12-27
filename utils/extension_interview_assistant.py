"""Browser extension interview-day assistant lookup helpers.

Matches company career page domains to cached prep guides, common questions,
eligibility criteria, and CTC benchmark summaries.
"""

from __future__ import annotations

from typing import Dict, List, Optional
from urllib.parse import urlparse


DOMAIN_COMPANY_MAP: Dict[str, str] = {
    "careers.google.com": "Google",
    "amazon.jobs": "Amazon",
    "careers.microsoft.com": "Microsoft",
    "careers.tcs.com": "TCS",
    "www.infosys.com": "Infosys",
    "careers.wipro.com": "Wipro",
    "jobs.netflix.com": "Netflix",
    "careers.adobe.com": "Adobe",
}


def detect_company_from_url(url: str) -> Optional[str]:
    """Identify a supported company name from a careers page URL."""
    try:
        host = urlparse(url).netloc.lower()
    except ValueError:
        return None
    if host in DOMAIN_COMPANY_MAP:
        return DOMAIN_COMPANY_MAP[host]
    for domain, company in DOMAIN_COMPANY_MAP.items():
        if host.endswith("." + domain):
            return company
    return None


def build_assistant_payload(
    url: str,
    knowledge_index: Dict[str, Dict[str, object]],
) -> Dict[str, object]:
    """Return cached company interview-day context or an offline fallback payload."""
    company = detect_company_from_url(url)
    if not company:
        return {"matched": False, "company": None, "source": "none"}

    cached = knowledge_index.get(company.lower())
    if not cached:
        return {
            "matched": True,
            "company": company,
            "source": "offline_fallback",
            "tips": [
                "Review recent projects and measurable outcomes.",
                "Prepare 2-3 role-specific questions for the interviewer.",
            ],
        }
    return {
        "matched": True,
        "company": company,
        "source": "cache",
        "data": cached,
    }
