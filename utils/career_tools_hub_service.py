"""
Career Tools Hub Service.
=========================
Organizes reference, outreach, portfolio, and career-transition tools
by placement lifecycle stage:
Prepare -> Apply -> Interview -> Negotiate -> Join -> Beyond Campus.
"""

from typing import Any, Dict, List, Optional


def build_career_tools_hub(student_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Returns lifecycle-grouped career tools with one-line value props,
    last-used timestamps, and completion states.
    """
    return [
        {
            "stage": "Prepare",
            "icon": "fa-compass",
            "tools": [
                {
                    "id": "resume_builder",
                    "title": "Resume Builder",
                    "url": "/resume-builder",
                    "value_prop": "Build an ATS-friendly single-column resume from structured sections.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
                {
                    "id": "resume_review",
                    "title": "Resume Format & ATS Check",
                    "url": "/resume/review",
                    "value_prop": "Detect layout, table, and formatting issues before submitting.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
                {
                    "id": "career_preferences",
                    "title": "Career Preferences",
                    "url": "/career-preferences",
                    "value_prop": "Set target roles, locations, and work-mode preferences.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
            ],
        },
        {
            "stage": "Apply",
            "icon": "fa-paper-plane",
            "tools": [
                {
                    "id": "saved_jds",
                    "title": "Saved Job Descriptions",
                    "url": "/saved-job-descriptions",
                    "value_prop": "Store and reuse target job descriptions for tailored matching.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
                {
                    "id": "eligibility_checker",
                    "title": "Eligibility Checker",
                    "url": "/eligibility-checker",
                    "value_prop": "Check CGPA, backlog, and branch eligibility across companies.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
                {
                    "id": "company_guides",
                    "title": "Company Hiring Guides",
                    "url": "/companies",
                    "value_prop": "Review verified company rounds, topics, and hiring criteria.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
            ],
        },
        {
            "stage": "Interview",
            "icon": "fa-comments",
            "tools": [
                {
                    "id": "intro_builder",
                    "title": "Self-Introduction Builder",
                    "url": "/intro-builder",
                    "value_prop": "Craft and time a concise 60-second self-introduction.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
                {
                    "id": "prep_notes",
                    "title": "Preparation Notes",
                    "url": "/notes",
                    "value_prop": "Organize Technical, DSA, and HR revision notes in one place.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
                {
                    "id": "company_checklist",
                    "title": "Company Prep Checklist",
                    "url": "/company-checklist",
                    "value_prop": "Track company-specific preparation milestones.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
            ],
        },
        {
            "stage": "Negotiate",
            "icon": "fa-scale-balanced",
            "tools": [
                {
                    "id": "offer_comparison",
                    "title": "Offer Comparison",
                    "url": "/offer-comparison",
                    "value_prop": "Compare base pay, bonuses, equity, and deadlines side by side.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
                {
                    "id": "ctc_calculator",
                    "title": "CTC & In-Hand Calculator",
                    "url": "/ctc-calculator",
                    "value_prop": "Break down annual CTC into monthly in-hand pay and deductions.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
            ],
        },
        {
            "stage": "Join",
            "icon": "fa-clipboard-check",
            "tools": [
                {
                    "id": "drive_day_checklist",
                    "title": "Drive-Day Checklist",
                    "url": "/drive-day-checklist",
                    "value_prop": "Verify documents, dress code, and logistics before placement day.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
                {
                    "id": "readiness_dashboard",
                    "title": "Placement Readiness Dashboard",
                    "url": "/placement-readiness",
                    "value_prop": "See overall readiness score and next recommended actions.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
            ],
        },
        {
            "stage": "Beyond Campus",
            "icon": "fa-rocket",
            "tools": [
                {
                    "id": "activity_timeline",
                    "title": "Activity Timeline",
                    "url": "/activity-timeline",
                    "value_prop": "Review your chronological history of revisions, practice, and wins.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
                {
                    "id": "mentor_plan",
                    "title": "Mentor Plan Sharing",
                    "url": "/mentor-plan",
                    "value_prop": "Share a read-only preparation plan link with faculty or mentors.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
                {
                    "id": "peer_groups",
                    "title": "Peer Accountability Groups",
                    "url": "/peer-groups",
                    "value_prop": "Track shared placement goals with peers without exposing private data.",
                    "last_used": "Not used yet",
                    "completion_state": "Not Started",
                },
            ],
        },
    ]
