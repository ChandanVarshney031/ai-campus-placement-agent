# ADR-0002: Pluggable LLM Provider Layer & Single-Call `CoordinatorAgent` Delegation

- **Status:** Accepted
- **Date:** 2026-12-24
- **Area:** AI Providers & Agent Architecture
- **Deciders / Issue:** Core Maintainers (#1988, #2076)

---

## Context

Early versions coupled routes directly to the Gemini SDK and risked issuing separate LLM calls for resume review, skill gap mapping, study roadmap generation, and interview preparation. Direct SDK coupling made offline testing difficult, prevented teams from using OpenAI-compatible or local models (Ollama/vLLM), and multiplied token usage and HTTP 429 rate-limit failures.

## Decision

We decouple all application logic from any single AI vendor behind `utils/llm/` and concentrate core resume evaluation into a coordinated single-call orchestration pattern:

1. **Pluggable `LLMProvider` Interface (`utils/llm/base.py`, `utils/llm/service.py`):** Routes and agents invoke `utils/gemini.py` / `utils/llm/service.py`, which routes requests cleanly to `GeminiProvider`, `OpenAICompatibleProvider`, or `FakeLLMProvider` (`LLM_PROVIDER=fake` / `stub`) depending on environment configuration.
2. **Centralized Reliability Policy:** Timeouts (`GEMINI_REQUEST_TIMEOUT`), exponential backoff with jitter, ordered fallback models (`GEMINI_MODELS`), PII redaction, JSON repair, and canonical error classification (`AIAnalysisError` hierarchy) live in one shared service layer (`docs/LLM_PROVIDERS.md`).
3. **Single-Call `CoordinatorAgent` Delegation (`agents/coordinator.py`):** During resume analysis, `CoordinatorAgent` gathers resume text, job description, and static company context into a single structured JSON prompt and delegates the parsed payload to specialized Python agent classes (`ResumeAgent`, `JobMatchAgent`, `SkillGapAgent`, `RoadmapAgent`, `InterviewAgent`).

## Alternatives Considered

- **Separate Parallel LLM Calls per Sub-Agent:** Rejected due to 5x higher latency, higher token cost, and frequent rate-limit exhaustion during peak campus drives.
- **Direct SDK Imports in Routes:** Rejected because it blocks offline CI (`FakeLLMProvider`) and forces duplicated retry/timeout logic across blueprints.

## Consequences

### Positive
- Full offline unit and Playwright E2E testability via `FakeLLMProvider` / stub mode without external API keys.
- Lower latency and predictable token costs for end-to-end resume analysis.
- Easy swapping between Gemini, OpenAI-compatible APIs, and local Ollama instances without changing business logic.

### Negative / Trade-offs
- Larger structured JSON response schemas from `CoordinatorAgent` require strict validation and repair fallbacks when a model returns partial JSON.
- Prompt changes in `prompts/*.txt` affect multiple downstream sub-agent blocks and must pass catalog regression checks (`docs/PROMPT_CATALOG.md`).

## References

- `docs/LLM_PROVIDERS.md`, `docs/architecture.md`, `docs/PROMPT_CATALOG.md`
- `utils/llm/base.py`, `utils/llm/service.py`, `utils/gemini.py`, `agents/coordinator.py`
