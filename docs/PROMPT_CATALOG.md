
# AI Prompt Catalog & Maintenance Guide

Every AI feature in AI Campus Placement Agent is backed by a versioned prompt template in [`prompts/`](../prompts/) and loaded through [`utils/prompt_loader.py`](../utils/prompt_loader.py). This guide documents every prompt's purpose, version, required input fields, expected output schema, and known failure modes.

---

## Rules for Changing an Existing Prompt

1. **Bump the Version:** Update `# version: X.Y.Z` at the top of `prompts/<name>.txt` (using semantic versioning: patch for wording fixes, minor for new optional fields, major for breaking schema changes).
2. **Preserve Required Placeholders & Output Schema:** Keep every `{placeholder}` expected by the calling agent, or update the caller and its tests in the same PR.
3. **Run Regression Tests:** Run the prompt catalog sync check and prompt evaluation tests before opening a pull request:
   ```bash
   python -m unittest tests.test_prompt_catalog_docs -v
   ```
   Also review [`docs/PROMPT_EVALUATION.md`](PROMPT_EVALUATION.md) for offline regression evaluation guidelines.
4. **Update This Catalog:** Update the corresponding entry below whenever input fields, output keys, version, or failure modes change.

---

## Template for Documenting New Prompts

Copy this template when adding a new `prompts/<name>.txt` file:

```markdown
### `<prompt_name>`
- **File:** `prompts/<prompt_name>.txt`
- **Version:** `1.0.0`
- **Purpose:** <One-sentence summary of what the prompt produces.>
- **Input Fields:** `field_1`, `field_2`
- **Expected Output Schema:** JSON object with keys `key_a`, `key_b` (or plain text if unstructured)
- **Known Failure Modes:** <e.g., JSON wrapping in markdown fences, missing optional fields, fallback behavior>
```

---

## Registered Prompts (`prompts/*.txt`)

