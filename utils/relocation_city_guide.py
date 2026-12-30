"""Relocation city guide generator per destination city."""
from __future__ import annotations

from typing import Dict, List


CITY_PROFILES: Dict[str, Dict[str, object]] = {
    "bengaluru": {
        "tech_hubs": ["Outer Ring Road", "Whitefield", "Electronic City", "Koramangala"],
        "transit": ["Namma Metro", "BMTC buses", "Ride-hailing"],
        "tip": "Prefer living near your office corridor to reduce peak-hour commute time.",
    },
    "hyderabad": {
        "tech_hubs": ["HITEC City", "Gachibowli", "Madhapur"],
        "transit": ["Hyderabad Metro", "MMTS", "TSRTC buses"],
        "tip": "Check metro connectivity along the Blue/Red lines when picking housing.",
    },
    "pune": {
        "tech_hubs": ["Hinjewadi", "Magarpatta", "Kharadi", "Viman Nagar"],
        "transit": ["Pune Metro", "PMPML buses", "Company shuttles"],
        "tip": "Ask HR whether company shuttle routes cover your shortlisted neighborhood.",
    },
}


def generate_city_guide(city: str) -> Dict[str, object]:
    key = city.strip().lower()
    profile = CITY_PROFILES.get(key)
    checklist: List[str] = [
        "Verify deposit terms and rental agreement clauses",
        "Confirm internet/broadband availability before signing",
        "Locate nearest hospital, pharmacy, and grocery store",
        "Plan first-week commute route from accommodation to office",
    ]
    return {
        "city": city.strip(),
        "known_profile": profile is not None,
        "tech_hubs": list(profile["tech_hubs"]) if profile else [],
        "transit": list(profile["transit"]) if profile else ["Local transit", "Ride-hailing"],
        "tip": str(profile["tip"]) if profile else "Research commute times during peak office hours.",
        "checklist": checklist,
    }
