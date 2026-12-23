# Changelog

## [1.1.0] - 2026-12-23

### Added
- DNS resolution failure synthetic report (report_011_dns_failure.txt)
- Cascading multi-failure synthetic report (report_012_cascading_failure.txt)
- End-to-end integration test suite (tests/integration/test_end_to_end.py)
  - Full investigation → feedback → correlate → alert lifecycle workflows
  - Batch investigation and correlation tests
  - Investigation filtering tests (category, severity, job_name)
  - Runbook suggestion workflow tests
  - DNS failure classification integration test
  - Feedback stats aggregation tests
  - Error handling tests (404 for missing investigations/feedback)
- Report generator unit tests (tests/unit/test_report_generator.py)
  - Text summary: header, job info, facts, hypotheses, confidence, missing evidence, recommendations
  - Markdown report: title, metadata, observations, root cause, missing evidence, next steps
  - Edge cases: minimal results, missing evidence refs, no LLM explanation
- LLM provider unit tests (tests/unit/test_llm_provider.py)
  - RulesOnlyProvider: availability, generate, model_name
  - OllamaProvider: custom model/URL, graceful failure when unavailable
- New report classification tests (tests/unit/test_new_reports.py)
  - DNS failure report parsing and classification
  - Cascading failure report parsing and multi-category detection

### Changed
- Test count: 372 → 433 (61 new tests)
- Test coverage: 91% → 94% overall
- Report generator coverage: 64% → 100%
- LLM provider coverage: 62% → 85%
- API endpoint coverage: 78% → 88%

## [1.0.0] - 2026-12-22

### Added
- Authentication module with API key auth and SHA-256 key hashing (Phase 6)
- RBAC with 3 roles (ADMIN, OPERATOR, VIEWER) and 16 granular permissions
- User management: create, deactivate, list, generate API keys
- FastAPI auth dependencies: get_current_user, require_permission factory
- Prompt injection detection with 10 pattern matchers
- Input sanitization: null byte and control character stripping
- Token bucket rate limiter with per-key capacity
- Security headers middleware (CSP, HSTS, X-Frame-Options, nosniff, etc.)
- Dockerfile with non-root user, health check
- docker-compose.yml: API + Frontend + Ollama services with volumes
- .dockerignore for clean builds
- 43 new tests: auth (16), security (16), API security integration (5), env setup (6)

### Changed
- API version bumped to 0.7.0
- Investigate text endpoint now sanitizes input against prompt injection
- All responses include security headers

## [0.9.0] - 2026-12-22

### Added
- Enterprise dashboard rewrite (Phase 5) with 9-page navigation
- Investigation page: 3 input modes (file upload, paste text, sample reports)
- Investigation results: 6 tabs (Summary, Evidence, Root Cause, Runbook, Feedback, JSON)
- Inline operator feedback submission from investigation results page
- Dashboard: 5-metric header, category/severity/environment breakdowns, recent investigations table
- History page: 3-filter system (category, severity, job name), detail view with sub-tabs
- Alerts page: dual filters (status, severity), acknowledge/resolve actions
- Feedback page: aggregate statistics, accuracy metrics, common corrections display
- Metrics page: uptime display, counter summary, investigation timing, raw JSON export
- Settings page: live configuration viewer (storage, LLM, API, correlation, alerts)
- Custom CSS styling for metric cards, severity badges, status badges
- Sidebar: live quick stats (open alerts count, total investigations)

### Changed
- Frontend rewritten from Phase 3 to Phase 5 architecture
- Phase 5 marked complete

## [0.8.0] - 2026-12-22

### Added
- Error handling middleware (`@app.middleware("http")`)
  - Request count and latency tracking on every API call
  - Global exception handler returning structured JSON errors
  - Error logging with full tracebacks
- Metrics API endpoint (`GET /api/v1/metrics`)
  - Counters, investigation timing, uptime reporting
- Validation module integrated into all API endpoints
  - File upload, text, batch endpoints use centralized validators
