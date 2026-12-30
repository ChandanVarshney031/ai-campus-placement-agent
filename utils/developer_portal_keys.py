"""Developer portal helpers for self-serve API key generation and masking."""
from __future__ import annotations

import secrets
from typing import Dict


def generate_api_key(prefix: str = "acpa_live_") -> Dict[str, str]:
    token = secrets.token_urlsafe(24)
    full_key = f"{prefix}{token}"
    masked = f"{prefix}{token[:4]}...{token[-4:]}"
    return {"api_key": full_key, "masked_key": masked, "prefix": prefix}
