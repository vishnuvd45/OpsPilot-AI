"""Tests for runbook API endpoints."""

import pytest
from fastapi.testclient import TestClient

from app.api.main import app, _investigation_cache


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def cached_investigation():
    """Add a fake investigation to the cache for suggest endpoint."""
    inv_id = "INV-API-RB-001"
    _investigation_cache[inv_id] = {
        "investigation_id": inv_id,
        "schema_version": "1.0",
        "job_name": "TEST_JOB",
        "workflow_name": "WF_TEST",
        "environment": "PROD",
        "failure_category": "MISSING_INPUT_FILE",
        "severity": "HIGH",
        "confidence": {"classification": "HIGH", "root_cause": "HIGH"},
        "evidence": [
            {"id": "E001", "source": "ORIGINAL_REPORT", "observation": "File not found"}
        ],
        "recommended_checks": ["Check file delivery"],
        "missing_evidence": [],
        "analysis_mode": "RULES_ONLY",
        "status": "AWAITING_OPERATOR_REVIEW",
        "recovery_readiness": "NOT_ESTABLISHED",
    }
    yield inv_id
    _investigation_cache.pop(inv_id, None)


class TestRunbookEndpoints:
    """Tests for /api/v1/runbooks endpoints."""

    def test_list_runbooks(self, client):
        """GET /api/v1/runbooks should return all runbooks."""
        resp = client.get("/api/v1/runbooks")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)
        assert len(data) >= 8
        assert "runbook_id" in data[0]
        assert "steps" in data[0]

    def test_get_runbook_valid_category(self, client):
        """GET /api/v1/runbooks/{category} with valid category."""
        resp = client.get("/api/v1/runbooks/MISSING_INPUT_FILE")
        assert resp.status_code == 200
        data = resp.json()
        assert data["failure_category"] == "MISSING_INPUT_FILE"
        assert len(data["steps"]) > 0

    def test_get_runbook_invalid_category(self, client):
        """GET /api/v1/runbooks/{category} with invalid category returns 400."""
        resp = client.get("/api/v1/runbooks/INVALID_CATEGORY")
        assert resp.status_code == 400
        assert "Unknown category" in resp.json()["detail"]

    def test_get_runbook_sftp(self, client):
        """GET /api/v1/runbooks/SFTP_CONNECTION_FAILURE returns SFTP runbook."""
        resp = client.get("/api/v1/runbooks/SFTP_CONNECTION_FAILURE")
        assert resp.status_code == 200
        assert resp.json()["failure_category"] == "SFTP_CONNECTION_FAILURE"

    def test_get_runbook_dns(self, client):
        """GET /api/v1/runbooks/DNS_RESOLUTION_FAILURE returns DNS runbook."""
        resp = client.get("/api/v1/runbooks/DNS_RESOLUTION_FAILURE")
        assert resp.status_code == 200

    def test_get_runbook_timeout(self, client):
        """GET /api/v1/runbooks/JOB_TIMEOUT returns timeout runbook."""
        resp = client.get("/api/v1/runbooks/JOB_TIMEOUT")
        assert resp.status_code == 200

    def test_get_runbook_permission(self, client):
        """GET /api/v1/runbooks/PERMISSION_DENIED returns permission runbook."""
        resp = client.get("/api/v1/runbooks/PERMISSION_DENIED")
        assert resp.status_code == 200

    def test_get_runbook_peoplesoft(self, client):
        """GET /api/v1/runbooks/PEOPLESOFT_AE_FAILURE returns PeopleSoft runbook."""
        resp = client.get("/api/v1/runbooks/PEOPLESOFT_AE_FAILURE")
        assert resp.status_code == 200

    def test_suggest_runbook(self, client, cached_investigation):
        """POST /api/v1/runbooks/suggest/{id} with valid investigation."""
        resp = client.post(f"/api/v1/runbooks/suggest/{cached_investigation}")
        assert resp.status_code == 200
        data = resp.json()
        assert "runbook" in data
        assert "relevance_score" in data
        assert data["investigation_id"] == cached_investigation

    def test_suggest_runbook_not_found(self, client):
        """POST /api/v1/runbooks/suggest/{id} with unknown ID returns 404."""
        resp = client.post("/api/v1/runbooks/suggest/NONEXISTENT")
        assert resp.status_code == 404

    def test_health_check_version(self, client):
        """Health check should report updated version."""
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["version"] == "0.7.0"
