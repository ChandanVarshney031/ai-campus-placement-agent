"""Alumni mentor matching algorithm and introduction template helpers.

Ranks opt-in alumni mentors against a student's target company, role, and
availability using a transparent weighted compatibility score.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Set


@dataclass(frozen=True)
class AlumniMentor:
    """Opt-in alumni mentor profile."""

    mentor_id: str
    display_name: str
    company: str
    role: str
    skills: List[str] = field(default_factory=list)
    available_slots: List[str] = field(default_factory=list)
    response_rate: float = 0.8  # 0.0 - 1.0
    opt_in: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class StudentMentee:
    """Student profile used for ranking alumni mentor matches."""

    student_id: str
    display_name: str
    target_companies: List[str] = field(default_factory=list)
    target_role: str = ""
    skills: List[str] = field(default_factory=list)


def score_mentor_match(student: StudentMentee, mentor: AlumniMentor) -> Dict[str, Any]:
    """Compute a 0-100 compatibility score with component breakdown."""
    if not mentor.opt_in or not mentor.available_slots:
        return {"mentor_id": mentor.mentor_id, "score": 0.0, "eligible": False, "breakdown": {}}

    role_score = 35.0 if student.target_role.strip().lower() == mentor.role.strip().lower() else 10.0
    company_set = {c.strip().lower() for c in student.target_companies}
    company_score = 25.0 if mentor.company.strip().lower() in company_set else 0.0

    s_skills: Set[str] = {s.strip().lower() for s in student.skills if s.strip()}
    m_skills: Set[str] = {s.strip().lower() for s in mentor.skills if s.strip()}
    skill_overlap = len(s_skills & m_skills) / len(s_skills) if s_skills else 0.5
    skill_score = skill_overlap * 20.0

    resp_score = min(1.0, max(0.0, float(mentor.response_rate))) * 20.0
    total = round(min(100.0, role_score + company_score + skill_score + resp_score), 2)

    return {
        "mentor_id": mentor.mentor_id,
        "display_name": mentor.display_name,
        "company": mentor.company,
        "role": mentor.role,
        "score": total,
        "eligible": True,
        "available_slots": list(mentor.available_slots),
        "breakdown": {
            "role": round(role_score, 1),
            "company": round(company_score, 1),
            "skills": round(skill_score, 1),
            "responsiveness": round(resp_score, 1),
        },
    }


def rank_alumni_mentors(
    student: StudentMentee,
    mentors: List[AlumniMentor],
    limit: int = 5,
) -> List[Dict[str, Any]]:
    """Return top-ranked eligible alumni mentors for a student."""
    scored = [score_mentor_match(student, m) for m in mentors]
    eligible = [item for item in scored if item["eligible"]]
    eligible.sort(key=lambda item: (-float(item["score"]), item["mentor_id"]))
    return eligible[: max(1, limit)]


def build_intro_message(student: StudentMentee, mentor: AlumniMentor, slot: str = "") -> str:
    """Draft a concise introduction message for requesting a mentor chat."""
    role_text = student.target_role or mentor.role
    slot_line = f" Would {slot} work for a quick 20-minute chat?" if slot else " Would you be open to a quick 20-minute chat?"
    return (
        f"Hi {mentor.display_name},\n\n"
        f"I'm {student.display_name} preparing for {role_text} roles and saw your experience at {mentor.company}. "
        f"I'd really appreciate hearing how you approached your prep and interviews.{slot_line}\n\n"
        f"Thanks so much!"
    )
