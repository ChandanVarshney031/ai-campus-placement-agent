# ADR-0003: Deterministic Scoring & Rule-Based Fallbacks with AI Scoped to Feedback

- **Status:** Accepted
- **Date:** 2026-12-24
- **Area:** Architecture & Trustworthy Evaluation
- **Deciders / Issue:** Core Maintainers (#494, #2384, #2442)

---

## Context

Large language models are inherently non-deterministic across runs and can hallucinate metrics, fluctuate ATS scores for identical resumes, or fail during API outages/quota limits. For placement preparation tools—such as ATS scoring, salary calculators, aptitude grading, bullet quantification, and portal answer shortening—inconsistent numbers or missing fallbacks break student trust.

## Decision

We separate deterministic computation from generative coaching across all evaluation features:

1. **Deterministic Core Scoring & Calculations:** Objective rules compute the 100-point ATS resume breakdown (`docs/SCORE_CONSISTENCY.md`), CTC-to-in-hand salary math (`data/salary_calculator_assumptions.json`), aptitude grading/difficulty adaptation, and eligibility checks without LLM calls so identical inputs yield identical scores.
2. **Rule-Based Offline Fallbacks:** Features that offer AI feedback (such as group discussion coaching, bullet quantification, and portal answer shortening) must work standalone via deterministic rule-based engines when `GEMINI_API_KEY` is unset or an AI call fails.
3. **Strict No-Fabrication Guardrails:** Writing assistants explicitly forbid inventing unverified metrics, company experience, or claims absent from the candidate's input, and student-facing scores include clear advisory explanations (`AI Limitations`).

## Alternatives Considered

- **Pure LLM Scoring for Resumes and Calculators:** Rejected because score drift between retries confuses students and fails reproducibility tests.

## Consequences

### Positive
- Reproducible ATS scores, grades, and salary figures verifiable via fast property-based (`Hypothesis`) and unit tests.
- Core platform usability even without a configured AI API key or during provider downtime.

### Negative / Trade-offs
- Deterministic rule engines require curated keyword sets and test fixtures to handle diverse resume formatting cleanly.

## References

- `docs/SCORE_CONSISTENCY.md`, `utils/aptitude_service.py`, `utils/bullet_quantifier_service.py`
- `data/salary_calculator_assumptions.json`, `tests/test_property_based.py`
