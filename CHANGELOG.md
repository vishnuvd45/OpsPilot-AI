# Changelog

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
