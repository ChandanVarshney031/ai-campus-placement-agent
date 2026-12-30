"""Placement cell announcement templates students can forward to TPOs.

Provides email and WhatsApp-ready adoption request templates with merge-field
personalization, category filtering, and request tracking helpers.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class AnnouncementTemplate:
    """Reusable template helping students recommend a tool to their TPO."""

    template_id: str
    feature_name: str
    channel: str  # "email" or "whatsapp"
    subject: str
    body: str
    audience: str = "Training & Placement Officer"
    landing_path: str = "/"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AdoptionRequestRecord:
    """Tracks that a student requested or forwarded a template to their TPO."""

    request_id: str
    user_id: str
    template_id: str
    college_name: str
    channel: str
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


TEMPLATE_LIBRARY: List[AnnouncementTemplate] = [
    AnnouncementTemplate(
        template_id="resume-analyzer-email",
        feature_name="AI Resume Analyzer",
        channel="email",
        subject="Suggestion for {college_name}: Free AI Resume Readiness Tool for Batch {batch_year}",
        body=(
            "Dear {tpo_name},\n\n"
            "I am {student_name} from the {batch_year} batch at {college_name}. "
            "I recently started using the AI Campus Placement Agent to check ATS readiness "
            "and identify skill gaps before upcoming drives.\n\n"
            "Would the Placement Cell consider sharing this free tool with our batch? "
            "Students can explore a sample analysis without signing up here: {platform_url}{landing_path}\n\n"
            "Warm regards,\n{student_name}"
        ),
        landing_path="/demo",
    ),
    AnnouncementTemplate(
        template_id="resume-analyzer-whatsapp",
        feature_name="AI Resume Analyzer",
        channel="whatsapp",
        subject="",
        body=(
            "Hi {tpo_name}, sharing a useful free resource for {college_name} Batch {batch_year}: "
            "AI Campus Placement Agent helps students run ATS checks and spot resume gaps before drives. "
            "Try the demo here: {platform_url}{landing_path}"
        ),
        landing_path="/demo",
    ),
    AnnouncementTemplate(
        template_id="mock-interview-email",
        feature_name="Mock Interview Studio",
        channel="email",
        subject="Mock Interview Practice Platform for {college_name} Placement Prep",
        body=(
            "Dear {tpo_name},\n\n"
            "Many students in the {batch_year} batch are preparing for technical and HR interviews. "
            "The Mock Interview Studio on AI Campus Placement Agent offers structured practice "
            "and instant rubric feedback.\n\n"
            "You can preview the platform here: {platform_url}{landing_path}\n\n"
            "Best regards,\n{student_name}"
        ),
        landing_path="/companies",
    ),
    AnnouncementTemplate(
        template_id="drive-readiness-whatsapp",
        feature_name="Drive Day Checklist & Prep Guides",
        channel="whatsapp",
        subject="",
        body=(
            "Hello {tpo_name}, students at {college_name} can use this free Drive Day Checklist "
            "and company prep hub to prepare for {batch_year} campus drives: {platform_url}{landing_path}"
        ),
        landing_path="/companies",
    ),
]


def list_templates(
    channel: Optional[str] = None,
    feature_name: Optional[str] = None,
) -> List[AnnouncementTemplate]:
    """Filter the TPO announcement template library by channel or feature."""
    ch = channel.strip().lower() if channel else ""
    feat = feature_name.strip().lower() if feature_name else ""
    results: List[AnnouncementTemplate] = []
    for tpl in TEMPLATE_LIBRARY:
        if ch and tpl.channel.lower() != ch:
            continue
        if feat and feat not in tpl.feature_name.lower():
            continue
        results.append(tpl)
    return results


def render_template(
    template_id: str,
    merge_fields: Dict[str, str],
    platform_url: str = "https://ai-campus-placement-agent.vercel.app",
) -> Dict[str, Any]:
    """Personalize a TPO announcement template using merge fields."""
    tpl = next((t for t in TEMPLATE_LIBRARY if t.template_id == template_id), None)
    if tpl is None:
        raise ValueError(f"Unknown template_id: {template_id}")

    defaults: Dict[str, str] = {
        "student_name": "a student",
        "college_name": "our college",
        "tpo_name": "Placement Cell",
        "batch_year": "2026",
        "platform_url": platform_url.rstrip("/"),
        "landing_path": tpl.landing_path,
    }
    context = {**defaults, **{k: str(v).strip() for k, v in merge_fields.items() if str(v).strip()}}
    return {
        "template_id": tpl.template_id,
        "feature_name": tpl.feature_name,
        "channel": tpl.channel,
        "subject": tpl.subject.format(**context) if tpl.subject else "",
        "body": tpl.body.format(**context),
        "landing_url": f"{context['platform_url']}{tpl.landing_path}",
    }


def record_adoption_request(
    user_id: str,
    template_id: str,
    college_name: str,
    channel: str = "email",
) -> AdoptionRequestRecord:
    """Create a tracking record when a student forwards a template to their TPO."""
    now = datetime.now(timezone.utc)
    request_id = f"TPO-{user_id[:6].upper()}-{int(now.timestamp())}"
    return AdoptionRequestRecord(
        request_id=request_id,
        user_id=user_id.strip(),
        template_id=template_id.strip(),
        college_name=college_name.strip(),
        channel=channel.strip().lower(),
        created_at=now.isoformat(),
    )
