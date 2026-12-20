# OpsPilot AI

Evidence-Grounded Agentic AI for Enterprise Production Incident Investigation.

## Overview

OpsPilot AI helps production control engineers, NOC engineers, and SREs investigate enterprise batch processing failures. It analyzes Automic/UC4 job reports, classifies failures, collects evidence, and generates grounded incident reports.

## Current Status: Phase 1 MVP

Working vertical workflow for three incident types:
- Missing input file
- SFTP connection failure
- PeopleSoft Application Engine failure

### Features
- Deterministic report parsing (no LLM required)
- Rule-based failure classification
- Structured evidence collection
- Evidence-grounded explanations
- Safe troubleshooting recommendations
- Validated JSON output (schema v1.0)
- Optional Ollama/Qwen LLM enhancement
- Streamlit web interface
- FastAPI REST API
- 20 automated tests (all passing)

## Quick Start (Windows)

```powershell
# 1. Clone the repository
git clone https://github.com/vishnuvd45/OpsPilot-AI.git
cd OpsPilot-AI

# 2. Create virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install -e ".[dev]"

# 4. Run tests
pytest tests/ -v

# 5. Start the API server
uvicorn app.api.main:app --reload --port 8000

# 6. Start the Streamlit UI (new terminal)
streamlit run frontend/app.py
```

### Optional: Enable LLM Mode
```powershell
# Install and start Ollama (https://ollama.ai)
ollama pull qwen2.5:latest
# The app auto-detects Ollama and switches to LLM-enhanced mode
```

## API Endpoints

- `GET /health` — Health check
- `POST /api/v1/investigate` — Upload a report file
- `POST /api/v1/investigate/text` — Submit report text directly
- `POST /api/v1/investigate/batch` — Batch investigation (up to 20 reports)
- `GET /api/v1/investigations` — List investigations (pagination + filtering)
- `GET /api/v1/investigations/{id}` — Get a single investigation
- `POST /api/v1/investigations/{id}/feedback` — Submit operator feedback
- `GET /api/v1/investigations/{id}/feedback` — Get feedback for an investigation
- `GET /api/v1/feedback/stats` — Feedback statistics
- `GET /api/v1/history/patterns` — Query historical patterns

## Project Structure

```
opspilot-ai/
  app/
    api/          # FastAPI endpoints
    parsers/      # Deterministic report parsing
    classifiers/  # Rule-based failure classification
    evidence/     # Structured evidence collection
    models/       # Pydantic schemas and LLM abstraction
    reporting/    # Incident report generation
    services/     # Investigation orchestration
  frontend/       # Streamlit UI
  data/synthetic/ # Synthetic test reports
  tests/          # Automated tests
```

## Architecture

```
Upload Report → Parse → Classify → Collect Evidence →
  Generate Explanation → Validate Output → Incident Summary
```

The system works in **rules-only mode** without any LLM. When Ollama is available, it enhances explanations while keeping all classifications deterministic.

## Safety

- No automated production remediation
- No production system access
- All data is synthetic
- Read-only diagnostics only
- Every claim references specific evidence
