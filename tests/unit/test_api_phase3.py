"""API tests for Phase 3 endpoints: correlation and alerting."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.main import app, _investigation_cache, correlation_engine, alert_manager


@pytest.fixture(autouse=True)
def reset_state():
    """Clear caches and stores between tests."""
    _investigation_cache.clear()
    correlation_engine.clear()
    alert_manager.clear()
    yield
    _investigation_cache.clear()
    correlation_engine.clear()
    alert_manager.clear()


def _add_investigation(
    inv_id: str = "INV-001",
    job_name: str = "JOB_PAYROLL_LOAD",
    environment: str = "PROD",
    failure_category: str = "MISSING_INPUT_FILE",
    severity: str = "HIGH",
    created_at: datetime | None = None,
) -> dict:
    ts = (created_at or datetime.now(timezone.utc)).isoformat()
    inv = {
        "investigation_id": inv_id,
        "job_name": job_name,
        "environment": environment,
        "failure_category": failure_category,
        "severity": severity,
        "created_at": ts,
        "execution_status": "FAILED",
        "workflow_name": "WF_PAYROLL",
        "errors": [],
    }
    _investigation_cache[inv_id] = inv
    return inv


@pytest.fixture
def client():
    transport = ASGITransport(app=app)
    return AsyncClient(transport=transport, base_url="http://test")


# ------------------------------------------------------------------
# Health / version
# ------------------------------------------------------------------


class TestHealth:
    @pytest.mark.asyncio
    async def test_version_updated(self, client):
        resp = await client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["version"] == "0.4.0"


# ------------------------------------------------------------------
# Correlation endpoints
# ------------------------------------------------------------------


class TestCorrelationAPI:
    @pytest.mark.asyncio
    async def test_correlate_no_investigations(self, client):
        resp = await client.post("/api/v1/correlate")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["clusters"]) == 0

    @pytest.mark.asyncio
    async def test_correlate_one_investigation(self, client):
        _add_investigation()
        resp = await client.post("/api/v1/correlate")
        data = resp.json()
        assert len(data["clusters"]) == 0

    @pytest.mark.asyncio
    async def test_correlate_two_related(self, client):
        now = datetime.now(timezone.utc)
        _add_investigation(inv_id="INV-001", created_at=now)
        _add_investigation(inv_id="INV-002", created_at=now + timedelta(minutes=5))
        resp = await client.post("/api/v1/correlate")
        assert resp.status_code == 200
        data = resp.json()
        assert data["clusters_found"] >= 1

    @pytest.mark.asyncio
    async def test_list_correlations(self, client):
        now = datetime.now(timezone.utc)
        _add_investigation(inv_id="INV-001", created_at=now)
        _add_investigation(inv_id="INV-002", created_at=now + timedelta(minutes=5))
        await client.post("/api/v1/correlate")

        resp = await client.get("/api/v1/correlations")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] >= 1

    @pytest.mark.asyncio
    async def test_get_correlation_not_found(self, client):
        resp = await client.get("/api/v1/correlations/COR-nope")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_get_correlation_by_id(self, client):
        now = datetime.now(timezone.utc)
        _add_investigation(inv_id="INV-001", created_at=now)
        _add_investigation(inv_id="INV-002", created_at=now + timedelta(minutes=5))
        cor_resp = await client.post("/api/v1/correlate")
        clusters = cor_resp.json()["clusters"]
        if clusters:
            cluster_id = clusters[0]["cluster_id"]
            resp = await client.get(f"/api/v1/correlations/{cluster_id}")
            assert resp.status_code == 200


# ------------------------------------------------------------------
# Alert endpoints
# ------------------------------------------------------------------


class TestAlertAPI:
    @pytest.mark.asyncio
    async def test_list_alerts_empty(self, client):
        resp = await client.get("/api/v1/alerts")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 0

    @pytest.mark.asyncio
    async def test_alert_stats(self, client):
        resp = await client.get("/api/v1/alerts/stats")
        assert resp.status_code == 200
        data = resp.json()
        assert "total" in data
        assert "open_count" in data

    @pytest.mark.asyncio
    async def test_get_alert_not_found(self, client):
        resp = await client.get("/api/v1/alerts/ALR-nope")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_acknowledge_not_found(self, client):
        resp = await client.post(
            "/api/v1/alerts/ALR-nope/acknowledge",
            json={"operator_id": "user1"},
        )
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_resolve_not_found(self, client):
        resp = await client.post("/api/v1/alerts/ALR-nope/resolve")
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_list_alerts_invalid_status(self, client):
        resp = await client.get("/api/v1/alerts?status=INVALID")
        assert resp.status_code == 400

    @pytest.mark.asyncio
    async def test_list_alerts_invalid_severity(self, client):
        resp = await client.get("/api/v1/alerts?severity=INVALID")
        assert resp.status_code == 400
