"""FastAPI application for OpsPilot AI."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app.services.investigator import InvestigationService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".txt", ".log", ".json"}
MAX_UPLOAD_SIZE = 10 * 1024 * 1024  # 10 MB

investigator = InvestigationService()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("OpsPilot AI starting up")
    yield
    logger.info("OpsPilot AI shutting down")


app = FastAPI(
    title="OpsPilot AI",
    description="Evidence-Grounded AI for Production Incident Investigation",
    version="0.1.0",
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
    return {"status": "ok", "version": "0.1.0"}


@app.post("/api/v1/investigate")
async def investigate_report(file: UploadFile = File(...)):
    """Upload a job report and run an investigation."""
    # Validate file type
    filename = file.filename or "unknown"
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: {ALLOWED_EXTENSIONS}",
        )

    # Validate file size
    content = await file.read()
    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=400, detail="File exceeds 10 MB limit.")
    if not content.strip():
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    report_text = content.decode("utf-8", errors="replace")

    try:
        result = await investigator.investigate(report_text)
        return result.model_dump(mode="json")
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
        return result.model_dump(mode="json")
    except Exception as e:
        logger.exception("Investigation failed")
        raise HTTPException(status_code=500, detail=f"Investigation error: {e}")
