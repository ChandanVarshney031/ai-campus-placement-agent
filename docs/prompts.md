# AI Prompt Reference & Safe Modification Guide

This document is the central reference for every prompt in **AI Campus Placement Agent**. All reusable AI prompt templates live as versioned `.txt` files under [`prompts/`](../prompts/), are parsed and validated by [`utils/prompt_loader.py`](../utils/prompt_loader.py), and are rendered through the central security-hardened facade in [`prompts.py`](../prompts.py).

For version history and contributor checklists, see also [`docs/PROMPT_CATALOG.md`](PROMPT_CATALOG.md), [`docs/PROMPT_EVALUATION.md`](PROMPT_EVALUATION.md), and [`CONTRIBUTING.md`](../CONTRIBUTING.md).

---

## Prompt Architecture & Source Files

| Component | Source File | Responsibility |
| :--- | :--- | :--- |
| **Prompt Facade & Security Wrapper** | [`prompts.py`](../prompts.py) | Maps template constants (`_TEMPLATE_ATTR_MAP`), tracks `PROMPT_VERSIONS` and `PROMPT_REGISTRY_VERSION`, wraps untrusted user inputs (`USER_DATA_PLACEHOLDER_TYPES`), and enforces data-vs-instructions system rules via `render_prompt()`. |
| **Versioned Loader & Validator** | [`utils/prompt_loader.py`](../utils/prompt_loader.py) | Parses `# Prompt-Name:`, `# Version:`, `# Required-Placeholders:`, and `# Key-Instructions:` headers plus `=== SYSTEM ===` / `=== USER ===` blocks; caches loaded templates and raises `MissingPromptPlaceholderError` if inputs are omitted or `None`. |
| **Prompt Injection Defense** | [`utils/prompt_security.py`](../utils/prompt_security.py) | Implements `wrap_user_data_blocks()`, `build_secure_system_instruction()`, delimiter-escape sanitization (`TAG_RESUME`, `TAG_JOB_DESC`, `TAG_USER_INPUT`), and zero-width/injection checks. |
| **Prompt Templates Directory** | [`prompts/`](../prompts/) | Holds all 24 `.txt` prompt templates (`prompts/*.txt`). |
| **Coordinator Inline Builder & Schemas** | [`agents/coordinator.py`](../agents/coordinator.py), [`agents/coordinator_schema.py`](../agents/coordinator_schema.py) | Builds cached multi-agent analysis requests (`CoordinatorAgent._build_coordinator_prompt`) and validates/recovers per-section dashboard JSON outputs. |
| **Offline Prompt Evaluation Runner** | [`utils/prompt_eval_runner.py`](../utils/prompt_eval_runner.py) | Validates `PROMPT_SPECS` required placeholders and top-level keys against fictional fixtures in [`tests/fixtures/prompt_eval_resumes.json`](../tests/fixtures/prompt_eval_resumes.json). |

---

## How to Change a Prompt Safely

1. **Edit the `.txt` template rather than hardcoding prompt strings in Python.**
   Locate the template in [`prompts/`](../prompts/) and inspect its callers (linked under each prompt entry below) so your edits respect truncation limits, PII redaction, and schema validation.
2. **Preserve the template header & security boundaries:**
   - Keep `# Prompt-Name:`, `# Version:`, `# Required-Placeholders:`, and `# Key-Instructions:` intact at the top of `prompts/<name>.txt`.
   - Maintain the `=== SYSTEM ===` and `=== USER ===` sections.
   - Keep untrusted user inputs (`resume_text`, `job_description`, `candidate_answer`, `answer`, `original_bullet`, `experience`, `about`, `project_description`, `practice_text`, `contribution_text`, `candidate_code` defined in `USER_DATA_PLACEHOLDER_TYPES` in [`prompts.py`](../prompts.py)) as separate named placeholders so `prompts.render_prompt()` automatically wraps them in `<untrusted_*>` delimiters and appends the system data-only instruction.
   - Escape literal JSON curly braces as `{{` and `}}` inside templates because Python's `str.format()` is used during rendering.
3. **Bump semantic versions when changing prompt behavior or schema:**
   - Update `# Version: X.Y.Z` in `prompts/<name>.txt` (`PATCH` for wording clarifications, `MINOR` for new optional keys or coaching guidance, `MAJOR` for breaking JSON keys, types, or required placeholders).
   - Keep `PROMPT_VERSIONS` in [`prompts.py`](../prompts.py) and `PROMPT_SPECS` in [`utils/prompt_eval_runner.py`](../utils/prompt_eval_runner.py) in sync whenever placeholders or required output keys change.
4. **Sync documentation:**
   - Update the prompt's **Purpose**, **Input Variables**, **Output Format**, **Known Limitations**, and source links in this file (`docs/prompts.md`) and [`docs/PROMPT_CATALOG.md`](PROMPT_CATALOG.md).
5. **Validate output schemas and injection resilience before opening a PR.**
   Run the prompt test suites listed below. Never commit real resumes, API keys, or PII into prompt templates, fixtures, or docs.

---

## Which Tests to Run

Run the documentation, template, security, and evaluation suites from the repository root (`ai-campus-placement-agent/`):

### 1. Documentation & Template Verification (`unittest` — works with stdlib Python)

```bash
python3 -m unittest tests.test_prompts_docs_1995 tests.test_prompt_catalog_docs -v
```

