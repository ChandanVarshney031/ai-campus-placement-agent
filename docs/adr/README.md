# Architecture Decision Records (ADRs)

This directory captures the architectural decisions behind `ai-campus-placement-agent` so contributors understand the context, trade-offs, and consequences of major technical choices.

## Index

| ID | Title | Status |
|---|---|---|
| ADR-0001 | Modular Flask Blueprints Architecture | Accepted |
| ADR-0002 | Dual SQLite / Postgres Storage Support | Accepted |
| ADR-0003 | Serverless + Ephemeral Deployment Compatibility | Accepted |
| ADR-0004 | Multi-Provider LLM Gateway Pattern | Accepted |
| ADR-0005 | JSON-Based Localization (`locales/*.json`) | Accepted |

## ADR Template

```markdown
# ADR-XXXX: <Title>

- **Status:** Proposed | Accepted | Deprecated | Superseded
- **Date:** YYYY-MM-DD

## Context
What problem or force motivated this decision?

## Decision
What did we choose to do?

## Consequences
What trade-offs, benefits, or follow-up work result from this decision?
```
