"""FastAPI application for OpsPilot AI — Phase 3.

Endpoints:
- POST /api/v1/investigate — single report investigation
- POST /api/v1/investigate/text — investigate raw text
- POST /api/v1/investigate/batch — batch investigation
- GET  /api/v1/investigations — list investigations with pagination/filtering
- GET  /api/v1/investigations/{id} — get a single investigation
- GET  /api/v1/history/patterns — query historical patterns
- POST /api/v1/investigations/{id}/feedback — submit operator feedback
- GET  /api/v1/investigations/{id}/feedback — get feedback for an investigation
- GET  /api/v1/feedback/stats — aggregate feedback statistics
- POST /api/v1/correlate — run correlation analysis on cached investigations
- GET  /api/v1/correlations — list correlation clusters
- GET  /api/v1/correlations/{id} — get a single cluster
- GET  /api/v1/alerts — list alerts
- GET  /api/v1/alerts/{id} — get a single alert
- POST /api/v1/alerts/{id}/acknowledge — acknowledge an alert
- POST /api/v1/alerts/{id}/resolve — resolve an alert
- GET  /api/v1/alerts/stats — alert statistics
- GET  /api/v1/runbooks — list all runbooks
- GET  /api/v1/runbooks/{category} — get runbook for a failure category
- POST /api/v1/runbooks/suggest/{investigation_id} — suggest runbook for an investigation
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Optional

import time
import traceback

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.models.schemas import (
    FailureCategory,
    FeedbackAction,
    OperatorFeedback,
    Severity,
)
from app.services.alerting import AlertManager, AlertSeverity, AlertStatus, AlertType
from app.services.correlation import CorrelationEngine
from app.services.feedback import FeedbackStore
from app.services.investigator import InvestigationService
from app.services.runbook import RunbookService
from app.monitoring import get_metrics
from app.validation import (
    validate_file_extension,
    validate_report_content,
    validate_upload_size,
    validate_batch_size,
    validate_investigation_id,
    validate_pagination,
)
from app.logging_config import setup_logging, get_logger
from app.security import sanitize_report_input, RateLimiter, SECURITY_HEADERS

setup_logging()
logger = get_logger(__name__)
metrics = get_metrics()
rate_limiter = RateLimiter(capacity=60, refill_rate=1.0)

ALLOWED_EXTENSIONS = {".txt", ".log", ".json"}
MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10 MB
MAX_BATCH_SIZE = 20

investigator = InvestigationService()
feedback_store = FeedbackStore()
correlation_engine = CorrelationEngine()
alert_manager = AlertManager()
runbook_service = RunbookService()

# In-memory investigation results cache for the listing endpoint
_investigation_cache: dict[str, dict] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("OpsPilot AI starting up")
    yield
    logger.info("OpsPilot AI shutting down")


app = FastAPI(
    title="OpsPilot AI",
    description="Evidence-Grounded AI for Production Incident Investigation",
    version="0.7.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8501"],  # Streamlit
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    """Add security headers to every response."""
    response = await call_next(request)
    for header, value in SECURITY_HEADERS.items():
        response.headers[header] = value
    return response


@app.middleware("http")
async def request_metrics_middleware(request: Request, call_next):
    """Track request count and latency for every API call."""
    start = time.monotonic()
    try:
        response = await call_next(request)
        return response
    except Exception:
        metrics.increment("api_errors")
        raise
    finally:
        duration_ms = (time.monotonic() - start) * 1000
        metrics.increment("api_requests")


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Catch unhandled exceptions and return a structured JSON error."""
    logger.error(
        "Unhandled exception on %s %s: %s",
        request.method,
        request.url.path,
        str(exc),
        exc_info=True,
    )
    metrics.increment("api_unhandled_errors")
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error. The error has been logged.",
            "path": request.url.path,
        },
    )


@app.get("/health")
async def health():
    return {"status": "ok", "version": "0.7.0"}


@app.get("/api/v1/metrics")
async def get_app_metrics():
    """Return application metrics: counters, investigation timing, uptime."""
    return metrics.get_stats()