- [`tests/test_prompts_docs_1995.py`](../tests/test_prompts_docs_1995.py): Verifies every `prompts/*.txt` template is documented in `docs/prompts.md` with its purpose, input variables, output format, known limitations, valid source links, safe-change instructions, and link from `CONTRIBUTING.md`.
- [`tests/test_prompt_catalog_docs.py`](../tests/test_prompt_catalog_docs.py): Verifies [`docs/PROMPT_CATALOG.md`](PROMPT_CATALOG.md) parity with `prompts/*.txt` versions and placeholders.

### 2. Full Prompt Template, Evaluation & Injection Suites (`pytest` — full dev environment)

```bash
pytest tests/test_prompt_templates.py tests/test_prompt_evaluation.py tests/test_prompt_injection_defense.py tests/test_prompt_injection_hardening.py tests/test_prompt_injection_protection.py tests/test_resume_prompt_guard.py tests/test_ai_model_prompt_version.py -v
```

- [`tests/test_prompt_templates.py`](../tests/test_prompt_templates.py): Loads and renders every `prompts/*.txt` template with sample inputs, verifies `# Version:` / placeholder parsing, checks fail-fast `MissingPromptPlaceholderError`, and ensures `prompts.*` attributes remain functional.
- [`tests/test_prompt_evaluation.py`](../tests/test_prompt_evaluation.py): Runs offline `FakePromptProvider` evaluation across fictional resume fixtures (`PROMPT_EVAL_LIVE=0` default, no `GEMINI_API_KEY` needed).
- [`tests/test_prompt_injection_defense.py`](../tests/test_prompt_injection_defense.py), [`tests/test_prompt_injection_hardening.py`](../tests/test_prompt_injection_hardening.py), [`tests/test_prompt_injection_protection.py`](../tests/test_prompt_injection_protection.py), and [`tests/test_resume_prompt_guard.py`](../tests/test_resume_prompt_guard.py): Verify data-delimiter wrapping, injection string resistance, and score invariance.
- [`tests/test_ai_model_prompt_version.py`](../tests/test_ai_model_prompt_version.py): Verifies model/prompt version provenance metadata recording and API key redaction.

---

## Prompt Catalog (`prompts/*.txt`)