- Structured logging integrated into API layer
- Deployment documentation (`docs/DEPLOYMENT.md`)
  - Quick start guide, configuration reference, endpoint listing
- 10 new tests (329 total): middleware, metrics endpoint, validation integration

### Changed
- API version bumped to 0.6.0
- Phase 4 marked complete

## [0.7.0] - 2026-12-22

### Added
- Centralized configuration management (`app/config.py`)
  - Environment-variable-driven settings with typed dataclasses
  - Storage, LLM, API, correlation, and alert configuration
  - Singleton pattern with reset for testing
- Structured logging (`app/logging_config.py`)
  - JSON formatter for production, human-readable for development
  - Namespaced loggers under `opspilot.*`
  - Third-party logger suppression
- Input validation module (`app/validation.py`)
  - File extension, content, upload size, batch size validation
  - Investigation ID and pagination parameter validation
  - Descriptive error messages
- Application monitoring (`app/monitoring.py`)
  - Thread-safe metrics collector
  - Investigation timing, success/failure counts, category breakdowns
  - JSON export for external monitoring
  - Uptime tracking
- 40 new tests (319 total): config, validation, monitoring, logging

## [0.6.0] - 2026-12-22

### Added
- Runbook automation service (`app/services/runbook.py`)
  - 8 runbooks covering all failure categories (RB-001 through RB-008)
  - Structured steps with commands, expected outputs, escalation notes
  - Relevance scoring based on investigation confidence and severity
  - Context-aware suggestions for completed investigations
- Runbook API endpoints:
  - `GET  /api/v1/runbooks` — list all runbooks
  - `GET  /api/v1/runbooks/{category}` — get runbook for a failure category
  - `POST /api/v1/runbooks/suggest/{investigation_id}` — suggest runbook for investigation
- Enhanced Streamlit dashboard (Phase 3 completion):
  - 6-page navigation: Investigate, Dashboard, History, Alerts, Correlations, Runbooks
  - Dashboard page with metrics, category/severity breakdowns, recent alerts
  - History page with filtering by category and job name
  - Alerts page with acknowledge/resolve actions
  - Correlations page showing cluster details
  - Runbooks page showing full runbook library
- 22 new tests (279 total): runbook service, runbook API endpoints

### Changed
- API version bumped to 0.5.0
- Phase 3 marked complete

## [0.5.0] - 2026-12-21

### Added
- Multi-report correlation engine (`correlation.py`)
  - Temporal proximity scoring (configurable 60-minute window)
  - Shared infrastructure detection (job name, environment, workflow)
  - Failure category matching with related-category awareness
  - Error message token-overlap similarity
  - Single-linkage clustering into correlation clusters
  - File-backed JSON persistence
- Alert integration service (`alerting.py`)
  - Alert generation from investigation severity, recurrence, and correlation
  - Configurable alert rules with severity thresholds
  - Alert suppression for duplicate/flapping conditions (30-60 min windows)
  - Alert lifecycle: OPEN → ACKNOWLEDGED → RESOLVED
  - Alert statistics endpoint
- New API endpoints (Phase 3):
  - `POST /api/v1/correlate` — run correlation analysis
  - `GET  /api/v1/correlations` — list correlation clusters
  - `GET  /api/v1/correlations/{id}` — get a single cluster
  - `GET  /api/v1/alerts` — list alerts with filters
  - `GET  /api/v1/alerts/stats` — alert statistics
  - `GET  /api/v1/alerts/{id}` — get a single alert
  - `POST /api/v1/alerts/{id}/acknowledge` — acknowledge an alert
  - `POST /api/v1/alerts/{id}/resolve` — resolve an alert
- 81 new tests (257 total): correlation engine, alerting service, Phase 3 API

### Changed
- API version bumped to 0.4.0
- Phase 3 work started

## [0.4.0] - 2026-12-20

### Added
- Operator feedback loop (`feedback.py`)
  - Accept: confirm classification, close investigation
  - Reject: correct classification/root cause/severity, close investigation
  - Modify: refine severity, root cause, or recommendations, close investigation
  - Escalate: flag for senior review
  - Free-text operator notes on any action
