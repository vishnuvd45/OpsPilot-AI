"""Tests for Phase 4 API middleware, metrics endpoint, and error handling."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.main import app, _investigation_cache, metrics


@pytest.fixture(autouse=True)
def _clear():
    _investigation_cache.clear()
    metrics.clear()
    yield
    _investigation_cache.clear()
    metrics.clear()


client = TestClient(app, raise_server_exceptions=False)


class TestHealthVersion:
    def test_version_updated(self):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["version"] == "0.6.0"


class TestMetricsEndpoint:
    def test_metrics_returns_stats(self):
        resp = client.get("/api/v1/metrics")
        assert resp.status_code == 200
        data = resp.json()
        assert "counters" in data
        assert "uptime_seconds" in data

    def test_metrics_counts_requests(self):
        # Hit health a few times
        client.get("/health")
        client.get("/health")
        resp = client.get("/api/v1/metrics")
        data = resp.json()
        # At least 2 requests counted (middleware may not count its own)
        assert data["counters"].get("api_requests", 0) >= 2


class TestValidationIntegration:
    def test_investigate_rejects_bad_extension(self):
        resp = client.post(
            "/api/v1/investigate",
            files={"file": ("report.pdf", b"some content", "application/pdf")},
        )
        assert resp.status_code == 400
        assert "extension" in resp.json()["detail"].lower() or "Unsupported" in resp.json()["detail"]

    def test_investigate_rejects_oversized(self):
        big = b"x" * (11 * 1024 * 1024)  # 11 MB
        resp = client.post(
            "/api/v1/investigate",
            files={"file": ("report.txt", big, "text/plain")},
        )
        assert resp.status_code == 400

    def test_investigate_text_rejects_empty(self):
        resp = client.post("/api/v1/investigate/text", json={"report_text": ""})
        assert resp.status_code == 400

    def test_investigate_text_rejects_whitespace(self):
        resp = client.post("/api/v1/investigate/text", json={"report_text": "   "})
        assert resp.status_code == 400

    def test_batch_rejects_empty(self):
        resp = client.post("/api/v1/investigate/batch", json={"reports": []})
        assert resp.status_code == 400

    def test_batch_rejects_too_many(self):
        resp = client.post(
            "/api/v1/investigate/batch",
            json={"reports": ["r"] * 25},
        )
        assert resp.status_code == 400


class TestGlobalExceptionHandler:
    def test_unhandled_errors_return_json(self):
        # The global handler catches unhandled exceptions
        # We test the structure via an invalid route that may trigger an error
        resp = client.get("/api/v1/investigations/nonexistent")
        assert resp.status_code == 404
        assert "detail" in resp.json()
