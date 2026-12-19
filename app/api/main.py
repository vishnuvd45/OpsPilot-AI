"""FastAPI application for OpsPilot AI — Phase 2.

New endpoints:
- POST /api/v1/investigate/batch — batch investigation
- GET  /api/v1/investigations — list investigations with pagination/filtering
- GET  /api/v1/investigations/{id} — get a single investigation
- GET  /api/v1/history/patterns — query historical patterns
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.models.schemas import FailureCategory
from app.services.investigator import InvestigationService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".txt", ".log", ".json"}
MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10 MB
MAX_BATCH_SIZE = 20

investigator = InvestigationService()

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
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8501"],  # Streamlit
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health():
    return {"status": "ok", "version": "0.2.0"}


@app.post("/api/v1/investigate")
async def investigate_report(file: UploadFile = File(...)):
    """Upload a job report and run an investigation."""
    filename = file.filename or "unknown"
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: {ALLOWED_EXTENSIONS}",
        )

    content = await file.read()
    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=400, detail="File exceeds 10 MB limit.")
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
    if not report_text.strip():
        raise HTTPException(status_code=400, detail="Empty report text.")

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


@app.post("/api/v1/investigate/batch")
async def investigate_batch(body: BatchRequest):
    """Investigate multiple reports at once.

    Returns a list of investigation results, one per report.
    Individual failures are returned as error results rather than
    failing the entire batch.
    """
    if not body.reports:
        raise HTTPException(status_code=400, detail="No reports provided.")
    if len(body.reports) > MAX_BATCH_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"Batch too large. Maximum {MAX_BATCH_SIZE} reports per request.",
        )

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
