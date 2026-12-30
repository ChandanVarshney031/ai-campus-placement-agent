from datetime import date, timedelta
from typing import Any, Dict, List


EXIT_CHECKLIST_BY_TYPE: Dict[str, List[Dict[str, str]]] = {
    "MNC / Enterprise IT": [
        {"id": "resignation_ack", "title": "Resignation Acceptance Email", "vault_url": "/document-vault?doc=resignation_ack"},
        {"id": "no_dues", "title": "No-Dues / Asset Handover Clearance (IT, ID Card, Library)", "vault_url": "/document-vault?doc=no_dues"},
        {"id": "relieving_letter", "title": "Official Relieving Letter", "vault_url": "/document-vault?doc=relieving_letter"},
        {"id": "experience_letter", "title": "Service / Experience Certificate", "vault_url": "/document-vault?doc=experience_letter"},
        {"id": "fnf_statement", "title": "Full & Final (FnF) Settlement + Form 16", "vault_url": "/document-vault?doc=fnf"},
    ],
    "Product / Big Tech": [
        {"id": "resignation_ack", "title": "HR Separation Confirmation", "vault_url": "/document-vault?doc=resignation_ack"},
        {"id": "laptop_return", "title": "Laptop & Hardware Return Receipt", "vault_url": "/document-vault?doc=no_dues"},
        {"id": "relieving_letter", "title": "Digital Relieving & Experience Letter", "vault_url": "/document-vault?doc=relieving_letter"},
        {"id": "esop_pf", "title": "ESOP / RSU Vesting & PF Exit/Transfer Summary", "vault_url": "/document-vault?doc=uan"},
    ],
    "Startup / Growth-Stage": [
        {"id": "resignation_ack", "title": "Founder / HR Relieving Confirmation", "vault_url": "/document-vault?doc=resignation_ack"},
        {"id": "relieving_letter", "title": "Signed Relieving & Experience Letter (PDF)", "vault_url": "/document-vault?doc=relieving_letter"},
        {"id": "payslips", "title": "Last 3 Months Payslips", "vault_url": "/document-vault?doc=payslips"},
    ],
}

NEXT_JOB_CARRYOVER_DOCS: List[str] = [
    "Relieving Letter (mandatory for next employer BGV)",
    "Experience / Service Certificate",
    "Last 3 Months Payslips & Bank Credit Proof",
    "Form 16 / Tax Deduction Summary",
    "UAN & EPF Member ID (for PF transfer)",
]

EXIT_LETTER_TEMPLATES: List[Dict[str, str]] = [
    {
        "title": "Formal Resignation Letter",
        "body": (
            "Subject: Resignation – [Your Name] ([Employee ID])\n\n"
            "Dear [Manager/HR Name],\n"
            "Please accept this email as formal notification of my resignation from [Role] at [Company], "
            "with my last working day on [LWD Date] as per my notice period. Thank you for the opportunities.\n\n"
            "Sincerely,\n[Your Name]"
        ),
    },
    {
        "title": "Notice-Period Buyout / Early Release Request",
        "body": (
            "Subject: Request for Early Release / Notice-Period Buyout – [Your Name]\n\n"
            "Dear [Manager/HR Name],\n"
            "I have completed handover of my active tasks. I kindly request an early release on [Target Date] "
            "with notice-period buyout/leave adjustment as per company policy.\n\n"
            "Regards,\n[Your Name]"
        ),
    },
    {
        "title": "Relieving-Letter Follow-up",
        "body": (
            "Subject: Follow-up: Relieving & Experience Letter – [Your Name] ([Employee ID])\n\n"
            "Dear HR Team,\n"
            "My last working day was [LWD Date] and all clearance formalities are complete. "
            "Could you please share my Relieving Letter and FnF timeline?\n\n"
            "Thank you,\n[Your Name]"
        ),
    },
]


def _build_deadline_reminders(last_working_day: str) -> List[Dict[str, str]]:
    base_date = None
    if last_working_day:
        try:
            base_date = date.fromisoformat(last_working_day.strip())
        except ValueError:
            base_date = None

    offsets = [
        (-14, "Confirm handover plan & check leave-encashment / buyout rules"),
        (-3, "Complete IT asset return & No-Dues clearance"),
        (0, "Last Working Day: download payslips & get resignation acceptance"),
        (15, "Follow up with HR for Relieving Letter, FnF & Form 16"),
    ]
    reminders: List[Dict[str, str]] = []
    for days, action in offsets:
        when = (base_date + timedelta(days=days)).isoformat() if base_date else f"LWD {days:+d} days"
        reminders.append({"when": when, "action": action})
    return reminders


def get_exit_tracker_data(
    company_type: str = "MNC / Enterprise IT",
    last_working_day: str = "",
) -> Dict[str, Any]:
    selected_type = company_type if company_type in EXIT_CHECKLIST_BY_TYPE else "MNC / Enterprise IT"
    return {
        "company_types": list(EXIT_CHECKLIST_BY_TYPE.keys()),
        "selected_type": selected_type,
        "last_working_day": last_working_day,
        "checklist": EXIT_CHECKLIST_BY_TYPE[selected_type],
        "reminders": _build_deadline_reminders(last_working_day),
        "carryover_docs": NEXT_JOB_CARRYOVER_DOCS,
        "templates": EXIT_LETTER_TEMPLATES,
    }