@app.post("/api/v1/investigate")
async def investigate_report(file: UploadFile = File(...)):
    """Upload a job report and run an investigation."""
    filename = file.filename or "unknown"
    try:
        validate_file_extension(filename)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    content = await file.read()
    try:
        validate_upload_size(len(content))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not content.strip():
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    report_text = content.decode("utf-8", errors="replace")

    try:
        result = await investigator.investigate(report_text)
        result_dict = result.model_dump(mode="json")
        _investigation_cache[result.investigation_id] = result_dict
        return result_dict
    except Exception as e:
        logger.exception("Investigation failed")
        raise HTTPException(status_code=500, detail=f"Investigation error: {e}")


@app.post("/api/v1/investigate/text")
async def investigate_text(body: dict):
    """Investigate from raw text (for testing and UI)."""
    report_text = body.get("report_text", "")
    try:
        validate_report_content(report_text)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Sanitize against prompt injection
    sanitization = sanitize_report_input(report_text)
    if sanitization.injection_detected:
        logger.warning(
            "Prompt injection detected in text input: %s",
            sanitization.warnings,
        )
    report_text = sanitization.cleaned_text

    try:
        result = await investigator.investigate(report_text)
        result_dict = result.model_dump(mode="json")
        _investigation_cache[result.investigation_id] = result_dict
        return result_dict
    except Exception as e:
        logger.exception("Investigation failed")
        raise HTTPException(status_code=500, detail=f"Investigation error: {e}")


class BatchRequest(BaseModel):
    reports: list[str]


class FeedbackRequest(BaseModel):
    action: FeedbackAction
    operator_id: Optional[str] = None
    corrected_category: Optional[FailureCategory] = None
    corrected_severity: Optional[Severity] = None
    corrected_root_cause: Optional[str] = None
    additional_recommendations: list[str] = []
    notes: Optional[str] = None


@app.post("/api/v1/investigate/batch")
async def investigate_batch(body: BatchRequest):
    """Investigate multiple reports at once.

    Returns a list of investigation results, one per report.
    Individual failures are returned as error results rather than
    failing the entire batch.
    """
    try:
        validate_batch_size(len(body.reports))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    results = await investigator.investigate_batch(body.reports)
    result_dicts = []
    for r in results:
        d = r.model_dump(mode="json")
        _investigation_cache[r.investigation_id] = d
        result_dicts.append(d)

    return {
        "count": len(result_dicts),
        "results": result_dicts,
    }


@app.get("/api/v1/investigations")
async def list_investigations(
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(10, ge=1, le=100, description="Results per page"),
    category: Optional[str] = Query(None, description="Filter by failure category"),
    severity: Optional[str] = Query(None, description="Filter by severity"),
    job_name: Optional[str] = Query(None, description="Filter by job name (substring)"),
):
    """List past investigations with pagination and filtering."""
    items = list(_investigation_cache.values())

    # Apply filters
    if category:
        items = [i for i in items if i.get("failure_category") == category]
    if severity:
        items = [i for i in items if i.get("severity") == severity]
    if job_name:
        items = [
            i for i in items
            if i.get("job_name") and job_name.lower() in i["job_name"].lower()
        ]

    # Sort by created_at descending (newest first)
    items.sort(key=lambda x: x.get("created_at", ""), reverse=True)

    # Paginate
    total = len(items)
    start = (page - 1) * page_size
    end = start + page_size
    page_items = items[start:end]

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size if total > 0 else 0,
        "results": page_items,
    }


@app.get("/api/v1/investigations/{investigation_id}")
async def get_investigation(investigation_id: str):
    """Retrieve a single investigation by ID."""
    result = _investigation_cache.get(investigation_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Investigation not found.")
    return result


@app.get("/api/v1/history/patterns")
async def get_history_patterns(
    job_name: Optional[str] = Query(None, description="Job name to match"),
    category: Optional[str] = Query(None, description="Failure category to match"),
):
    """Query historical patterns for a job or failure category."""
    failure_cat = FailureCategory.UNKNOWN
    if category:
        try:
            failure_cat = FailureCategory(category)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid category '{category}'. Valid: {[c.value for c in FailureCategory]}",
            )

    matches = investigator.history.find_matches(
        job_name=job_name,
        failure_category=failure_cat,
    )
    return matches.to_dict()