### `analysis`
- **File:** `prompts/analysis.txt`
- **Version:** `1.1.0`
- **Purpose:** Performs full resume analysis against an optional job description and company profile, with fixed rules and output JSON schema isolated in `=== SYSTEM ===` and delimited candidate/JD data in `=== USER ===` (#2075).
- **Input Fields:** `company_name`, `company_details`, `job_description`, `resume_text`
- **Expected Output Schema:** JSON object containing `resume_analysis` (`ats_score`, `summary`, `strengths`, `weaknesses`, `grammar_suggestions`, `formatting_suggestions`, `project_feedback`, `experience_feedback`, `missing_skills`, `overall_recommendation`), `job_match` (`match_percentage`, `matched_skills`, `required_certifications`, `recommended_improvements`, `top_5_resume_changes`, `skill_gap`), `interview_questions`, and `learning_roadmap`.
- **Known Failure Modes:** Truncated or non-JSON output on very long resumes (retried via `analysis_json_retry`); AI service unavailability triggers rule-based basic analysis fallback.

### `analysis_json_retry`
- **File:** `prompts/analysis_json_retry.txt`
- **Version:** `1.1.0`
- **Purpose:** Re-prompts the model to return strictly valid JSON when `analysis` returns malformed JSON.
- **Input Fields:** `original_prompt`
- **Expected Output Schema:** Single valid JSON object matching the `analysis` schema.
- **Known Failure Modes:** Model still wraps output in markdown code fences (` ```json `) or hits request timeout.

### `bullet_optimizer`
- **File:** `prompts/bullet_optimizer.txt`
- **Version:** `1.0.0`
- **Purpose:** Rewrites a single resume bullet into three tailored variations (`metric`, `action`, `role`).
- **Input Fields:** `original_bullet`, `company_name`, `role_target`, `context`
- **Expected Output Schema:** JSON object with `rewrites` array of items containing `flavor_id`, `rewritten_bullet`, `impact_score_boost`, `explanation`.
- **Known Failure Modes:** Inventing ungrounded metrics if `original_bullet` lacks numbers; mitigated by placeholder tokens (`[X%]`).

### `bullet_rewrite`
- **File:** `prompts/bullet_rewrite.txt`
- **Version:** `1.0.0`
- **Purpose:** Batch-rewrites weak, passive, or unquantified resume bullets into Action + Task + Result format.
- **Input Fields:** `target_role`, `company_name`, `bullets_json`
- **Expected Output Schema:** JSON object with `rewrites` array containing `original_bullet`, `action_verb`, `technology_used`, `task`, `measurable_result`, `suggested_rewrite`.
- **Known Failure Modes:** Returning fewer items than `bullets_json` or hallucinating tools not in the resume (checked by grounding validation).

### `coding_eval`
- **File:** `prompts/coding_eval.txt`
- **Version:** `1.0.0`
- **Purpose:** Evaluates candidate source code against a coding problem and test cases with complexity analysis.
- **Input Fields:** `problem_title`, `problem_description`, `constraints`, `test_cases`, `language`, `candidate_code`
- **Expected Output Schema:** JSON object with `correctness_score`, `code_quality_score`, `all_passed`, `test_case_results` (`id`, `input`, `expected`, `actual`, `passed`, `explanation`), `time_complexity`, `time_complexity_explanation`, `space_complexity`, `space_complexity_explanation`, `optimization_suggestions`, `feedback`.
- **Known Failure Modes:** Simulated execution may miscount edge cases on complex recursion or floating-point rounding.

### `coding_problem`
- **File:** `prompts/coding_problem.txt`
- **Version:** `1.0.0`
- **Purpose:** Generates a campus-placement DSA coding problem with starter code and test cases.
- **Input Fields:** `company_name`, `difficulty`, `category`
- **Expected Output Schema:** JSON object with `title`, `difficulty`, `category`, `company`, `description`, `input_format`, `output_format`, `constraints`, `examples` (`input`, `output`, `explanation`), `starter_code` (`python`, `cpp`, `java`), `test_cases` (`id`, `input`, `expected`).
- **Known Failure Modes:** Missing starter code for one language or inconsistent example input/output formatting.

### `cover_letter`
- **File:** `prompts/cover_letter.txt`
- **Version:** `1.1.0`
- **Purpose:** Drafts a tailored 3–4 paragraph cover letter grounded strictly in the student's resume and JD.
- **Input Fields:** `resume_text`, `job_description`, `company_name`, `role_title`, `tone`
- **Expected Output Schema:** JSON object with `cover_letter`, `matched_skills`, `paragraph_count`, `word_count`, `tone`, `company_name`.
- **Known Failure Modes:** Exceeding 4 paragraphs or introducing skills absent from `resume_text`.

### `follow_up_note`
- **File:** `prompts/follow_up_note.txt`
- **Version:** `1.0.0`
- **Purpose:** Drafts a concise post-interview thank-you or follow-up note.
- **Input Fields:** `company_name`, `role_title`, `note_type`, `note_type_label`, `interview_detail`, `detail_instruction`
- **Expected Output Schema:** Plain-text email/message body ready for student review (unstructured text).
- **Known Failure Modes:** Generic phrasing if `interview_detail` is left empty.

### `gd_evaluation`
- **File:** `prompts/gd_evaluation.txt`
- **Version:** `1.0.0`
- **Purpose:** Evaluates a student's Group Discussion (GD) opening or rebuttal contribution.
- **Input Fields:** `category`, `topic_title`, `topic_description`, `contribution_type`, `word_count`, `contribution_text`
- **Expected Output Schema:** JSON object with `overall_score`, `scores` (`content`, `structure`, `balance`, `clarity`), `criteria_feedback`, `strengths`, `improvements`, `stronger_opening`, `missed_counterpoint`, `summary_verdict`.
- **Known Failure Modes:** Over-penalizing short openings when `word_count` is low.

### `hr_answer_review`
- **File:** `prompts/hr_answer_review.txt`
- **Version:** `1.1.0`
- **Purpose:** Reviews a student's prepared HR interview answer for clarity, length, and red flags.
- **Input Fields:** `candidate_submission_json`
- **Expected Output Schema:** JSON object with `clarity_score`, `clarity_feedback`, `length_assessment`, `length_feedback`, `red_flags_detected`, `strengths`, `suggestions`.
- **Known Failure Modes:** Returning empty `strengths` on very brief answers.

### `interview_eval`
- **File:** `prompts/interview_eval.txt`
- **Version:** `1.0.0`
- **Purpose:** Evaluates a mock interview answer across communication, technical accuracy, filler words, and STAR structure.
- **Input Fields:** `question_type`, `question`, `candidate_answer`
- **Expected Output Schema:** JSON object with `confidence_score`, `communication_score`, `technical_accuracy`, `verbal_clarity_score`, `filler_words_detected`, `filler_word_count`, `clarity`, `structure`, `relevance`, `tip`, `star_analysis` (`situation`, `task`, `action`, `result`), `star_method_analysis`, `used_star`, `feedback`.
- **Known Failure Modes:** Misclassifying technical answers without STAR structure if `question_type` is not checked.

### `linkedin_assets`
- **File:** `prompts/linkedin_assets.txt`
- **Version:** `1.0.0`
- **Purpose:** Converts a candidate's resume into LinkedIn headline options, About section, and recruiter keywords.
- **Input Fields:** `target_role`, `resume_text`
- **Expected Output Schema:** JSON object with `headline_options` (`headline`, `type`, `description`), `about_section`, `recruiter_keywords`.
- **Known Failure Modes:** Headlines exceeding LinkedIn's 220-character limit.

### `linkedin_recommendations`
- **File:** `prompts/linkedin_recommendations.txt`
- **Version:** `1.0.0`
- **Purpose:** Generates targeted LinkedIn profile headline rewrites and improvement suggestions.
- **Input Fields:** `target_role`, `headline`, `about`, `experience`, `skills`
- **Expected Output Schema:** JSON object with `headline_rewrites`, `suggestions`.
- **Known Failure Modes:** Generic suggestions when `about` or `experience` inputs are sparse.

### `outreach`
- **File:** `prompts/outreach.txt`
- **Version:** `1.0.0`
- **Purpose:** Generates tailored cover letter, LinkedIn InMail, cold email, and subject lines for a role.
- **Input Fields:** `company_name`, `role_title`, `tone`, `company_details`, `job_description`, `matched_skills`, `strengths`, `resume_summary`, `ats_score`, `experience_context`
- **Expected Output Schema:** JSON object with `tone`, `role_title`, `company_name`, `cover_letter`, `linkedin_inmail`, `cold_email`, `subject_lines`, `key_highlights`.
- **Known Failure Modes:** InMail exceeding 300-word conciseness expectations.

### `project_deep_dive_eval`
- **File:** `prompts/project_deep_dive_eval.txt`
- **Version:** `1.0.0`
- **Purpose:** Scores a candidate's project defense answer on clarity, technical depth, and resume consistency.
- **Input Fields:** `project_title`, `tech_stack`, `project_description`, `question`, `candidate_answer`
- **Expected Output Schema:** JSON object with `clarity_score`, `depth_score`, `consistency_score`, `overall_score`, `is_consistent`, `tip`, `feedback`, `clarity_feedback`, `depth_feedback`, `consistency_feedback`.
- **Known Failure Modes:** Marking `is_consistent` false when the candidate elaborates on valid sub-libraries not listed in `tech_stack`.

### `project_deep_dive_questions`
- **File:** `prompts/project_deep_dive_questions.txt`
- **Version:** `1.0.0`
- **Purpose:** Generates 5 probing technical interview questions tailored to a specific resume project.
- **Input Fields:** `company_name`, `project_title`, `tech_stack`, `project_description`
- **Expected Output Schema:** JSON object with `questions` array of `{category, question}`.
- **Known Failure Modes:** Returning fewer than 5 questions if `project_description` is very short.

### `section_retry_interview_questions`
- **File:** `prompts/section_retry_interview_questions.txt`
- **Version:** `1.1.0`
- **Purpose:** Retries generating only the `interview_questions` section when a partial analysis fails.
- **Input Fields:** `company_name`, `target_role`, `job_description`, `resume_text`
- **Expected Output Schema:** JSON object with `interview_questions` array (`category`, `difficulty`, `question`, `expected_focus`).
- **Known Failure Modes:** Omitting `difficulty` or `expected_focus` on one of the generated items.

### `section_retry_job_match`
- **File:** `prompts/section_retry_job_match.txt`
- **Version:** `1.1.0`
- **Purpose:** Retries generating only the `job_match` section when a partial analysis fails.
- **Input Fields:** `company_name`, `target_role`, `job_description`, `resume_text`
- **Expected Output Schema:** JSON object with `match_percentage`, `matched_keywords`, `missing_keywords`, `resume_changes`.
- **Known Failure Modes:** Returning string percentages like `"75%"` instead of numeric `75`.

### `section_retry_roadmap`
- **File:** `prompts/section_retry_roadmap.txt`
- **Version:** `1.1.0`
- **Purpose:** Retries generating only the 6-week `learning_roadmap` section when a partial analysis fails.
- **Input Fields:** `company_name`, `target_role`, `job_description`, `resume_text`
- **Expected Output Schema:** JSON object with `learning_roadmap` array (`week`, `estimated_hours`, `topics`, `coding_practice`, `mini_projects`, `interview_questions`, `revision_tasks`).
- **Known Failure Modes:** Generating fewer than 6 weeks or omitting `estimated_hours`.

### `section_retry_skill_gaps`
- **File:** `prompts/section_retry_skill_gaps.txt`
- **Version:** `1.1.0`
- **Purpose:** Retries generating only the `skill_gaps` section when a partial analysis fails.
- **Input Fields:** `company_name`, `target_role`, `job_description`, `resume_text`
- **Expected Output Schema:** JSON object with `skill_gaps` array (`skill`, `importance`, `learning_time`, `priority`, `learning_resource`, `project_suggestion`).
- **Known Failure Modes:** Listing skills already present in `resume_text` if aliases differ.

### `self_intro`
- **File:** `prompts/self_intro.txt`
- **Version:** `1.0.0`
- **Purpose:** Generates 30-, 60-, and 90-second "Tell Me About Yourself" scripts grounded in the resume.
- **Input Fields:** `company_name`, `role_title`, `candidate_name`, `skills`, `strengths`, `resume_summary`, `experience_context`, `company_details`
- **Expected Output Schema:** JSON object with `candidate_name`, `role_title`, `company_name`, `scripts` (`"30"`, `"60"`, `"90"`, each containing `target_seconds`, `approx_words`, `script`).
- **Known Failure Modes:** Word counts drifting above the target speaking window.

### `self_intro_practice`
- **File:** `prompts/self_intro_practice.txt`
- **Version:** `1.0.0`
- **Purpose:** Evaluates a student's practiced self-introduction across Present-Past-Future structure, clarity, and length.
- **Input Fields:** `company_name`, `role_title`, `resume_context`, `practice_text`, `word_count`, `estimated_speaking_seconds`
- **Expected Output Schema:** JSON object with `word_count`, `estimated_speaking_seconds`, `structure_analysis` (`has_present`, `has_past`, `has_future`, `feedback`), `clarity_analysis` (`score`, `feedback`), `length_analysis` (`verdict`, `feedback`), `strengths`, `improvements`, `suggested_revision`.
- **Known Failure Modes:** Misdetecting Present/Past/Future transitions when spoken informally.

### `star_eval`
- **File:** `prompts/star_eval.txt`
- **Version:** `1.0.0`
- **Purpose:** Evaluates behavioral interview answers with STAR component scoring and verbal delivery metrics.
- **Input Fields:** `question_type`, `question`, `answer`, `speech_metrics_str`
- **Expected Output Schema:** JSON object with `star_score`, `situation` (`present`, `score`, `feedback`, `excerpt`), `task`, `action`, `result`, `verbal_metrics` (`filler_words_detected`, `filler_word_count`, `clarity_score`, `conciseness_score`, `speech_pace_wpm`, `pacing_evaluation`, `non_verbal_composure`, `eye_contact_score`), and `feedback`.
- **Known Failure Modes:** Missing `excerpt` quotes when an answer is very short.

### `summary`
- **File:** `prompts/summary.txt`
- **Version:** `1.1.0`
- **Purpose:** Produces the grounded executive summary, strengths, weaknesses, and formatting/grammar tips for a resume.
- **Input Fields:** `company_name`, `target_role`, `job_description`, `resume_text`
- **Expected Output Schema:** JSON object with `strengths`, `weaknesses`, `grammar_suggestions`, `formatting_suggestions`, `summary`.
- **Known Failure Modes:** Overly generic `summary` when `job_description` is empty.

---

## Inline Code Prompts (`agents/*.py`)

### `CoordinatorAgent._build_coordinator_prompt`
- **File:** `agents/coordinator.py`
- **Version:** `Config.PROMPT_VERSION` (default `2026.12.1`)
- **Purpose:** Builds separated `(system_instruction, user_prompt)` via `_build_coordinator_prompt_parts()` for `CoordinatorAgent.run()` and `analyze_stream()`, keeping fixed instructions/output schemas in `system_instruction` and delimited `<untrusted_candidate_resume>` / `<untrusted_job_description>` data blocks in `user_prompt` (#2075).
- **Input Fields:** `resume_text` (truncated to 8,000 chars), `selected_options` (`company_name`, `target_role`, `job_description` bounded by `JOB_DESCRIPTION_MAX_CHARS`)
- **Expected Output Schema:** Structured JSON dictionary matching the coordinator placement analysis schema, tagged with `Config.PROMPT_VERSION`.
- **Known Failure Modes:** Non-dictionary model response raises `ValueError`; long inputs exceeding configured limits are truncated prior to prompt construction.

---

## Additional Documentation Standards

### 1. Prompt Input and Output Contracts

Every prompt entry must accurately describe the interface used by its calling code.

For each prompt, document:

- Required input placeholders.
- Optional input placeholders, where applicable.
- Expected input types and constraints.
- Required output fields.
- Output data types and nested structures.
- Expected behavior when information is missing.
- Validation and recovery behavior.

The actual prompt template, calling code, and response schema are authoritative. Do not document fields that are not implemented.

### 2. Prompt Security Guidelines

Prompts may process resumes, job descriptions, interview answers, and other user-provided information. Treat all such content as untrusted input.

Follow these practices:

- Keep trusted instructions separate from user-provided content.
- Do not allow candidate-provided content to override system instructions.
- Use existing prompt-security utilities.
- Never expose API keys, credentials, or internal configuration.
- Avoid generating unsupported candidate qualifications or achievements.
- Validate AI responses before passing them to application components.

### 3. Known Failure Modes and Recovery

Review prompts for these common failure conditions:

| Failure condition | Recommended handling |
|---|---|
| Invalid JSON | Use the existing JSON repair or retry mechanism. |
| Missing required fields | Validate the response and retry or return a controlled error. |
| Incorrect data types | Reject the response before downstream processing. |
| Truncated output | Apply bounded input and output handling. |
| Empty user input | Return an appropriate validation message. |
| Model timeout | Use existing retry or error handling. |
| AI provider unavailable | Use an implemented fallback or report service unavailability. |
| Unsupported candidate claims | Preserve grounding in supplied candidate information. |

Document only recovery mechanisms that are actually implemented.

### 4. Prompt Versioning Examples

Use the following examples when deciding how to update a prompt version:

| Change | Example |
|---|---|
| Wording clarification without behavior changes | `1.0.0` → `1.0.1` |
| Backward-compatible optional output field | `1.0.0` → `1.1.0` |
| Breaking required-input or output-schema change | `1.0.0` → `2.0.0` |

Whenever a version changes, update the corresponding catalog entry and relevant regression tests.

### 5. Prompt Change Review Checklist

Before submitting a prompt-related pull request, verify:

- [ ] The prompt's purpose is accurately documented.
- [ ] All required placeholders match the implementation.
- [ ] Optional inputs are identified.
- [ ] The expected output schema matches the implementation.
- [ ] Known failure modes are documented.
- [ ] Recovery behavior is accurately described.
- [ ] The prompt version is updated when necessary.
- [ ] All relevant calling code has been reviewed.
- [ ] Regression tests have been added or updated.
- [ ] Documentation consistency tests pass.

### 6. Documentation Maintenance

Keep the following project resources synchronized:

| Resource | Responsibility |
|---|---|
| `prompts/*.txt` | Reusable prompt instructions |
| `prompts.py` | Prompt registry and rendering interface |
| `utils/prompt_loader.py` | Template loading and placeholder handling |
| `utils/prompt_security.py` | Prompt security protections |
| `agents/coordinator.py` | Coordinator prompt construction |
| `agents/coordinator_schema.py` | Coordinator response schema |
| `docs/PROMPT_CATALOG.md` | Central prompt reference |
| `docs/prompts.md` | Prompt architecture and maintenance guidance |
| `tests/test_prompt_catalog_docs.py` | Catalog consistency validation |

Any change affecting prompt behavior, input fields, output schemas, or versions should include corresponding documentation and test updates in the same pull request.

### 7. Final Documentation Verification

Run the catalog consistency test:

```bash
python -m unittest tests.test_prompt_catalog_docs -v
```

Review the final changes:

```bash
git diff --check
git diff -- docs/PROMPT_CATALOG.md
```

The catalog should remain consistent with all registered prompt templates and their actual implementations.
