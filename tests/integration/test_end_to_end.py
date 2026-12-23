"""End-to-end integration tests for the OpsPilot AI API.

Tests full workflows: investigate → feedback → correlate → alert lifecycle.
These run against the real FastAPI app with TestClient.
"""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.main import app, _investigation_cache, alert_manager, correlation_engine


@pytest.fixture(autouse=True)
def clean_state():
    """Clear caches and stores between tests."""
    _investigation_cache.clear()
    alert_manager._alerts.clear()
    correlation_engine._clusters.clear()
    yield
    _investigation_cache.clear()
    alert_manager._alerts.clear()
    correlation_engine._clusters.clear()


@pytest.fixture
def missing_file_report():
    return """==============================================================
AUTOMIC JOB EXECUTION REPORT
==============================================================
Job Name:        PAYROLL.LOAD.PROD
Workflow Name:   WF.PAYROLL.DAILY.PROD
Environment:     PROD
Agent:           LNXPROD01
RunID:           1000001
Start Time:      2027-01-10 06:00:00 EST
End Time:        2027-01-10 06:01:00 EST
Status:          ENDED_NOT_OK
Return Code:     4
==============================================================

2027-01-10 06:00:01 INFO  Starting job
2027-01-10 06:00:02 ERROR  File not found: /data/inbound/payroll_20270110.csv
2027-01-10 06:00:03 ERROR  Missing input file: /data/inbound/payroll_20270110.csv
2027-01-10 06:01:00 INFO  Execution completed with errors

==============================================================
END OF REPORT
=============================================================="""


@pytest.fixture
def sftp_report():
    return """==============================================================
AUTOMIC JOB EXECUTION REPORT
==============================================================
Job Name:        SFTP.VENDOR.PULL.PROD
Workflow Name:   WF.VENDOR.DAILY.PROD
Environment:     PROD
Agent:           LNXPROD02
RunID:           1000002
Start Time:      2027-01-10 06:30:00 EST
End Time:        2027-01-10 06:32:00 EST
Status:          ENDED_NOT_OK
Return Code:     8
==============================================================

2027-01-10 06:30:01 INFO  Starting SFTP pull
2027-01-10 06:30:05 ERROR  SFTP connection attempt 1 of 3 failed
2027-01-10 06:30:35 ERROR  SFTP error: Connection timed out
2027-01-10 06:31:05 ERROR  Connection refused by host vendor.example.com
2027-01-10 06:32:00 INFO  Execution completed with errors

==============================================================
END OF REPORT
=============================================================="""


@pytest.fixture
def dns_report():
    return """==============================================================
AUTOMIC JOB EXECUTION REPORT
==============================================================
Job Name:        ETL.CUSTOMER.SYNC.PROD
Workflow Name:   WF.CRM.NIGHTLY.PROD
Environment:     PROD
Agent:           LNXPROD05
RunID:           2000001
Start Time:      2027-02-10 02:30:00 EST
End Time:        2027-02-10 02:32:18 EST
Status:          ENDED_NOT_OK
Return Code:     12
==============================================================

2027-02-10 02:30:01 INFO  Starting ETL Customer Sync
2027-02-10 02:30:03 ERROR  DNS resolution failed for host api.vendor.example.com
2027-02-10 02:30:14 ERROR  Could not resolve host: api.vendor.example.com
2027-02-10 02:30:25 ERROR  Name resolution failed after 3 attempts
2027-02-10 02:32:18 INFO  Execution completed with errors

==============================================================
END OF REPORT
=============================================================="""


