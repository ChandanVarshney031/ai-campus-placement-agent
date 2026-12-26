"""Canonical company name resolution and alias deduplication helpers.

Maps common variants (e.g., HCL / HCL Technologies / HCLTech) to one canonical ID.
"""

from __future__ import annotations

from typing import Dict


COMPANY_ALIASES: Dict[str, str] = {
    "hcl": "hcltech",
    "hcl technologies": "hcltech",
    "hcltech": "hcltech",
    "tcs": "tcs",
    "tata consultancy services": "tcs",
    "google india": "google",
    "google": "google",
    "microsoft india": "microsoft",
    "microsoft": "microsoft",
    "amazon india": "amazon",
    "amazon": "amazon",
}


def canonicalize_company(name: str) -> str:
    """Resolve a company name or alias to its canonical lowercase identifier."""
    cleaned = " ".join(name.strip().lower().split())
    return COMPANY_ALIASES.get(cleaned, cleaned.replace(" ", "-"))
