"""Mobile universal-link and deep-link route mapping helpers.

Resolves incoming `/app/<entity>/<id>` paths to native screen names with
automatic web URL fallbacks when the mobile app is not installed.
"""

from __future__ import annotations

from typing import Any, Dict


DEEP_LINK_ROUTES: Dict[str, str] = {
    "tracker": "TrackerDetailScreen",
    "analysis": "AnalysisReportScreen",
    "company": "CompanyPrepScreen",
    "interview": "MockInterviewScreen",
    "roadmap": "RoadmapScreen",
}


def resolve_mobile_deep_link(
    path: str,
    web_base_url: str = "https://ai-campus-placement-agent.vercel.app",
) -> Dict[str, Any]:
    """Map an app deep-link path to a mobile screen and web fallback URL."""
    parts = [p for p in path.strip("/").split("/") if p]
    if parts and parts[0].lower() == "app":
        parts = parts[1:]

    entity = parts[0].lower() if parts else "home"
    entity_id = parts[1] if len(parts) > 1 else ""
    screen = DEEP_LINK_ROUTES.get(entity, "HomeScreen")
    web_path = f"/{entity}/{entity_id}" if entity_id else f"/{entity}"
    return {
        "entity": entity,
        "entity_id": entity_id,
        "screen": screen,
        "matched": entity in DEEP_LINK_ROUTES,
        "web_fallback_url": f"{web_base_url.rstrip('/')}{web_path}",
    }
