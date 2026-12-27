"""Browser extension v2 action deep-link and tracker payload builders.

Generates web-app deep links for Analyze JD, Save to Tracker, and Prep Tasks.
"""

from __future__ import annotations

from typing import Dict
from urllib.parse import urlencode


def build_extension_action_links(
    job_url: str,
    company: str,
    role: str,
    base_url: str = "https://ai-campus-placement-agent.vercel.app",
) -> Dict[str, str]:
    """Return deep links for one-click browser extension actions."""
    root = base_url.rstrip("/")
    query = urlencode({"url": job_url, "company": company, "role": role})
    return {
        "analyze_jd": f"{root}/?{query}",
        "save_to_tracker": f"{root}/tracker?{query}",
        "prep_tasks": f"{root}/companies?{urlencode({'q': company})}",
    }
