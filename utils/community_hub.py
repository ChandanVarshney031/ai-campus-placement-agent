"""Community hub configuration for Discord/Slack channels, chapters, and demo days.

Manages community channels, verification roles (student/alumni/recruiter),
and chapter creation checklists.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


VERIFICATION_ROLES: Dict[str, str] = {
    "student": "College email verification required.",
    "alumni": "Graduation year + LinkedIn or corporate email verification.",
    "recruiter": "Official corporate domain verification required.",
    "moderator": "Appointed by project maintainers after community review.",
}


@dataclass(frozen=True)
class CommunityChannel:
    """Single community space (Discord/Slack/chapter/demo day)."""

    channel_id: str
    name: str
    platform: str
    topic: str
    invite_url: str = ""
    guidelines: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


DEFAULT_CHANNELS: List[CommunityChannel] = [
    CommunityChannel("discord-general", "Placement Prep Lounge", "discord", "Daily motivation, Q&A, and resource sharing."),
    CommunityChannel("discord-drives", "Drive Alerts & Debriefs", "discord", "Verified campus drive notices and post-interview notes."),
    CommunityChannel("slack-mentors", "Alumni & TPO Connect", "slack", "Structured mentor office hours and demo-day coordination."),
    CommunityChannel("demo-days", "Monthly Project Demo Days", "events", "Showcase resume projects and get peer feedback."),
]


def build_chapter_starter_kit(college_name: str, city: str, lead_name: str) -> Dict[str, Any]:
    """Generate a structured starter kit payload for launching a campus chapter."""
    return {
        "college_name": college_name.strip(),
        "city": city.strip(),
        "lead_name": lead_name.strip(),
        "checklist": [
            "Confirm chapter lead and 2 co-organizers.",
            "Set up Discord/Slack channel with Code of Conduct pinned.",
            "Schedule first monthly project demo day or mock drive.",
            "Share verified invite link with your batch placement group.",
        ],
        "verification_roles": dict(VERIFICATION_ROLES),
    }
