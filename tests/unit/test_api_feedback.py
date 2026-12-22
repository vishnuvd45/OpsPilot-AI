"""API tests for operator feedback endpoints."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.main import app, _investigation_cache, feedback_store
from app.models.schemas import InvestigationStatus


@pytest.fixture(autouse=True)
def clean_state():
    """Clear caches and feedback store before each test."""
    _investigation_cache.clear()
    feedback_store.clear()
    yield
    _investigation_cache.clear()
    feedback_store.clear()


@pytest.fixture
def sample_investigation():
    """Insert a sample investigation into the cache."""
    inv = {
        "investigation_id": "INV-TEST-API-001",
        "job_name": "PAYROLL_RUN",
        "failure_category": "MISSING_INPUT_FILE",
        "severity": "HIGH",
        "status": "AWAITING_OPERATOR_REVIEW",
        "confirmed_root_cause": None,
        "recommended_checks": ["Check file path"],
        "operator_feedback": [],
        "created_at": "2026-12-20T00:00:00+00:00",
    }
    _investigation_cache["INV-TEST-API-001"] = inv
    return inv


@pytest.mark.asyncio
async def test_submit_accept_feedback(sample_investigation):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations/INV-TEST-API-001/feedback",
            json={"action": "ACCEPT", "operator_id": "operator1"},
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == InvestigationStatus.CLOSED.value
    assert len(data["operator_feedback"]) == 1


@pytest.mark.asyncio
async def test_submit_reject_feedback(sample_investigation):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations/INV-TEST-API-001/feedback",
            json={
                "action": "REJECT",
                "corrected_category": "SFTP_CONNECTION_FAILURE",
                "corrected_root_cause": "SFTP server was down",
                "notes": "Checked manually",
            },
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == InvestigationStatus.CLOSED.value
    assert data["failure_category"] == "SFTP_CONNECTION_FAILURE"
    assert data["confirmed_root_cause"] == "SFTP server was down"


@pytest.mark.asyncio
async def test_submit_modify_feedback(sample_investigation):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations/INV-TEST-API-001/feedback",
            json={
                "action": "MODIFY",
                "corrected_severity": "CRITICAL",
                "additional_recommendations": ["Notify VP of Finance"],
            },
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["severity"] == "CRITICAL"
    assert "Notify VP of Finance" in data["recommended_checks"]


@pytest.mark.asyncio
async def test_submit_escalate_feedback(sample_investigation):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations/INV-TEST-API-001/feedback",
            json={
                "action": "ESCALATE",
                "notes": "Need DBA review",
            },
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == InvestigationStatus.ESCALATED.value


@pytest.mark.asyncio
async def test_feedback_404_nonexistent():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations/NONEXISTENT/feedback",
            json={"action": "ACCEPT"},
        )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_feedback_invalid_action(sample_investigation):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/investigations/INV-TEST-API-001/feedback",
            json={"action": "INVALID_ACTION"},
        )
    assert resp.status_code == 422  # Validation error


@pytest.mark.asyncio
async def test_get_feedback(sample_investigation):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Submit feedback first
        await client.post(
            "/api/v1/investigations/INV-TEST-API-001/feedback",
            json={"action": "ACCEPT", "notes": "LGTM"},
        )
        resp = await client.get(
            "/api/v1/investigations/INV-TEST-API-001/feedback",
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["investigation_id"] == "INV-TEST-API-001"
    assert data["count"] == 1
    assert data["feedback"][0]["notes"] == "LGTM"


@pytest.mark.asyncio
async def test_get_feedback_404():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(
            "/api/v1/investigations/NONEXISTENT/feedback",
        )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_feedback_stats(sample_investigation):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Submit a couple feedbacks
        await client.post(
            "/api/v1/investigations/INV-TEST-API-001/feedback",
            json={"action": "ACCEPT"},
        )
        # Need a second investigation for another feedback
        _investigation_cache["INV-TEST-API-002"] = {
            **sample_investigation,
            "investigation_id": "INV-TEST-API-002",
            "operator_feedback": [],
        }
        await client.post(
            "/api/v1/investigations/INV-TEST-API-002/feedback",
            json={"action": "REJECT", "corrected_category": "JOB_TIMEOUT"},
        )
        resp = await client.get("/api/v1/feedback/stats")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_feedback"] == 2
    assert data["acceptance_rate"] == 0.5
    assert data["rejection_rate"] == 0.5


@pytest.mark.asyncio
async def test_feedback_stats_empty():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/v1/feedback/stats")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_feedback"] == 0


@pytest.mark.asyncio
async def test_health_version():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["version"] == "0.5.0"
