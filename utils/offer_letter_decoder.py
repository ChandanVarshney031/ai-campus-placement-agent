import re
from typing import Any, Dict, List


LEGAL_DISCLAIMER = (
    "Informational guidance only — not legal advice. Consult a qualified legal "
    "professional or your campus placement cell before signing binding agreements."
)

CLAUSE_PATTERNS = [
    {
        "key": "training_bond",
        "title": "Training Bond / Service Agreement",
        "pattern": r"\b(bond|service\s+agreement|minimum\s+service|lock-?in|liquidated\s+damages)\b",
        "risk": "high",
        "plain_language": "Requires you to stay for a fixed period or pay a penalty if you leave early.",
        "question": "Is the bond amount proportionate to actual training costs, and is it pro-rated over the lock-in period?",
    },
    {
        "key": "upfront_fee",
        "title": "Upfront Fee / Security Deposit",
        "pattern": r"\b(registration\s+fee|security\s+deposit|training\s+fee|pay\s+before\s+joining|processing\s+fee)\b",
        "risk": "critical",
        "plain_language": "Legitimate campus employers do not charge candidates upfront fees for an offer or onboarding.",
        "question": "Why is an upfront payment requested? Verify with your campus placement cell immediately before paying anything.",
    },
    {
        "key": "non_compete",
        "title": "Non-Compete / Exclusivity Clause",
        "pattern": r"\b(non-?compete|competitor|exclusivity|restraint\s+of\s+trade)\b",
        "risk": "medium",
        "plain_language": "Restricts working for competing companies during or after employment. Post-employment non-competes are generally unenforceable in India.",
        "question": "Does this restriction apply only during active employment, or does it attempt to restrict post-employment roles?",
    },
    {
        "key": "probation_notice",
        "title": "Probation & Notice Period",
        "pattern": r"\b(probation|notice\s+period|buyout|termination\s+without\s+cause)\b",
        "risk": "medium",
        "plain_language": "Defines how long you are on probation and how many days' notice either side must give to exit.",
        "question": "Is the notice period symmetric for both employer and employee, and is notice-period buyout allowed?",
    },
    {
        "key": "ip_assignment",
        "title": "Intellectual Property (IP) Assignment",
        "pattern": r"\b(intellectual\s+property|invention|copyright|work\s+made\s+for\s+hire|moonlighting)\b",
        "risk": "low",
        "plain_language": "Assigns work created using company time or resources to the employer.",
        "question": "Does the IP clause carve out personal open-source or academic projects built outside work hours on personal devices?",
    },
    {
        "key": "clawback",
        "title": "Joining Bonus / Relocation Clawback",
        "pattern": r"\b(clawback|recover|repay\s+bonus|relocation\s+recovery)\b",
        "risk": "medium",
        "plain_language": "Requires repaying joining or relocation bonuses if you leave before a specified tenure.",
        "question": "Is the clawback pro-rated by months served, and does it apply if the company terminates the role?",
    },
]


def analyze_offer_letter(
    offer_text: str,
    sender_email: str = "",
    company_domain: str = "",
) -> Dict[str, Any]:
    """Decode offer letter clauses, flag risks, and run scam-verification checks."""
    text = (offer_text or "").strip()
    clauses_found: List[Dict[str, Any]] = []
    questions_before_signing: List[str] = []

    for spec in CLAUSE_PATTERNS:
        match = re.search(spec["pattern"], text, flags=re.IGNORECASE)
        if match:
            start = max(0, match.start() - 60)
            end = min(len(text), match.end() + 100)
            excerpt = text[start:end].replace("\n", " ").strip()
            clauses_found.append(
                {
                    "key": spec["key"],
                    "title": spec["title"],
                    "risk": spec["risk"],
                    "plain_language": spec["plain_language"],
                    "excerpt": f"...{excerpt}...",
                }
            )
            questions_before_signing.append(spec["question"])

    if not questions_before_signing:
        questions_before_signing.append(
            "Can you confirm the exact notice period, probation duration, and whether any bond or clawback applies?"
        )

    # Scam-verification checklist
    email_clean = (sender_email or "").strip().lower()
    domain_clean = (company_domain or "").strip().lower()
    free_email_domains = ("gmail.com", "yahoo.com", "outlook.com", "hotmail.com")
    uses_free_email = any(email_clean.endswith(f"@{d}") for d in free_email_domains)
    domain_matches = bool(email_clean and domain_clean and email_clean.endswith(domain_clean))
    has_upfront_fee = any(c["key"] == "upfront_fee" for c in clauses_found)

    scam_checklist = [
        {
            "check": "Official company email domain",
            "status": "fail" if uses_free_email else ("pass" if domain_matches else "warn"),
            "detail": (
                "Sender uses a free webmail address — high scam risk."
                if uses_free_email
                else ("Sender domain matches company domain." if domain_matches else "Verify sender email against official company domain.")
            ),
        },
        {
            "check": "No upfront payment or security deposit",
            "status": "fail" if has_upfront_fee else "pass",
            "detail": (
                "Upfront fee language detected — do not pay money for an offer."
                if has_upfront_fee
                else "No upfront fee or deposit language detected."
            ),
        },
        {
            "check": "Verifiable CIN / GSTIN / HR signatory",
            "status": "warn",
            "detail": "Confirm the company's CIN on MCA portal and verify the HR signatory on LinkedIn.",
        },
    ]

    risk_levels = [c["risk"] for c in clauses_found]
    if "critical" in risk_levels or uses_free_email:
        overall_risk = "High / Verify Authenticity"
    elif "high" in risk_levels:
        overall_risk = "Elevated (Review Bond/Lock-in)"
    elif risk_levels:
        overall_risk = "Moderate (Standard Clauses)"
    else:
        overall_risk = "Low (No Major Red Flags Detected)"

    return {
        "overall_risk": overall_risk,
        "clauses": clauses_found,
        "scam_checklist": scam_checklist,
        "questions_before_signing": questions_before_signing,
        "disclaimer": LEGAL_DISCLAIMER,
    }