@app.post("/api/v1/investigations/{investigation_id}/feedback")
async def submit_feedback(investigation_id: str, body: FeedbackRequest):
    """Submit operator feedback on an investigation.

    Actions:
    - ACCEPT: Confirm classification is correct, close the investigation.
    - REJECT: Mark classification as wrong, optionally provide corrections.
    - MODIFY: Accept classification but refine details (severity, root cause).
    - ESCALATE: Flag for senior review.
    """
    investigation = _investigation_cache.get(investigation_id)
    if investigation is None:
        raise HTTPException(status_code=404, detail="Investigation not found.")

    feedback = OperatorFeedback(
        feedback_id="",  # will be assigned by the store
        investigation_id=investigation_id,
        action=body.action,
        operator_id=body.operator_id,
        corrected_category=body.corrected_category,
        corrected_severity=body.corrected_severity,
        corrected_root_cause=body.corrected_root_cause,
        additional_recommendations=body.additional_recommendations,
        notes=body.notes,
    )

    updated = feedback_store.submit(feedback, investigation)
    _investigation_cache[investigation_id] = updated
    return updated


@app.get("/api/v1/investigations/{investigation_id}/feedback")
async def get_investigation_feedback(investigation_id: str):
    """Get all feedback for an investigation."""
    investigation = _investigation_cache.get(investigation_id)
    if investigation is None:
        raise HTTPException(status_code=404, detail="Investigation not found.")

    feedback_records = feedback_store.get_feedback(investigation_id)
    return {
        "investigation_id": investigation_id,
        "feedback": feedback_records,
        "count": len(feedback_records),
    }


@app.get("/api/v1/feedback/stats")
async def get_feedback_stats():
    """Return aggregate feedback statistics."""
    return feedback_store.get_stats()


# ------------------------------------------------------------------
# Phase 3: Correlation endpoints
# ------------------------------------------------------------------


@app.post("/api/v1/correlate")
async def run_correlation():
    """Run correlation analysis across all cached investigations.

    Groups related failures into clusters based on temporal proximity,
    shared infrastructure, failure categories, and error similarity.
    """
    investigations = list(_investigation_cache.values())
    if len(investigations) < 2:
        return {"clusters": [], "message": "Need at least 2 investigations to correlate."}

    clusters = correlation_engine.correlate(investigations)

    # Generate alerts for new clusters
    alerts_generated = []
    for cluster in clusters:
        alert = alert_manager.evaluate_correlation(
            cluster_id=cluster.cluster_id,
            investigation_ids=cluster.investigation_ids,
            max_severity=cluster.max_severity,
            summary=cluster.summary,
            environments=cluster.environments,
        )
        if alert:
            alerts_generated.append(alert.alert_id)

    return {
        "clusters_found": len(clusters),
        "clusters": [c.model_dump(mode="json") for c in clusters],
        "alerts_generated": alerts_generated,
    }


@app.get("/api/v1/correlations")
async def list_correlations():
    """List all correlation clusters."""
    clusters = correlation_engine.get_clusters()
    return {
        "total": len(clusters),
        "clusters": clusters,
    }


@app.get("/api/v1/correlations/{cluster_id}")
async def get_correlation(cluster_id: str):
    """Get a single correlation cluster by ID."""
    cluster = correlation_engine.get_cluster(cluster_id)
    if cluster is None:
        raise HTTPException(status_code=404, detail="Correlation cluster not found.")
    return cluster


# ------------------------------------------------------------------
# Phase 3: Alert endpoints
# ------------------------------------------------------------------


@app.get("/api/v1/alerts")
async def list_alerts(
    status: Optional[str] = Query(None, description="Filter by status"),
    severity: Optional[str] = Query(None, description="Filter by severity"),
    alert_type: Optional[str] = Query(None, description="Filter by alert type"),
    limit: int = Query(50, ge=1, le=200, description="Max results"),
):
    """List alerts with optional filters."""
    a_status = None
    if status:
        try:
            a_status = AlertStatus(status)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid status: {status}")

    a_severity = None
    if severity:
        try:
            a_severity = AlertSeverity(severity)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid severity: {severity}")

    a_type = None
    if alert_type:
        try:
            a_type = AlertType(alert_type)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid alert type: {alert_type}")

    alerts = alert_manager.list_alerts(
        status=a_status, severity=a_severity, alert_type=a_type, limit=limit,
    )
    return {"total": len(alerts), "alerts": alerts}


