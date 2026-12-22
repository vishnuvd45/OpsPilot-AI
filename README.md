# OpsPilot AI

Evidence-Grounded Agentic AI for Enterprise Production Incident Investigation.

## Overview

OpsPilot AI helps production control engineers, NOC engineers, and SREs investigate enterprise batch processing failures. It analyzes Automic/UC4 job reports and PeopleSoft Application Engine logs, classifies failures, collects evidence, and generates grounded incident reports with actionable recommendations.

## Status: v1.0.0 — Production Ready

**372 tests passing** | 8 failure categories | 9-page enterprise dashboard | Docker-ready

### Key Capabilities

- **8 failure categories**: MISSING_INPUT_FILE, SFTP_CONNECTION_FAILURE, DNS_RESOLUTION_FAILURE, PERMISSION_DENIED, JOB_TIMEOUT, PEOPLESOFT_AE_FAILURE, UNKNOWN, SUCCESS
- **Evidence-grounded**: Every claim references specific evidence from the report
- **Rules-only mode**: Works without any LLM — deterministic parsing and classification
- **LLM enhancement**: Optional Ollama/Qwen integration for deeper analysis
- **Multi-report correlation**: Clusters related failures by time, infrastructure, category
- **Alert management**: Automated alerts with lifecycle (OPEN → ACKNOWLEDGED → RESOLVED)
- **Runbook automation**: 8 step-by-step runbooks mapped to failure categories
- **Operator feedback loop**: ACCEPT/REJECT/MODIFY/ESCALATE with accuracy tracking
- **Historical pattern matching**: Recurrence detection and similarity scoring
- **Enterprise dashboard**: 9-page Streamlit UI with inline feedback
- **API security**: Authentication, RBAC (3 roles, 16 permissions), prompt injection protection
- **Production hardening**: Rate limiting, security headers, structured logging, metrics

## Quick Start

### Docker (Recommended)

```bash
git clone https://github.com/vishnuvd45/OpsPilot-AI.git
cd OpsPilot-AI
docker-compose up
```

- API: http://localhost:8000
- Dashboard: http://localhost:8501
- Ollama: http://localhost:11434

### Manual Setup

```bash
# Clone and install
git clone https://github.com/vishnuvd45/OpsPilot-AI.git
cd OpsPilot-AI
pip install -e ".[dev]"

# Run tests
pytest tests/ -v

# Start API
uvicorn app.api.main:app --reload --port 8000

# Start dashboard (new terminal)
streamlit run frontend/app.py
```

### Optional: Enable LLM Mode
```bash
# Install Ollama (https://ollama.ai)
ollama pull qwen2.5:latest
# The app auto-detects Ollama and switches to LLM-enhanced mode
```

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/health` | Health check and version |
| GET | `/api/v1/metrics` | Application metrics |
| POST | `/api/v1/investigate` | Upload a report file |
| POST | `/api/v1/investigate/text` | Submit report text |
| POST | `/api/v1/investigate/batch` | Batch investigation (up to 20) |
| GET | `/api/v1/investigations` | List with pagination + filtering |
| GET | `/api/v1/investigations/{id}` | Get single investigation |
| POST | `/api/v1/investigations/{id}/feedback` | Submit operator feedback |
| GET | `/api/v1/investigations/{id}/feedback` | Get feedback |
| GET | `/api/v1/feedback/stats` | Feedback statistics |
| GET | `/api/v1/history/patterns` | Historical pattern query |
| POST | `/api/v1/correlate` | Run correlation analysis |
| GET | `/api/v1/correlations` | List correlation clusters |
| GET | `/api/v1/alerts` | List alerts |
| POST | `/api/v1/alerts/{id}/acknowledge` | Acknowledge alert |
| POST | `/api/v1/alerts/{id}/resolve` | Resolve alert |
| GET | `/api/v1/runbooks` | List runbooks |
| POST | `/api/v1/runbooks/suggest/{id}` | Suggest runbook for investigation |

## Project Structure

```
opspilot-ai/
  app/
    api/           # FastAPI endpoints
    auth.py        # Authentication and RBAC
    security.py    # Prompt injection detection, rate limiting
    config.py      # Centralized configuration
    monitoring.py  # Metrics collection
    validation.py  # Input validation
    logging_config.py # Structured logging
    parsers/       # Deterministic report parsing
    classifiers/   # Rule-based failure classification
    evidence/      # Structured evidence collection
    models/        # Pydantic schemas and LLM abstraction
    reporting/     # Incident report generation
    services/      # Investigation, correlation, alerting, runbooks, feedback
  frontend/        # Streamlit enterprise dashboard (9 pages)
  docs/            # Architecture, deployment, demo scenarios
  tests/           # 372 automated tests
  Dockerfile       # Production container
  docker-compose.yml # Full stack deployment
```

## Architecture

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for detailed system design.

```
Report → Parser (regex) → Classifier (rules → LLM) → Severity →
  Evidence Collection → Hypothesis Generation → InvestigationResult →
  Correlation → Alerts → Runbook Suggestions → Operator Feedback
```

## Safety

- No automated production remediation — recommendations only
- No production system access — read-only analysis
- Every claim references specific evidence from the report
- Prompt injection detection protects LLM-enhanced mode
- Human review mandatory before any action
- All data is synthetic for demos

## Documentation

- [Architecture](docs/ARCHITECTURE.md) — System design and data flow
- [Deployment](docs/DEPLOYMENT.md) — Configuration and deployment guide
- [Demo Scenarios](docs/DEMO_SCENARIOS.md) — Sample reports and expected results
- [Changelog](CHANGELOG.md) — Version history
