"""Institution cohort onboarding invite token and aggregate helpers.

Creates batch invite codes for placement officers to onboard student cohorts.
"""

from __future__ import annotations

import secrets
from typing import Dict


def create_cohort_invite(institution_id: str, batch_year: int) -> Dict[str, object]:
    """Generate a cohort invite record with a URL-safe join code."""
    return {
        "institution_id": institution_id.strip(),
        "batch_year": int(batch_year),
        "invite_code": f"JOIN-{secrets.token_hex(4).upper()}",
        "active": True,
    }
