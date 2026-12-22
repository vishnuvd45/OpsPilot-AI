# OpsPilot AI — Deployment Guide

## Prerequisites

- Python 3.13+
- pip (with `--break-system-packages` on system Python)
- Ollama (optional, for LLM-enhanced investigation)

## Quick Start

```bash
# Clone
git clone https://github.com/vishnuvd45/OpsPilot-AI.git
cd OpsPilot-AI

# Install dependencies
pip install -e ".[dev]" --break-system-packages

# Run tests
python -m pytest tests/ -v

# Start API server
uvicorn app.api.main:app --host 0.0.0.0 --port 8000

# Start Streamlit dashboard (separate terminal)
streamlit run frontend/app.py
```

## Configuration

All settings are via environment variables. Defaults work for local development.

### Storage
| Variable | Default | Description |
|----------|---------|-------------|
| `OPSPILOT_DATA_DIR` | `data` | Directory for file-backed JSON stores |

### LLM Provider
| Variable | Default | Description |
|----------|---------|-------------|
| `OPSPILOT_LLM_PROVIDER` | `ollama` | LLM provider (currently only `ollama`) |
| `OPSPILOT_LLM_MODEL` | `qwen2.5:7b` | Model name |
| `OPSPILOT_LLM_URL` | `http://localhost:11434` | Ollama API base URL |
| `OPSPILOT_LLM_TIMEOUT` | `30` | Request timeout in seconds |
| `OPSPILOT_LLM_RETRIES` | `2` | Max retry attempts |

### API Server
| Variable | Default | Description |
|----------|---------|-------------|
| `OPSPILOT_API_HOST` | `0.0.0.0` | Listen address |
| `OPSPILOT_API_PORT` | `8000` | Listen port |
| `OPSPILOT_DEBUG` | `false` | Enable debug mode |
| `OPSPILOT_LOG_LEVEL` | `INFO` | Log level (DEBUG/INFO/WARNING/ERROR) |

### Correlation Engine
| Variable | Default | Description |
|----------|---------|-------------|
| `OPSPILOT_CORR_TIME_WINDOW` | `60` | Temporal correlation window (minutes) |
| `OPSPILOT_CORR_THRESHOLD` | `0.3` | Minimum correlation score |
| `OPSPILOT_CORR_CLUSTER_THRESHOLD` | `0.25` | Clustering threshold |

### Alert Service
| Variable | Default | Description |
|----------|---------|-------------|
| `OPSPILOT_ALERT_SUPPRESS_WINDOW` | `30` | Duplicate suppression window (minutes) |
| `OPSPILOT_ALERT_FLAP_WINDOW` | `60` | Flap detection window (minutes) |

## API Endpoints

### Core
- `GET /health` — Health check with version
- `GET /api/v1/metrics` — Application metrics

### Investigation
- `POST /api/v1/investigate` — Upload and investigate a report file
- `POST /api/v1/investigate/text` — Investigate raw text
- `POST /api/v1/investigate/batch` — Batch investigate multiple files
- `GET /api/v1/investigations` — List investigations (paginated, filterable)
- `GET /api/v1/investigations/{id}` — Get a single investigation

### History
- `GET /api/v1/history/patterns` — Query historical patterns

### Feedback
- `POST /api/v1/investigations/{id}/feedback` — Submit operator feedback
- `GET /api/v1/investigations/{id}/feedback` — Get feedback for investigation
- `GET /api/v1/feedback/stats` — Aggregate feedback statistics

### Correlation
- `POST /api/v1/correlate` — Run correlation analysis
- `GET /api/v1/correlations` — List correlation clusters
- `GET /api/v1/correlations/{id}` — Get a single cluster

### Alerts
- `GET /api/v1/alerts` — List alerts (filterable by status/severity/type)
- `GET /api/v1/alerts/{id}` — Get a single alert
- `POST /api/v1/alerts/{id}/acknowledge` — Acknowledge an alert
- `POST /api/v1/alerts/{id}/resolve` — Resolve an alert
- `GET /api/v1/alerts/stats` — Alert statistics

### Runbooks
- `GET /api/v1/runbooks` — List all runbooks
- `GET /api/v1/runbooks/{category}` — Get runbook by failure category
- `POST /api/v1/runbooks/suggest/{id}` — Suggest runbook for investigation

## Architecture

```
app/
├── api/main.py           # FastAPI endpoints
├── config.py             # Centralized configuration
├── logging_config.py     # Structured logging
├── monitoring.py         # Metrics collection
├── validation.py         # Input validation
├── models/schemas.py     # Pydantic data models (v1.0)
├── parsers/              # Deterministic report parsers
├── classifiers/          # Failure classification, confidence, severity
├── evidence/             # Evidence collection
├── reporting/            # Report generation
└── services/
    ├── investigator.py   # Investigation orchestration
    ├── history.py        # Historical pattern matching
    ├── feedback.py       # Operator feedback loop
    ├── correlation.py    # Multi-report correlation engine
    ├── alerting.py       # Alert generation and lifecycle
    └── runbook.py        # Runbook automation

frontend/app.py           # Streamlit dashboard (6-page navigation)
```

## Running Without Ollama

OpsPilot AI works in rules-only mode when Ollama is not available. The LLM provider is used for optional investigation enhancement only. All core functionality — parsing, classification, evidence collection, correlation, alerting — works deterministically without any LLM.
