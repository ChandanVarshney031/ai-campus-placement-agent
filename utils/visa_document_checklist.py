"""Visa-document checklist generator for international students (CPT/OPT/H-1B).

Provides country/visa-type document checklists, offer-to-work-authorization
timelines, employer vs employee responsibility splits, and communication drafts.

Disclaimer: Informational checklist only — not legal or immigration advice.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any, Dict, List, Optional


IMMIGRATION_DISCLAIMER = (
    "This checklist is for informational and planning purposes only and does "
    "not constitute legal or immigration advice. Always confirm requirements "
    "with your university DSO/international office or a qualified immigration attorney."
)


@dataclass(frozen=True)
class ChecklistItem:
    """Single required document or action for a visa authorization workflow."""

    item_id: str
    title: str
    owner: str  # "student", "employer", or "university"
    days_before_start: int
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class VisaChecklistPlan:
    """Generated checklist and timeline for a specific country and visa track."""

    country: str
    visa_type: str
    target_start_date: str
    items: List[Dict[str, Any]]
    employer_email_draft: str
    disclaimer: str = IMMIGRATION_DISCLAIMER

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


VISA_CATALOG: Dict[str, Dict[str, List[ChecklistItem]]] = {
    "US": {
        "CPT": [
            ChecklistItem("cpt-offer", "Signed internship/job offer letter", "employer", 45, "Must include dates, role, and location."),
            ChecklistItem("cpt-advisor", "Academic advisor approval form", "university", 35, "Confirm course credit alignment."),
            ChecklistItem("cpt-i20", "Updated Form I-20 with CPT authorization", "university", 21, "Do not start work before CPT start date."),
            ChecklistItem("cpt-ssn", "Social Security Number (SSN) application", "student", 14, "Apply if you do not already hold an SSN."),
        ],
        "OPT": [
            ChecklistItem("opt-dso", "Request OPT recommendation I-20 from DSO", "university", 105, "Apply up to 90 days before graduation."),
            ChecklistItem("opt-i765", "File Form I-765 with USCIS", "student", 90, "Include passport photos, I-94, and fee."),
            ChecklistItem("opt-ead", "Receive EAD card before start date", "student", 14, "Verify dates and spelling immediately."),
            ChecklistItem("opt-e-verify", "Confirm E-Verify status (for STEM extension)", "employer", 7, "Needed later for 24-month STEM OPT."),
        ],
        "H-1B": [
            ChecklistItem("h1b-reg", "Electronic H-1B cap registration", "employer", 180, "Submitted during USCIS registration window."),
            ChecklistItem("h1b-lca", "Certified Labor Condition Application (LCA)", "employer", 120, "Filed with Department of Labor."),
            ChecklistItem("h1b-i129", "Form I-129 petition packet", "employer", 90, "Prepared by employer immigration counsel."),
            ChecklistItem("h1b-docs", "Degree certificates, transcripts & passport copy", "student", 100, "Provide clear scans to legal counsel."),
        ],
    },
    "UK": {
        "GRADUATE": [
            ChecklistItem("uk-cas", "Confirm successful course completion notification", "university", 60, "University reports to UKVI."),
            ChecklistItem("uk-brp", "Valid BRP / eVisa share code", "student", 45, "Must hold valid Student permission."),
            ChecklistItem("uk-app", "Online Graduate Route application & IHS fee", "student", 30, "Submit before Student visa expires."),
        ],
    },
    "CA": {
        "PGWP": [
            ChecklistItem("ca-letter", "Official completion letter & final transcripts", "university", 60, "Required from registrar office."),
            ChecklistItem("ca-app", "Online PGWP application via IRCC portal", "student", 30, "Apply within 180 days of completion."),
            ChecklistItem("ca-sin", "Update Social Insurance Number (SIN) expiry", "student", 7, "Update employer payroll records."),
        ],
    },
}


def list_supported_visas() -> Dict[str, List[str]]:
    """Return all supported country codes and their visa tracks."""
    return {country: sorted(tracks.keys()) for country, tracks in VISA_CATALOG.items()}


def generate_visa_checklist(
    country: str,
    visa_type: str,
    target_start_date: str,
    employer_name: str = "Hiring Team",
) -> VisaChecklistPlan:
    """Build a dated visa checklist and employer communication draft."""
    c_code = country.strip().upper()
    v_type = visa_type.strip().upper()
    tracks = VISA_CATALOG.get(c_code)
    if not tracks or v_type not in tracks:
        raise ValueError(f"Unsupported country/visa_type combination: {c_code}/{v_type}")

    start_dt = date.fromisoformat(target_start_date.strip())
    raw_items = sorted(tracks[v_type], key=lambda item: -item.days_before_start)

    dated_items: List[Dict[str, Any]] = []
    for item in raw_items:
        due_dt = start_dt - timedelta(days=item.days_before_start)
        entry = item.to_dict()
        entry["recommended_due_date"] = due_dt.isoformat()
        dated_items.append(entry)

    email_draft = (
        f"Subject: Work Authorization Coordination ({v_type}) — Start Date {start_dt.isoformat()}\n\n"
        f"Dear {employer_name},\n\n"
        f"I am excited to join the team on {start_dt.isoformat()}. To keep my {v_type} "
        f"work authorization on track, could we confirm the employer-side documents and "
        f"point of contact for HR/immigration coordination?\n\n"
        f"Thank you for your support!"
    )

    return VisaChecklistPlan(
        country=c_code,
        visa_type=v_type,
        target_start_date=start_dt.isoformat(),
        items=dated_items,
        employer_email_draft=email_draft,
    )


def summarize_by_owner(plan: VisaChecklistPlan) -> Dict[str, int]:
    """Count checklist items grouped by owner (student/employer/university)."""
    counts: Dict[str, int] = {"student": 0, "employer": 0, "university": 0}
    for item in plan.items:
        owner = str(item.get("owner", "student")).lower()
        counts[owner] = counts.get(owner, 0) + 1
    return counts
