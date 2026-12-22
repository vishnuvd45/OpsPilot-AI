# OpsPilot AI — Architecture

## System Overview

OpsPilot AI is an evidence-grounded agentic AI system for enterprise production incident investigation. It analyzes Automic/UC4 batch processing reports and PeopleSoft Application Engine logs to classify failures, assess severity, and recommend remediation steps — all grounded in concrete evidence from the reports themselves.

## Design Principles

1. **Evidence-Grounded**: Every claim references specific evidence. No fabrication.
2. **Rules-Only Fallback**: System works without any LLM — deterministic parsing and pattern matching first.
3. **Human-in-the-Loop**: Recommendations only, never automated remediation.
4. **Confidence Framework**: HIGH/MEDIUM/LOW/INSUFFICIENT_EVIDENCE for all classifications.
5. **Zero API Cost**: Local LLM processing via Ollama (Qwen model).

## Architecture Layers

```
┌─────────────────────────────────────────────────────┐
│                   Frontend (Streamlit)                │
│  Investigate │ Dashboard │ History │ Alerts │ ...     │
├─────────────────────────────────────────────────────┤
│                   API Layer (FastAPI)                 │
│  Auth │ Rate Limiting │ Security Headers │ Metrics   │
├─────────────────────────────────────────────────────┤
│               Investigation Pipeline                  │
│  Parser → Classifier → Severity → Evidence Mapper    │
├─────────────────────────────────────────────────────┤
│                  Service Layer                        │
│  Correlation │ Alerting │ Runbooks │ Feedback │ Hist │
├─────────────────────────────────────────────────────┤
│              LLM Provider (Abstracted)               │
│  Ollama/Qwen │ Future: OpenAI, Anthropic, etc.       │
├─────────────────────────────────────────────────────┤
│                  Storage Layer                        │
│  File-backed JSON │ In-memory caches                  │
└─────────────────────────────────────────────────────┘
```

## Component Details

### Parser (`app/services/parser.py`)
- Deterministic regex-based extraction of job metadata
- Extracts: job name, workflow, environment, timestamps, error messages
- Always runs before any LLM reasoning

### Classifier (`app/services/classifier.py`)
- 8 failure categories: MISSING_INPUT_FILE, SFTP_CONNECTION_FAILURE, DNS_RESOLUTION_FAILURE, PERMISSION_DENIED, JOB_TIMEOUT, PEOPLESOFT_AE_FAILURE, UNKNOWN, SUCCESS
- Pattern matching first, LLM enhancement second
- Confidence assessment for both classification and root cause

### Severity Engine (`app/services/severity.py`)
- Base severity from failure category
- Escalation factors: job criticality, environment (production), error density
- 5 levels: CRITICAL, HIGH, MEDIUM, LOW, INFORMATIONAL

### Investigation Service (`app/services/investigator.py`)
- Orchestrates the full pipeline: parse → classify → severity → evidence → hypotheses
- Returns typed InvestigationResult (Pydantic schema v1.0)
- Supports single, text, and batch investigation modes

### Correlation Engine (`app/services/correlation.py`)
- Single-linkage clustering of related failures
- Similarity dimensions: temporal proximity, shared infrastructure, failure category, error text
- Generates correlation clusters with link scores

### Alert Manager (`app/services/alerting.py`)
- Alert lifecycle: OPEN → ACKNOWLEDGED → RESOLVED
- Alert types: HIGH_SEVERITY, CORRELATED_FAILURE, RECURRING_PATTERN, THRESHOLD_BREACH
- Deduplication and suppression logic

### Runbook Service (`app/services/runbook.py`)
- 8 runbooks mapped to failure categories (RB-001 through RB-008)
- Step-by-step diagnostic and remediation procedures
- Read-only suggestions — human review mandatory

### Feedback Loop (`app/services/feedback.py`)
- Operator actions: ACCEPT, REJECT, MODIFY, ESCALATE
- Corrections update the investigation record
- Aggregate accuracy statistics

### Auth & Security (`app/auth.py`, `app/security.py`)
- API key authentication with SHA-256 hashing
- RBAC: ADMIN, OPERATOR, VIEWER roles with 16 permissions
- Prompt injection detection (10 patterns)
- Rate limiting (token bucket), security headers

## Data Flow

```
Report Upload/Paste
       │
       ▼
   Parser (regex)
       │
       ▼
  Classifier (rules → optional LLM)
       │
       ▼
  Severity Assessment
       │
       ▼
  Evidence Collection
       │
       ▼
  Hypothesis Generation
       │
       ▼
  InvestigationResult (Pydantic)
       │
       ├──► Cache (in-memory)
       ├──► History (file-backed)
       ├──► Alerts (if severity warrants)
       └──► API Response → Frontend
```

## Deployment Options

1. **Direct**: `uvicorn` + `streamlit run` (development)
2. **Docker Compose**: API + Frontend + Ollama (production)
3. **Rules-Only Mode**: Set `OPSPILOT_LLM_PROVIDER=none` — no LLM dependency

## Technology Stack

| Layer | Technology |
|-------|-----------|
| API | FastAPI 0.7.0 |
| Frontend | Streamlit |
| LLM | Ollama + Qwen 2.5 7B |
| Data Models | Pydantic v2 |
| Testing | pytest (372+ tests) |
| Containerization | Docker + Docker Compose |
| Language | Python 3.11+ |
