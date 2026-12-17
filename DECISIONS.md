# Architecture Decisions

## D001: Rules-first approach
**Decision:** Implement deterministic parsing and classification before any LLM integration.
**Reason:** Ensures the system works without Ollama, provides a baseline for evaluation, and keeps classification reproducible.

## D002: Pydantic for all data contracts
**Decision:** Use Pydantic models for all internal and external data structures.
**Reason:** Runtime validation, JSON schema generation, and type safety throughout the pipeline.

## D003: LLM provider abstraction
**Decision:** Create an abstract LLMProvider base class with OllamaProvider and RulesOnlyProvider implementations.
**Reason:** Allows swapping models without changing business logic. The system auto-detects Ollama availability and falls back gracefully.

## D004: Evidence-first investigation
**Decision:** Every factual claim must reference specific evidence IDs. No evidence = no claim.
**Reason:** Prevents hallucination and ensures transparency. Operators can trace any conclusion back to source data.

## D005: No automated remediation in Phase 1
**Decision:** The system provides recommendations only — no production actions.
**Reason:** Safety-critical requirement. Human review is mandatory before any remediation.
