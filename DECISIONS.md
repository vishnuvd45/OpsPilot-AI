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

## D006: File-backed history store
**Decision:** Store investigation history as a JSON file on disk rather than requiring a database.
**Reason:** Keeps the system self-contained with no external dependencies. Sufficient for Phase 2 volume. Can migrate to a database in Phase 3 if needed.

## D007: Multi-factor confidence scoring
**Decision:** Replace simple match-count confidence with a weighted six-factor model.
**Reason:** Single-factor confidence was too coarse. The refined model considers pattern density, specificity, metadata completeness, report quality, error clarity, and corroboration to produce more accurate and explainable confidence levels.

## D009: File-backed operator feedback
**Decision:** Store operator feedback in a JSON file alongside the history store, applying corrections directly to the investigation result.
**Reason:** Keeps the system self-contained with no external dependencies. Feedback is recorded per-investigation and aggregated for statistics. The accept/reject/modify/escalate model maps directly to common NOC workflows. Corrections update the investigation in place so downstream consumers always see the operator-verified result.

## D008: Deterministic severity assessment
**Decision:** Assess severity using rules based on failure category, job name heuristics, and environment rather than requiring manual triage.
**Reason:** Speeds up initial triage. Job name patterns (PAYROLL, BILLING, ETL) and production environment detection catch the most critical failures automatically. Human override remains possible.

## D010: Multi-factor correlation scoring
**Decision:** Correlate investigations using a weighted combination of temporal proximity, shared infrastructure, failure category, and error-message similarity, then cluster with single-linkage.
**Reason:** No single signal reliably identifies related incidents. Temporal proximity catches cascading failures, infrastructure signals catch shared-root-cause outages, and category/error overlap catches pattern recurrence. Single-linkage clustering is simple, deterministic, and handles chains of related failures well.

## D012: Integration tests over unit tests for API validation
**Decision:** Add end-to-end integration tests that exercise full workflows (investigate → feedback → correlate → alert lifecycle) rather than adding more isolated unit tests.
**Reason:** Unit tests covered individual services well (91%), but no integration tests verified that the services worked together through the API. Integration tests catch serialization mismatches, missing cache population, and broken endpoint chains that unit tests miss. The cascading multi-failure report also tests the classifier's tie-breaking behavior in a realistic scenario.

## D011: Alert suppression with time windows
**Decision:** Suppress duplicate alerts of the same type and job for a configurable window (default 30-60 minutes) rather than generating one per investigation.
**Reason:** High-frequency batch environments can produce many related failures in quick succession. Without suppression, the alert volume would overwhelm operators — the opposite of the system's goal. The window is configurable per rule to match different operational cadences.