### `analysis`
- **Source Template:** [`prompts/analysis.txt`](../prompts/analysis.txt) (`Version: 1.1.0`)
- **Primary Callers:** [`agents/coordinator.py`](../agents/coordinator.py), [`prompts.py`](../prompts.py) (`ANALYSIS_SYSTEM_INSTRUCTION`, `ANALYSIS_USER_PROMPT_TEMPLATE`)
- **Purpose:** Performs full resume analysis against an optional Job Description (JD) and target company hiring details to generate ATS review feedback, job match results, skill gaps, interview questions, and a 6-week learning roadmap. All fixed rules and output JSON schema live in `=== SYSTEM ===`, while `=== USER ===` contains only company metadata and delimited `job_description` / `resume_text` blocks (#2075).
- **Input Variables:** `company_name`, `company_details`, `job_description`, `resume_text` *(user-data wrapped: `resume_text`, `job_description`)*
- **Output Format:** Single JSON object containing top-level blocks:
  - `resume_analysis`: `ats_score`, `summary`, `strengths`, `weaknesses`, `grammar_suggestions`, `formatting_suggestions`, `project_feedback`, `experience_feedback`, `missing_skills`, `overall_recommendation`
  - `job_match`: `match_percentage`, `matched_skills`, `missing_skills`, `required_certifications`, `recommended_improvements`, `top_5_resume_changes`
  - `skill_gap`: prioritized skill gap list (`skill`, `importance`, `learning_time`, `priority`, `learning_resource`, `project_suggestion`)
  - `interview_questions` & `learning_roadmap` (6-week structure)
- **Known Limitations:** Large resumes or JDs can cause output token truncation or malformed JSON (automatically retried via [`analysis_json_retry`](#analysis_json_retry)); sections failing schema validation in [`agents/coordinator_schema.py`](../agents/coordinator_schema.py) degrade independently or use rule-based fallbacks when AI is unavailable. Inputs are truncated before rendering (`resume_text` / `job_description`) by the coordinator.

### `analysis_json_retry`
- **Source Template:** [`prompts/analysis_json_retry.txt`](../prompts/analysis_json_retry.txt) (`Version: 1.1.0`)
- **Primary Callers:** [`agents/coordinator.py`](../agents/coordinator.py), [`prompts.py`](../prompts.py)
- **Purpose:** Re-prompts the model with the previously delimited user data and strict JSON formatting reminders in `=== SYSTEM ===` when [`analysis`](#analysis) returns malformed, truncated, or non-JSON text.
- **Input Variables:** `original_prompt`
- **Output Format:** Single valid JSON object matching the [`analysis`](#analysis) schema, without markdown fences, explanations, or trailing commas.
- **Known Limitations:** If the underlying prompt already hit the model's context or output token limit, repeating `original_prompt` may still truncate or require section-level retries (`section_retry_*`).

### `bullet_optimizer`
- **Source Template:** [`prompts/bullet_optimizer.txt`](../prompts/bullet_optimizer.txt) (`Version: 1.0.0`)
- **Primary Callers:** [`agents/bullet_agent.py`](../agents/bullet_agent.py), [`prompts.py`](../prompts.py) (`BULLET_OPTIMIZER_SYSTEM_INSTRUCTION`, `BULLET_OPTIMIZER_USER_PROMPT_TEMPLATE`)
- **Purpose:** Rewrites a single resume bullet point into three tailored variations (`metric`, `technical`, and `leadership` flavors) without inventing ungrounded metrics.
- **Input Variables:** `original_bullet`, `company_name`, `role_target`, `context` *(user-data wrapped: `original_bullet`)*
- **Output Format:** JSON object with `rewrites` array; each object contains `flavor_id`, `rewritten_bullet`, `impact_score_boost`, and `explanation`.
- **Known Limitations:** When `original_bullet` lacks numbers or impact data, the model must substitute placeholder tokens (such as `[X%]`) rather than fabricating numbers, requiring user editing before pasting into a resume.

### `bullet_rewrite`
- **Source Template:** [`prompts/bullet_rewrite.txt`](../prompts/bullet_rewrite.txt) (`Version: 1.0.0`)
- **Primary Callers:** [`utils/bullet_rewriter.py`](../utils/bullet_rewriter.py), [`prompts.py`](../prompts.py) (`BULLET_REWRITE_SYSTEM_INSTRUCTION`, `BULLET_REWRITE_USER_PROMPT_TEMPLATE`)
- **Purpose:** Batch-rewrites weak, passive, or unquantified resume bullets into high-impact Action + Technology + Task + Measurable Result statements using the XYZ formula.
- **Input Variables:** `target_role`, `company_name`, `bullets_json`
- **Output Format:** JSON object with `rewrites` array; each entry contains `original_bullet`, `action_verb`, `technology_used`, `task`, `measurable_result`, and `suggested_rewrite`.
- **Known Limitations:** May return fewer items than `bullets_json` on large batches or substitute `[add metric]` / `[add tool]` placeholders when source bullets omit tools or outcomes; caller performs grounding checks against hallucinated skills.

### `coding_eval`
- **Source Template:** [`prompts/coding_eval.txt`](../prompts/coding_eval.txt) (`Version: 1.0.0`)
- **Primary Callers:** [`agents/coding_agent.py`](../agents/coding_agent.py), [`prompts.py`](../prompts.py) (`CODING_EVAL_SYSTEM_INSTRUCTION`, `CODING_EVAL_PROMPT_TEMPLATE`)
- **Purpose:** Evaluates candidate source code against a DSA coding challenge and test cases, analyzing simulated pass/fail outcomes, code quality, and time/space complexity.
- **Input Variables:** `problem_title`, `problem_description`, `constraints`, `test_cases`, `language`, `candidate_code` *(user-data wrapped: `candidate_code`)*
- **Output Format:** JSON object with `correctness_score`, `code_quality_score`, `all_passed`, `test_case_results` (`id`, `input`, `expected`, `actual`, `passed`, `explanation`), `time_complexity`, `time_complexity_explanation`, `space_complexity`, `space_complexity_explanation`, `optimization_suggestions`, and `feedback`.
- **Known Limitations:** Evaluation uses LLM reasoning rather than sandboxed code execution, so complex recursion depths, subtle floating-point precision issues, or language-specific runtime limits can be misestimated.

### `coding_problem`
- **Source Template:** [`prompts/coding_problem.txt`](../prompts/coding_problem.txt) (`Version: 1.0.0`)
- **Primary Callers:** [`agents/coding_agent.py`](../agents/coding_agent.py), [`prompts.py`](../prompts.py) (`CODING_PROBLEM_SYSTEM_INSTRUCTION`, `CODING_PROBLEM_PROMPT_TEMPLATE`)
- **Purpose:** Generates a campus-placement Data Structures and Algorithms (DSA) problem tailored to a target company, difficulty, and topic, complete with starter code and test cases.
- **Input Variables:** `company_name`, `difficulty`, `category`
- **Output Format:** JSON object with `title`, `difficulty`, `category`, `company`, `description`, `input_format`, `output_format`, `constraints`, `examples` (`input`, `output`, `explanation`), `starter_code` (`python`, `cpp`, `java`), and `test_cases` (`id`, `input`, `expected`).
- **Known Limitations:** Generated problems may occasionally omit one language key in `starter_code` or use inconsistent string formatting in `examples` vs `test_cases`.

### `cover_letter`
- **Source Template:** [`prompts/cover_letter.txt`](../prompts/cover_letter.txt) (`Version: 1.1.0`)
- **Primary Callers:** [`agents/outreach_agent.py`](../agents/outreach_agent.py), [`prompts.py`](../prompts.py) (`COVER_LETTER_SYSTEM_INSTRUCTION`, `COVER_LETTER_USER_PROMPT_TEMPLATE`)
- **Purpose:** Drafts a tailored 3–4 paragraph cover letter grounded strictly in facts, skills, and projects explicitly present in the candidate's resume.
- **Input Variables:** `resume_text`, `job_description`, `company_name`, `role_title`, `tone` *(user-data wrapped: `resume_text`, `job_description`)*
- **Output Format:** JSON object with `cover_letter`, `matched_skills`, `paragraph_count`, `word_count`, `tone`, and `company_name`.
- **Known Limitations:** Caller slices `resume_text` (e.g., first 4,000 characters), so details near the end of very long CVs may be missed; model self-reported `word_count` / `paragraph_count` should be treated as approximate unless verified by caller code.

### `follow_up_note`
- **Source Template:** [`prompts/follow_up_note.txt`](../prompts/follow_up_note.txt) (`Version: 1.0.0`)
- **Primary Callers:** [`agents/follow_up_note_agent.py`](../agents/follow_up_note_agent.py), [`prompts.py`](../prompts.py) (`FOLLOW_UP_NOTE_SYSTEM_INSTRUCTION`, `FOLLOW_UP_NOTE_USER_PROMPT_TEMPLATE`)
- **Purpose:** Drafts a concise (<150 words) post-interview thank-you, one-week follow-up, or offer-acknowledgement email draft for the student to review before sending.
- **Input Variables:** `company_name`, `role_title`, `note_type`, `note_type_label`, `interview_detail`, `detail_instruction`
- **Output Format:** JSON object with `subject` (professional email subject line) and `body` (email body ending with `[Your Name]` placeholder, under 150 words).
- **Known Limitations:** Produces generic messaging when `interview_detail` is omitted; `note_type` must be one of the supported modes (`thank_you`, `follow_up`, `offer_acknowledgement`) handled in `follow_up_note_agent.py`.

### `gd_evaluation`
- **Source Template:** [`prompts/gd_evaluation.txt`](../prompts/gd_evaluation.txt) (`Version: 1.0.0`)
- **Primary Callers:** [`utils/group_discussion_service.py`](../utils/group_discussion_service.py), [`prompts.py`](../prompts.py) (`GD_EVALUATION_SYSTEM_INSTRUCTION`, `GD_EVALUATION_USER_PROMPT_TEMPLATE`)
- **Purpose:** Evaluates a student's campus Group Discussion (GD) opening or rebuttal contribution across content, structure, balance, and clarity.
- **Input Variables:** `category`, `topic_title`, `topic_description`, `contribution_type`, `word_count`, `contribution_text` *(user-data wrapped: `contribution_text`)*
- **Output Format:** JSON object with `overall_score`, `scores` (`content`, `structure`, `balance`, `clarity`), `criteria_feedback`, `strengths`, `improvements`, `stronger_opening`, `missed_counterpoint`, and `summary_verdict`.
- **Known Limitations:** Short opening remarks with low `word_count` can be underscored on `balance` if multiple viewpoints were not yet raised in a brief first turn.

### `hr_answer_review`
- **Source Template:** [`prompts/hr_answer_review.txt`](../prompts/hr_answer_review.txt) (`Version: 1.1.0`)
- **Primary Callers:** [`utils/hr_answer_bank_service.py`](../utils/hr_answer_bank_service.py), [`prompts.py`](../prompts.py) (`HR_ANSWER_REVIEW_SYSTEM_INSTRUCTION`, `HR_ANSWER_REVIEW_USER_PROMPT_TEMPLATE`)
- **Purpose:** Reviews a student's prepared HR interview answer for clarity, pacing/length, clichés or red flags, and actionable coaching suggestions without rewriting the full answer.
- **Input Variables:** `candidate_submission_json`
- **Output Format:** JSON object with `clarity_score`, `clarity_feedback`, `length_assessment`, `length_feedback`, `red_flags_detected`, `strengths`, and `suggestions`.
- **Known Limitations:** Very short draft submissions can produce sparse `strengths` lists; passing unstructured JSON in `candidate_submission_json` reduces pacing diagnostics.

### `interview_eval`
- **Source Template:** [`prompts/interview_eval.txt`](../prompts/interview_eval.txt) (`Version: 1.0.0`)
- **Primary Callers:** [`agents/interview_agent.py`](../agents/interview_agent.py), [`prompts.py`](../prompts.py) (`INTERVIEW_EVAL_SYSTEM_INSTRUCTION`, `INTERVIEW_EVAL_USER_PROMPT_TEMPLATE`)
- **Purpose:** Evaluates a candidate's mock interview answer across technical accuracy, communication, verbal clarity, filler words, and STAR adherence.
- **Input Variables:** `question_type`, `question`, `candidate_answer` *(user-data wrapped: `candidate_answer`)*
- **Output Format:** JSON object with `confidence_score`, `communication_score`, `technical_accuracy`, `verbal_clarity_score`, `filler_words_detected`, `filler_word_count`, `clarity`, `structure`, `relevance`, `tip`, `star_analysis` (`situation`, `task`, `action`, `result`, `tip` — optional/`null` for technical questions), `star_method_analysis` (`used_star`, `feedback`), `suggestions`, and `feedback`.
- **Known Limitations:** Behavioral vs technical classification relies on `question_type`; caller (`InterviewAgent`) also validates/clamps out-of-range scores if the model emits values outside `[0, 100]` or malformed STAR blocks.

### `linkedin_assets`
- **Source Template:** [`prompts/linkedin_assets.txt`](../prompts/linkedin_assets.txt) (`Version: 1.0.0`)
- **Primary Callers:** [`agents/linkedin_agent.py`](../agents/linkedin_agent.py), [`prompts.py`](../prompts.py) (`LINKEDIN_ASSETS_SYSTEM_INSTRUCTION`, `LINKEDIN_ASSETS_USER_PROMPT_TEMPLATE`)
- **Purpose:** Converts a candidate's resume into tailored LinkedIn headline options, an About summary, and recruiter search keywords for a target role.
- **Input Variables:** `target_role`, `resume_text` *(user-data wrapped: `resume_text`)*
- **Output Format:** JSON object with `headline_options` (array of `{headline, type, description}`), `about_section`, and `recruiter_keywords`.
- **Known Limitations:** Generated headlines may exceed LinkedIn's 220-character headline limit unless trimmed or checked by the caller.

### `linkedin_recommendations`
- **Source Template:** [`prompts/linkedin_recommendations.txt`](../prompts/linkedin_recommendations.txt) (`Version: 1.0.0`)
- **Primary Callers:** [`agents/linkedin_agent.py`](../agents/linkedin_agent.py), [`prompts.py`](../prompts.py) (`LINKEDIN_SYSTEM_INSTRUCTION`, `LINKEDIN_USER_PROMPT_TEMPLATE`)
- **Purpose:** Generates targeted LinkedIn headline rewrites and actionable profile improvement suggestions from existing profile sections.
- **Input Variables:** `target_role`, `headline`, `about`, `experience`, `skills` *(user-data wrapped: `about`, `experience`)*
- **Output Format:** JSON object with `headline_rewrites` (array of strings) and `suggestions` (array of strings).
- **Known Limitations:** Suggestions become generic if `about` or `experience` inputs are nearly empty.

### `outreach`
- **Source Template:** [`prompts/outreach.txt`](../prompts/outreach.txt) (`Version: 1.0.0`)
- **Primary Callers:** [`agents/outreach_agent.py`](../agents/outreach_agent.py), [`prompts.py`](../prompts.py) (`OUTREACH_SYSTEM_INSTRUCTION`, `OUTREACH_USER_PROMPT_TEMPLATE`)
- **Purpose:** Generates a coordinated outreach package containing a cover letter, LinkedIn InMail, cold email, subject line options, and key highlights tailored to a company and JD.
- **Input Variables:** `company_name`, `role_title`, `tone`, `company_details`, `job_description`, `matched_skills`, `strengths`, `resume_summary`, `ats_score`, `experience_context` *(user-data wrapped: `job_description`)*
- **Output Format:** JSON object with `tone`, `role_title`, `company_name`, `cover_letter`, `linkedin_inmail`, `cold_email`, `subject_lines`, and `key_highlights`.
- **Known Limitations:** Large combined payload of multi-channel drafts can approach length constraints and cause `linkedin_inmail` to exceed LinkedIn's 300-word conciseness norm.

### `project_deep_dive_eval`
- **Source Template:** [`prompts/project_deep_dive_eval.txt`](../prompts/project_deep_dive_eval.txt) (`Version: 1.0.0`)
- **Primary Callers:** [`agents/project_deep_dive_agent.py`](../agents/project_deep_dive_agent.py), [`prompts.py`](../prompts.py) (`PROJECT_DEEP_DIVE_EVAL_SYSTEM_INSTRUCTION`, `PROJECT_DEEP_DIVE_EVAL_USER_PROMPT_TEMPLATE`)
- **Purpose:** Evaluates a student's oral/written technical defense answer about a resume project on clarity, technical depth, and consistency with the listed tech stack.
- **Input Variables:** `project_title`, `tech_stack`, `project_description`, `question`, `candidate_answer` *(user-data wrapped: `project_description`, `candidate_answer`)*
- **Output Format:** JSON object with `clarity_score`, `depth_score`, `consistency_score`, `overall_score`, `is_consistent`, `tip`, `feedback`, `clarity_feedback`, `depth_feedback`, and `consistency_feedback`.
- **Known Limitations:** Can conservatively flag `is_consistent` as `false` when a candidate mentions valid supporting sub-libraries or transitive tools that were omitted from `tech_stack`.

### `project_deep_dive_questions`
- **Source Template:** [`prompts/project_deep_dive_questions.txt`](../prompts/project_deep_dive_questions.txt) (`Version: 1.0.0`)
- **Primary Callers:** [`agents/project_deep_dive_agent.py`](../agents/project_deep_dive_agent.py), [`prompts.py`](../prompts.py) (`PROJECT_DEEP_DIVE_QUESTIONS_SYSTEM_INSTRUCTION`, `PROJECT_DEEP_DIVE_QUESTIONS_USER_PROMPT_TEMPLATE`)
- **Purpose:** Generates 5 probing technical interview questions tailored to a specific resume project's architecture, trade-offs, and debugging scenarios.
- **Input Variables:** `company_name`, `project_title`, `tech_stack`, `project_description` *(user-data wrapped: `project_description`)*
- **Output Format:** JSON object with `questions` array containing `{category, question}` items (covering areas such as `design_choices`).
- **Known Limitations:** Very terse `project_description` inputs can result in fewer than 5 questions or broader questions tied mainly to the named frameworks in `tech_stack`.

### `section_retry_interview_questions`
- **Source Template:** [`prompts/section_retry_interview_questions.txt`](../prompts/section_retry_interview_questions.txt) (`Version: 1.1.0`)
- **Primary Callers:** [`utils/section_retry.py`](../utils/section_retry.py), [`prompts.py`](../prompts.py) (`SECTION_RETRY_INTERVIEW_QUESTIONS_SYSTEM_INSTRUCTION`, `SECTION_RETRY_INTERVIEW_QUESTIONS_USER_PROMPT_TEMPLATE`)
- **Purpose:** Re-generates only the `interview_questions` dashboard block when a partial analysis fails validation or needs section-level recovery.
- **Input Variables:** `company_name`, `target_role`, `job_description`, `resume_text` *(user-data wrapped: `job_description`, `resume_text`)*
- **Output Format:** JSON object with `interview_questions` array; each object specifies `category` (`Technical | Behavioral | HR`), `difficulty` (`Easy | Medium | Hard`), `question`, and `expected_focus`.
- **Known Limitations:** PII is redacted and inputs truncated (`job_description` to 4,000 chars, `resume_text` to 8,000 chars) by [`utils/section_retry.py`](../utils/section_retry.py); model output may occasionally omit `expected_focus`.

### `section_retry_job_match`
- **Source Template:** [`prompts/section_retry_job_match.txt`](../prompts/section_retry_job_match.txt) (`Version: 1.1.0`)
- **Primary Callers:** [`utils/section_retry.py`](../utils/section_retry.py), [`prompts.py`](../prompts.py) (`SECTION_RETRY_JOB_MATCH_SYSTEM_INSTRUCTION`, `SECTION_RETRY_JOB_MATCH_USER_PROMPT_TEMPLATE`)
- **Purpose:** Re-generates only the `job_match` dashboard block when the main analysis omits or corrupts job-matching fields.
- **Input Variables:** `company_name`, `target_role`, `job_description`, `resume_text` *(user-data wrapped: `job_description`, `resume_text`)*
- **Output Format:** JSON object with `match_percentage` (numeric), `matched_keywords`, `missing_keywords`, and `resume_changes`.
- **Known Limitations:** Requires JD context for accurate `match_percentage`; the model can occasionally format `match_percentage` as a percentage string if coerced improperly before schema parsing.

### `section_retry_roadmap`
- **Source Template:** [`prompts/section_retry_roadmap.txt`](../prompts/section_retry_roadmap.txt) (`Version: 1.1.0`)
- **Primary Callers:** [`utils/section_retry.py`](../utils/section_retry.py), [`prompts.py`](../prompts.py) (`SECTION_RETRY_ROADMAP_SYSTEM_INSTRUCTION`, `SECTION_RETRY_ROADMAP_USER_PROMPT_TEMPLATE`)
- **Purpose:** Re-generates only the structured 6-week `learning_roadmap` dashboard block when partial recovery is triggered.
- **Input Variables:** `company_name`, `target_role`, `job_description`, `resume_text` *(user-data wrapped: `job_description`, `resume_text`)*
- **Output Format:** JSON object with `learning_roadmap` array of 6 weekly objects, each containing `week`, `estimated_hours`, `topics`, `coding_practice`, `mini_projects`, `interview_questions`, and `revision_tasks`.
- **Known Limitations:** Can sometimes emit fewer than 6 weeks or omit `estimated_hours` when output tokens are constrained.

### `section_retry_skill_gaps`
- **Source Template:** [`prompts/section_retry_skill_gaps.txt`](../prompts/section_retry_skill_gaps.txt) (`Version: 1.1.0`)
- **Primary Callers:** [`utils/section_retry.py`](../utils/section_retry.py), [`prompts.py`](../prompts.py) (`SECTION_RETRY_SKILL_GAPS_SYSTEM_INSTRUCTION`, `SECTION_RETRY_SKILL_GAPS_USER_PROMPT_TEMPLATE`)
- **Purpose:** Re-generates only the prioritized `skill_gaps` remediation section when that block fails in the full analysis run.
- **Input Variables:** `company_name`, `target_role`, `job_description`, `resume_text` *(user-data wrapped: `job_description`, `resume_text`)*
- **Output Format:** JSON object with `skill_gaps` array of objects containing `skill`, `importance`, `learning_time`, `priority`, `learning_resource`, and `project_suggestion`.
- **Known Limitations:** May flag skills already present in the resume under alternative abbreviations (e.g., `JS` vs `JavaScript`) because prompt retry runs without the full skill-synonym post-processor unless reconciled downstream.

### `self_intro`
- **Source Template:** [`prompts/self_intro.txt`](../prompts/self_intro.txt) (`Version: 1.0.0`)
- **Primary Callers:** [`agents/self_introduction_agent.py`](../agents/self_introduction_agent.py), [`prompts.py`](../prompts.py) (`SELF_INTRO_SYSTEM_INSTRUCTION`, `SELF_INTRO_USER_PROMPT_TEMPLATE`)
- **Purpose:** Generates 30-, 60-, and 90-second "Tell Me About Yourself" elevator pitch scripts structured as Present → Past → Future and grounded solely in verified resume facts.
- **Input Variables:** `company_name`, `role_title`, `candidate_name`, `skills`, `strengths`, `resume_summary`, `experience_context`, `company_details`
- **Output Format:** JSON object with `candidate_name`, `role_title`, `company_name`, and `scripts` (`"30"`, `"60"`, `"90"`, each containing `target_seconds`, `approx_words`, and `script`).
- **Known Limitations:** Generated script lengths may drift slightly above target speaking word budgets (~75 / ~145 / ~210 words) when `experience_context` lists many projects.

### `self_intro_practice`
- **Source Template:** [`prompts/self_intro_practice.txt`](../prompts/self_intro_practice.txt) (`Version: 1.0.0`)
- **Primary Callers:** [`agents/self_introduction_agent.py`](../agents/self_introduction_agent.py), [`prompts.py`](../prompts.py) (`SELF_INTRO_PRACTICE_SYSTEM_INSTRUCTION`, `SELF_INTRO_PRACTICE_USER_PROMPT_TEMPLATE`)
- **Purpose:** Evaluates a student's practiced "Tell me about yourself" transcript on Present-Past-Future structure, clarity, pacing, strengths, improvements, and a polished revision.
- **Input Variables:** `company_name`, `role_title`, `resume_context`, `practice_text`, `word_count`, `estimated_speaking_seconds` *(user-data wrapped: `practice_text`)*
- **Output Format:** JSON object with `word_count`, `estimated_speaking_seconds`, `structure_analysis` (`has_present`, `has_past`, `has_future`, `feedback`), `clarity_analysis` (`score`, `feedback`), `length_analysis` (`verdict`, `feedback`), `strengths`, `improvements`, and `suggested_revision`.
- **Known Limitations:** Informal spoken transitions without clear tense cues can cause misdetection of `has_present` / `has_past` / `has_future`.

### `star_eval`
- **Source Template:** [`prompts/star_eval.txt`](../prompts/star_eval.txt) (`Version: 1.0.0`)
- **Primary Callers:** [`agents/star_agent.py`](../agents/star_agent.py), [`prompts.py`](../prompts.py) (`STAR_SYSTEM_INSTRUCTION`, `STAR_USER_PROMPT_TEMPLATE`)
- **Purpose:** Evaluates behavioral and HR interview answers using the STAR (Situation, Task, Action, Result) framework alongside optional speech/delivery telemetry.
- **Input Variables:** `question_type`, `question`, `answer`, `speech_metrics_str` *(user-data wrapped: `answer`)*
- **Output Format:** JSON object with `star_score`, per-component blocks `situation`, `task`, `action`, and `result` (`present`, `score`, `feedback`, `excerpt`), `verbal_metrics` (`filler_words_detected`, `filler_word_count`, `clarity_score`, `conciseness_score`, `speech_pace_wpm`, `pacing_evaluation`, `non_verbal_composure`, `eye_contact_score`), and `feedback`.
- **Known Limitations:** Short answers may yield empty or paraphrased `excerpt` quotes; speech/visual telemetry fields rely on browser-supplied `speech_metrics_str` and are inferred cautiously when telemetry is absent.

### `summary`
- **Source Template:** [`prompts/summary.txt`](../prompts/summary.txt) (`Version: 1.1.0`)
- **Primary Callers:** [`utils/section_retry.py`](../utils/section_retry.py), [`prompts.py`](../prompts.py) (`SUMMARY_SYSTEM_INSTRUCTION`, `SUMMARY_USER_PROMPT_TEMPLATE`)
- **Purpose:** Generates the grounded executive summary, strengths, weaknesses, grammar suggestions, and formatting suggestions for a resume (used for `resume_analysis` section recovery).
- **Input Variables:** `company_name`, `target_role`, `job_description`, `resume_text` *(user-data wrapped: `job_description`, `resume_text`)*
- **Output Format:** JSON object with `strengths`, `weaknesses`, `grammar_suggestions`, `formatting_suggestions`, and `summary`.
- **Known Limitations:** Feedback in `summary` becomes less targeted when `job_description` is empty or `"Not provided"`.

---

## Inline & Specialized Code Prompts

- **`CoordinatorAgent._build_coordinator_prompt` / `_build_coordinator_prompt_parts`** ([`agents/coordinator.py`](../agents/coordinator.py))
  - **Purpose:** Builds separated `(system_instruction, user_prompt)` via `_build_coordinator_prompt_parts()` for cached/versioned Gemini analysis runs, keeping fixed rules/schemas in `system_instruction` and delimited resume/JD blocks in `user_prompt` (#2075).
  - **Input Variables:** `resume_text` (truncated to 8,000 chars), `selected_options` (`company_name`, `target_role`, `job_description` bounded by `JOB_DESCRIPTION_MAX_CHARS`).
  - **Output Format:** Structured JSON matching the coordinator placement schema (`agents/coordinator_schema.py`), stamped with `prompt_version`.
  - **Known Limitations:** Non-dictionary model responses raise `ValueError`; long inputs past configured limits are truncated prior to prompt assembly.


---

# Prompt Documentation Standards

This section establishes a consistent standard for maintaining prompt templates, their inputs, outputs, versions, and evaluation behavior.

For the complete prompt-by-prompt reference, see the [AI Prompt Catalog](PROMPT_CATALOG.md).

## 1. Prompt Documentation Requirements

Every prompt used by the application must have a corresponding entry in `docs/PROMPT_CATALOG.md`.

Each entry should contain:

| Field | Description |
|---|---|
| Prompt name | Unique registered prompt identifier |
| Source file | Path to the prompt template or implementation |
| Version | Current prompt version |
| Purpose | Feature or task supported by the prompt |
| Required inputs | Placeholders that must be supplied |
| Optional inputs | Values that may be omitted |
| Output format | JSON, plain text, or another documented format |
| Output schema | Expected keys, types, and nested structures |
| Failure modes | Known cases where output may be invalid |
| Recovery behavior | Retry, validation, or fallback strategy |
| Related tests | Tests that protect the prompt contract |

Documentation must describe the actual implementation. Do not document hypothetical fields or output properties that are not supported by the prompt or its consumer.

## 2. Input Placeholder Standards

Prompt placeholders are part of the interface between application code and prompt templates.

When creating or modifying a placeholder:

1. Use a descriptive and consistent name.
2. Document whether the value is required or optional.
3. Ensure the calling code supplies the expected value.
4. Handle missing or empty values explicitly.
5. Avoid inserting untrusted user content into trusted system instructions.
6. Update the prompt catalog and tests when the interface changes.

Example:

```text
# version: 1.0.0

Analyze the candidate information below.

Candidate resume:
{resume_text}

Target role:
{target_role}
```

The example is illustrative. Actual placeholder names must match the relevant template and calling code.

## 3. Output Schema Standards

Prompts that return structured JSON should describe their expected output contract.

A documented schema should identify:

- Required top-level properties.
- Data types for each property.
- Required nested properties.
- Array item structures.
- Permitted optional properties.
- Numeric ranges where applicable.
- Expected behavior when information is unavailable.

Example of a generic response contract:

```json
{
  "score": 0,
  "summary": "Evaluation summary",
  "strengths": [],
  "improvements": []
}
```

This example is illustrative and must not be treated as the schema for every prompt.

The application should validate structured responses before using them in downstream processing.

## 4. Prompt Versioning Policy

All reusable prompt templates should maintain an explicit version.

Use semantic versioning:

| Change | Version update | Example |
|---|---|---|
| Wording clarification | PATCH | 1.0.0 → 1.0.1 |
| New optional output field | MINOR | 1.0.0 → 1.1.0 |
| Breaking input or output change | MAJOR | 1.0.0 → 2.0.0 |

A version update must be accompanied by:

- Updated prompt documentation.
- Updated catalog entry.
- Updated regression tests.
- Updated calling code when required.
- Compatibility review for downstream consumers.

Do not change a prompt's output contract without reviewing all consumers of that output.

## 5. Prompt Security Guidelines

Prompt templates may process resumes, job descriptions, candidate answers, and other user-provided information.

Treat these values as untrusted input.

Follow these rules:

- Keep trusted instructions separate from candidate-provided content.
- Do not allow user-provided text to override system-level instructions.
- Use the project's existing prompt-security utilities.
- Avoid exposing secrets, API keys, or internal configuration in generated output.
- Do not encourage fabrication of candidate qualifications or achievements.
- Preserve the original meaning of candidate information when generating career documents.
- Validate AI-generated output before displaying or storing it.

For security-related changes, review the existing prompt-security implementation and its associated tests.

## 6. Failure Handling and Recovery

AI model responses may be incomplete, malformed, or unavailable.

The calling application should handle these situations explicitly.

| Condition | Expected handling |
|---|---|
| Invalid JSON | Use the appropriate repair or retry mechanism |
| Missing required output | Validate and retry or return a controlled error |
| Unexpected data type | Reject invalid response |
| Empty input | Return a useful validation message |
| Model timeout | Use existing retry or error handling |
| Provider unavailable | Use the supported fallback, if available |
| Excessively long input | Apply existing input limits or truncation behavior |
| Unsupported output | Do not pass invalid data to downstream consumers |

Failure handling should be predictable and should not silently present invalid AI output as successful.

## 7. Prompt Change Workflow

Use this workflow when modifying an existing prompt:

1. Identify the prompt template and all its callers.
2. Review its current required placeholders.
3. Review the current expected output schema.
4. Make the smallest necessary prompt change.
5. Update the prompt version.
6. Update the catalog documentation.
7. Update parsing and validation code if the output changes.
8. Add or modify regression tests.
9. Run relevant prompt and security tests.
10. Include test results in the pull request description.

## 8. Regression Testing Expectations

Prompt changes should be tested for both documentation consistency and behavioral correctness.

At minimum, run:

```bash
python -m unittest tests.test_prompt_catalog_docs -v
```

For broader prompt validation, run:

```bash
pytest tests/test_prompt_templates.py \
tests/test_prompt_evaluation.py \
tests/test_prompt_injection_defense.py \
tests/test_prompt_injection_hardening.py \
tests/test_prompt_injection_protection.py \
tests/test_resume_prompt_guard.py \
tests/test_ai_model_prompt_version.py -v
```

Use the test files available in the current branch. If a test does not exist, do not claim that it passed.

## 9. Adding a New Prompt

When adding a new prompt:

- Place the template in the appropriate prompt directory.
- Include a version declaration.
- Register it through the existing prompt-loading mechanism where required.
- Document every required placeholder.
- Describe the expected output contract.
- Add validation and regression coverage.
- Document known failure modes.
- Add an entry to `docs/PROMPT_CATALOG.md`.

Avoid creating duplicate prompts when an existing template can be safely extended.

## 10. Documentation Maintenance

Keep the following resources synchronized:

| Resource | Responsibility |
|---|---|
| `prompts/*.txt` | Actual reusable prompt instructions |
| `prompts.py` | Prompt registration and rendering interface |
| `utils/prompt_loader.py` | Template loading and placeholder handling |
| `utils/prompt_security.py` | Prompt security protections |
| `docs/prompts.md` | Technical architecture and maintenance standards |
| `docs/PROMPT_CATALOG.md` | Prompt-by-prompt documentation |
| `tests/test_prompt_catalog_docs.py` | Documentation consistency checks |

Any change that affects prompt behavior, inputs, outputs, or versioning should update the relevant documentation and tests in the same pull request.