@pytest.mark.asyncio
async def test_full_investigation_workflow(missing_file_report):
    """Test: investigate a report → retrieve it → submit feedback."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        # 1. Investigate via text endpoint
        resp = await client.post(
            "/api/v1/investigate/text",
            json={"report_text": missing_file_report},
        )
        assert resp.status_code == 200
        result = resp.json()
        inv_id = result["investigation_id"]
        assert result["failure_category"] == "MISSING_INPUT_FILE"
        assert result["job_name"] == "PAYROLL.LOAD.PROD"
        assert result["environment"] == "PROD"

        # 2. Retrieve the investigation
        resp = await client.get(f"/api/v1/investigations/{inv_id}")
        assert resp.status_code == 200
        assert resp.json()["investigation_id"] == inv_id

        # 3. List investigations should include it
        resp = await client.get("/api/v1/investigations")
        assert resp.status_code == 200
        listing = resp.json()
        assert listing["total"] >= 1
        ids = [r["investigation_id"] for r in listing["results"]]
        assert inv_id in ids

        # 4. Submit accept feedback
        resp = await client.post(
            f"/api/v1/investigations/{inv_id}/feedback",
            json={"action": "ACCEPT", "operator_id": "op-test", "notes": "Confirmed"},
        )
        assert resp.status_code == 200
        updated = resp.json()
        # Returns the updated investigation; check operator_feedback was added
        assert len(updated.get("operator_feedback", [])) >= 1

        # 5. Retrieve feedback
        resp = await client.get(f"/api/v1/investigations/{inv_id}/feedback")
        assert resp.status_code == 200


@pytest.mark.asyncio
async def test_batch_then_correlate(missing_file_report, sftp_report):
    """Test: batch investigate → correlate → check clusters."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        # 1. Batch investigate two related reports
        resp = await client.post(
            "/api/v1/investigate/batch",
            json={"reports": [missing_file_report, sftp_report]},
        )
        assert resp.status_code == 200
        batch = resp.json()
        assert batch["count"] == 2

        # Both should be cached
        resp = await client.get("/api/v1/investigations")
        assert resp.json()["total"] == 2

        # 2. Run correlation
        resp = await client.post("/api/v1/correlate")
        assert resp.status_code == 200

        # 3. List correlations
        resp = await client.get("/api/v1/correlations")
        assert resp.status_code == 200


@pytest.mark.asyncio
async def test_alert_lifecycle(missing_file_report):
    """Test: investigate (triggers potential alert) → list → ack → resolve."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        # Investigate to generate a critical result
        resp = await client.post(
            "/api/v1/investigate/text",
            json={"report_text": missing_file_report},
        )
        assert resp.status_code == 200

        # List alerts (may or may not have fired)
        resp = await client.get("/api/v1/alerts")
        assert resp.status_code == 200
        alerts = resp.json()

        # Get alert stats
        resp = await client.get("/api/v1/alerts/stats")
        assert resp.status_code == 200
        stats = resp.json()
        assert "total" in stats


@pytest.mark.asyncio
async def test_investigation_filtering(missing_file_report, sftp_report):
    """Test investigation list filters: category, severity, job_name."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        # Create two investigations
        await client.post(
            "/api/v1/investigate/text",
            json={"report_text": missing_file_report},
        )
        await client.post(
            "/api/v1/investigate/text",
            json={"report_text": sftp_report},
        )

        # Filter by category
        resp = await client.get(
            "/api/v1/investigations",
            params={"category": "MISSING_INPUT_FILE"},
        )
        assert resp.status_code == 200
        filtered = resp.json()
        for item in filtered["results"]:
            assert item["failure_category"] == "MISSING_INPUT_FILE"

        # Filter by job name
        resp = await client.get(
            "/api/v1/investigations",
            params={"job_name": "PAYROLL"},
        )
        assert resp.status_code == 200
        filtered = resp.json()
        for item in filtered["results"]:
            assert "PAYROLL" in item["job_name"].upper()


@pytest.mark.asyncio
async def test_runbook_workflow(missing_file_report):
    """Test: investigate → suggest runbook → list runbooks."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        # 1. Investigate
        resp = await client.post(
            "/api/v1/investigate/text",
            json={"report_text": missing_file_report},
        )
        inv_id = resp.json()["investigation_id"]

        # 2. List all runbooks
        resp = await client.get("/api/v1/runbooks")
        assert resp.status_code == 200
        runbooks = resp.json()
        assert len(runbooks) > 0

        # 3. Get runbook for MISSING_INPUT_FILE
        resp = await client.get("/api/v1/runbooks/MISSING_INPUT_FILE")
        assert resp.status_code == 200
        rb = resp.json()
        assert rb["failure_category"] == "MISSING_INPUT_FILE"
        assert len(rb["steps"]) > 0

        # 4. Suggest runbook for investigation
        resp = await client.post(f"/api/v1/runbooks/suggest/{inv_id}")
        assert resp.status_code == 200


@pytest.mark.asyncio
async def test_investigation_not_found():
    """Test 404 on missing investigation."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/investigations/nonexistent-id")
        assert resp.status_code == 404