@app.get("/api/v1/alerts/stats")
async def get_alert_stats():
    """Return aggregate alert statistics."""
    return alert_manager.get_stats()


@app.get("/api/v1/alerts/{alert_id}")
async def get_alert(alert_id: str):
    """Get a single alert by ID."""
    alert = alert_manager.get_alert(alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found.")
    return alert


class AcknowledgeRequest(BaseModel):
    operator_id: Optional[str] = None


@app.post("/api/v1/alerts/{alert_id}/acknowledge")
async def acknowledge_alert(alert_id: str, body: AcknowledgeRequest):
    """Acknowledge an open alert."""
    updated = alert_manager.acknowledge(alert_id, operator_id=body.operator_id)
    if updated is None:
        raise HTTPException(
            status_code=404,
            detail="Alert not found or already resolved.",
        )
    return updated


@app.post("/api/v1/alerts/{alert_id}/resolve")
async def resolve_alert(alert_id: str):
    """Resolve an alert."""
    resolved = alert_manager.resolve(alert_id)
    if resolved is None:
        raise HTTPException(status_code=404, detail="Alert not found.")
    return resolved


# ------------------------------------------------------------------
# Runbook endpoints
# ------------------------------------------------------------------


@app.get("/api/v1/runbooks")
async def list_runbooks():
    """List all available runbooks."""
    return [rb.to_dict() for rb in runbook_service.list_runbooks()]


@app.get("/api/v1/runbooks/{category}")
async def get_runbook(category: str):
    """Get the runbook for a specific failure category."""
    try:
        fc = FailureCategory(category)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown category: {category}. Valid: {[c.value for c in FailureCategory]}",
        )
    rb = runbook_service.get_runbook(fc)
    if rb is None:
        raise HTTPException(status_code=404, detail=f"No runbook for category: {category}")
    return rb.to_dict()


@app.post("/api/v1/runbooks/suggest/{investigation_id}")
async def suggest_runbook(investigation_id: str):
    """Suggest a runbook for a completed investigation."""
    inv = _investigation_cache.get(investigation_id)
    if inv is None:
        raise HTTPException(status_code=404, detail="Investigation not found.")

    # Reconstruct a minimal InvestigationResult for the suggestion
    from app.models.schemas import (
        AnalysisMode,
        ConfidenceAssessment,
        ConfidenceLevel,
        Evidence,
        InvestigationResult,
        InvestigationStatus,
        RecoveryReadiness,
    )

    result = InvestigationResult(
        investigation_id=inv.get("investigation_id", investigation_id),
        schema_version=inv.get("schema_version", "1.0"),
        job_name=inv.get("job_name"),
        workflow_name=inv.get("workflow_name"),
        environment=inv.get("environment"),
        failure_category=FailureCategory(inv.get("failure_category", "UNKNOWN")),
        severity=Severity(inv.get("severity", "UNASSESSED")) if inv.get("severity") else Severity.UNASSESSED,
        confidence=ConfidenceAssessment(
            classification=ConfidenceLevel(inv.get("confidence", {}).get("classification", "MEDIUM")),
            root_cause=ConfidenceLevel(inv.get("confidence", {}).get("root_cause", "MEDIUM")),
        ),
        evidence=[
            Evidence(
                id=e.get("id", "E000"),
                source=e.get("source", e.get("source_type", "ORIGINAL_REPORT")),
                observation=e.get("observation", ""),
            )
            for e in inv.get("evidence", [])[:5]
        ],
        hypotheses=[],
        recommended_checks=inv.get("recommended_checks", []),
        missing_evidence=inv.get("missing_evidence", []),
        analysis_mode=AnalysisMode(inv.get("analysis_mode", "RULES_ONLY")),
        status=InvestigationStatus(inv.get("status", "AWAITING_OPERATOR_REVIEW")),
        recovery_readiness=RecoveryReadiness(inv.get("recovery_readiness", "NOT_ESTABLISHED")),
    )

    suggestion = runbook_service.suggest_for_investigation(result)
    return suggestion.to_dict()
