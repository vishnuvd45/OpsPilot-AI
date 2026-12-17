# Changelog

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