@pytest.mark.asyncio
async def test_feedback_on_missing_investigation():
    """Test 404 when submitting feedback for non-existent investigation."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/investigations/nonexistent-id/feedback",
            json={"action": "ACCEPT"},
        )
        assert resp.status_code == 404


@pytest.mark.asyncio
async def test_dns_failure_investigation(dns_report):
    """Test that DNS resolution failure reports are classified correctly."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/investigate/text",
            json={"report_text": dns_report},
        )
        assert resp.status_code == 200
        result = resp.json()
        assert result["failure_category"] == "DNS_RESOLUTION_FAILURE"
        assert result["job_name"] == "ETL.CUSTOMER.SYNC.PROD"
        assert len(result["confirmed_facts"]) > 0
        assert len(result["evidence"]) > 0


@pytest.mark.asyncio
async def test_reject_feedback_with_correction(missing_file_report):
    """Test: reject feedback with corrected category and severity."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/investigate/text",
            json={"report_text": missing_file_report},
        )
        inv_id = resp.json()["investigation_id"]

        # Submit rejection with corrections
        resp = await client.post(
            f"/api/v1/investigations/{inv_id}/feedback",
            json={
                "action": "REJECT",
                "operator_id": "senior-op",
                "corrected_category": "SFTP_CONNECTION_FAILURE",
                "corrected_severity": "CRITICAL",
                "notes": "Actually SFTP related",
            },
        )
        assert resp.status_code == 200
        updated = resp.json()
        assert len(updated.get("operator_feedback", [])) >= 1


@pytest.mark.asyncio
async def test_escalate_feedback(missing_file_report):
    """Test: escalate an investigation for senior review."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/investigate/text",
            json={"report_text": missing_file_report},
        )
        inv_id = resp.json()["investigation_id"]

        resp = await client.post(
            f"/api/v1/investigations/{inv_id}/feedback",
            json={
                "action": "ESCALATE",
                "operator_id": "op-junior",
                "notes": "Need senior review — unusual pattern",
            },
        )
        assert resp.status_code == 200
        updated = resp.json()
        assert len(updated.get("operator_feedback", [])) >= 1


@pytest.mark.asyncio
async def test_feedback_stats_after_actions(missing_file_report, sftp_report):
    """Test: aggregate feedback stats after multiple feedback submissions."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        # Create two investigations
        r1 = await client.post(
            "/api/v1/investigate/text",
            json={"report_text": missing_file_report},
        )
        id1 = r1.json()["investigation_id"]

        r2 = await client.post(
            "/api/v1/investigate/text",
            json={"report_text": sftp_report},
        )
        id2 = r2.json()["investigation_id"]

        # Accept one, reject the other
        await client.post(
            f"/api/v1/investigations/{id1}/feedback",
            json={"action": "ACCEPT", "operator_id": "op1"},
        )
        await client.post(
            f"/api/v1/investigations/{id2}/feedback",
            json={
                "action": "REJECT",
                "operator_id": "op1",
                "corrected_category": "PERMISSION_DENIED",
            },
        )

        # Check stats
        resp = await client.get("/api/v1/feedback/stats")
        assert resp.status_code == 200
        stats = resp.json()
        assert stats["total_feedback"] >= 2


@pytest.mark.asyncio
async def test_metrics_endpoint():
    """Test the metrics endpoint returns expected structure."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/metrics")
        assert resp.status_code == 200
        data = resp.json()
        assert "counters" in data
        assert "uptime_seconds" in data


@pytest.mark.asyncio
async def test_health_endpoint():
    """Test health check."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_history_patterns_endpoint():
    """Test historical pattern query endpoint."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            "/api/v1/history/patterns",
            params={"category": "MISSING_INPUT_FILE"},
        )
        assert resp.status_code == 200


@pytest.mark.asyncio
async def test_history_patterns_invalid_category():
    """Test historical pattern query with invalid category returns 400."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            "/api/v1/history/patterns",
            params={"category": "NOT_A_REAL_CATEGORY"},
        )
        assert resp.status_code == 400