- Feedback persistence via file-backed JSON store (consistent with history pattern)
- Feedback statistics endpoint (`GET /api/v1/feedback/stats`)
  - Acceptance, rejection, modification, escalation rates
  - Common category corrections tracking
- New API endpoints:
  - `POST /api/v1/investigations/{id}/feedback` — submit operator feedback
  - `GET /api/v1/investigations/{id}/feedback` — get feedback for an investigation
  - `GET /api/v1/feedback/stats` — aggregate feedback statistics
- `OperatorFeedback` and `FeedbackAction` schema models
- `operator_feedback` field on `InvestigationResult` for feedback history
- 40 new tests (176 total): feedback service, API feedback endpoints

### Changed
- API version bumped to 0.3.0
- Phase 2 marked complete

## [0.3.0] - 2026-12-19

### Added
- Severity auto-assessment module (`severity_assessor.py`)
  - Deterministic severity based on failure category, job name criticality, environment, error density
  - Recognizes critical business processes (payroll, billing, GL, compliance) and high-priority patterns (ETL, feeds, backups)
  - Production environment detection escalates severity
- Multi-factor confidence scoring (`confidence_scorer.py`)
  - Six factors: pattern density, pattern specificity, metadata completeness, report quality, error clarity, corroboration
  - Weighted overall score (0.0–1.0) mapped to confidence levels
  - Root cause confidence always lower than classification confidence
- Historical pattern matching (`history.py`)
  - File-backed JSON store for past investigations
  - Similarity scoring (job name, failure category, environment)
  - Recurrence detection with automatic notes for repeat offenders
  - Category frequency tracking
- Batch investigation endpoint (`POST /api/v1/investigate/batch`)
  - Process up to 20 reports per request
  - Individual failures don't block the batch
- API pagination and filtering
  - `GET /api/v1/investigations` with page, page_size, category, severity, job_name filters
  - `GET /api/v1/investigations/{id}` for single investigation lookup
  - `GET /api/v1/history/patterns` for historical pattern queries
- 48 new tests (136 total): severity, confidence, history, batch, Phase 2 integration

### Changed
- Investigation service upgraded to Phase 2 workflow (10-step → 13-step pipeline)
- Report summary now includes severity level
- API version bumped to 0.2.0
- Confidence scores now use refined multi-factor assessment instead of simple match count

## [0.2.0] - 2026-12-18

### Added
- Permission denied failure report (report_004) and classification
- Job timeout failure report (report_005) and classification
- Ambiguous/mixed-signal failure report (report_006)
- Successful execution report (report_007)
- Corrupted/garbled report (report_008) for robustness testing
- Truncated report (report_009) with truncation detection
- Malicious/injection payload report (report_010) for safety testing
- 55 new tests (75 total): extended classifier, parser, investigator, and performance tests
- Edge-case tests: empty input, whitespace-only, single error line, Unicode, very long lines
- Performance baseline measurements (parse <100ms, classify <50ms, investigate <500ms)
- Batch throughput test (all 10 reports in <3s)
- JSON roundtrip validation across all reports
- Safety assertion: Phase 1 never executes automated actions

### Changed
- Phase 1 MVP marked complete
- pytest-asyncio added as dependency

## [0.1.0] - 2026-12-17

### Added
- Project repository structure
- Pydantic data schemas (schema version 1.0)
- Deterministic report parser for Automic/UC4 reports
- Rule-based failure classifier (missing file, SFTP, PeopleSoft AE, unknown, success)
- Structured evidence collector
- Investigation service with rules-only and LLM-enhanced modes
- LLM provider abstraction (Ollama + rules-only fallback)
- Incident report generator (text + markdown)
- FastAPI REST API (health, file upload, text investigation)
- Streamlit web interface with report upload and results display
- Three synthetic test reports
- 20 automated tests (all passing)
- README with Windows setup instructions
- Project state tracking
- Architecture decisions log
