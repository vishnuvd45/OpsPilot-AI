"""Tests for the alert integration service — Phase 3."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.models.schemas import (
    ConfidenceAssessment,
    ConfidenceLevel,
    FailureCategory,
    InvestigationResult,
    InvestigationStatus,
    Severity,
)
from app.services.alerting import (
    Alert,
    AlertManager,
    AlertRule,
    AlertSeverity,
    AlertStatus,
    AlertType,
    _investigation_severity_meets,
    _map_severity,
)


def _make_result(
    inv_id: str = "INV-001",
    job_name: str = "JOB_PAYROLL_LOAD",
    environment: str = "PROD",
    severity: Severity = Severity.HIGH,
    category: FailureCategory = FailureCategory.MISSING_INPUT_FILE,
) -> InvestigationResult:
    return InvestigationResult(
        investigation_id=inv_id,
        job_name=job_name,
        environment=environment,
        severity=severity,
        failure_category=category,
        execution_status="FAILED",
        confidence=ConfidenceAssessment(
            classification=ConfidenceLevel.HIGH,
            root_cause=ConfidenceLevel.MEDIUM,
        ),
        created_at=datetime.now(timezone.utc),
    )


@pytest.fixture
def manager(tmp_path):
    return AlertManager(path=tmp_path / "alerts.json")


# ------------------------------------------------------------------
# Severity helpers
# ------------------------------------------------------------------


class TestSeverityHelpers:
    def test_critical_meets_high(self):
        assert _investigation_severity_meets(Severity.CRITICAL, Severity.HIGH) is True

    def test_high_meets_high(self):
        assert _investigation_severity_meets(Severity.HIGH, Severity.HIGH) is True

    def test_medium_does_not_meet_high(self):
        assert _investigation_severity_meets(Severity.MEDIUM, Severity.HIGH) is False

    def test_low_does_not_meet_medium(self):
        assert _investigation_severity_meets(Severity.LOW, Severity.MEDIUM) is False

    def test_map_severity(self):
        assert _map_severity(Severity.CRITICAL) == AlertSeverity.CRITICAL
        assert _map_severity(Severity.HIGH) == AlertSeverity.HIGH
        assert _map_severity(Severity.INFORMATIONAL) == AlertSeverity.INFO
        assert _map_severity(Severity.UNASSESSED) == AlertSeverity.INFO


# ------------------------------------------------------------------
# Investigation alert generation
# ------------------------------------------------------------------


class TestInvestigationAlerts:
    def test_high_severity_generates_alert(self, manager):
        result = _make_result(severity=Severity.HIGH)
        alerts = manager.evaluate_investigation(result)
        assert len(alerts) == 1
        assert alerts[0].alert_type == AlertType.INVESTIGATION_FAILURE
        assert alerts[0].severity == AlertSeverity.HIGH
        assert result.investigation_id in alerts[0].investigation_ids

    def test_critical_severity_generates_alert(self, manager):
        result = _make_result(severity=Severity.CRITICAL)
        alerts = manager.evaluate_investigation(result)
        assert len(alerts) == 1
        assert alerts[0].severity == AlertSeverity.CRITICAL

    def test_medium_severity_no_alert(self, manager):
        result = _make_result(severity=Severity.MEDIUM)
        alerts = manager.evaluate_investigation(result)
        assert len(alerts) == 0

    def test_low_severity_no_alert(self, manager):
        result = _make_result(severity=Severity.LOW)
        alerts = manager.evaluate_investigation(result)
        assert len(alerts) == 0

    def test_alert_contains_job_info(self, manager):
        result = _make_result(job_name="PAYROLL_DAILY", environment="PROD")
        alerts = manager.evaluate_investigation(result)
        assert alerts[0].job_name == "PAYROLL_DAILY"
        assert alerts[0].environment == "PROD"

    def test_alert_title_format(self, manager):
        result = _make_result(job_name="JOB_X", severity=Severity.HIGH)
        alerts = manager.evaluate_investigation(result)
        assert "HIGH" in alerts[0].title
        assert "JOB_X" in alerts[0].title


# ------------------------------------------------------------------
# Suppression
# ------------------------------------------------------------------


class TestSuppression:
    def test_duplicate_alert_suppressed(self, manager):
        result = _make_result()
        alerts1 = manager.evaluate_investigation(result)
        assert len(alerts1) == 1

        # Same investigation type + job → suppressed
        result2 = _make_result(inv_id="INV-002")
        alerts2 = manager.evaluate_investigation(result2)
        assert len(alerts2) == 0

    def test_different_job_not_suppressed(self, manager):
        result1 = _make_result(job_name="JOB_A")
        manager.evaluate_investigation(result1)

        result2 = _make_result(inv_id="INV-002", job_name="JOB_B")
        alerts = manager.evaluate_investigation(result2)
        assert len(alerts) == 1


# ------------------------------------------------------------------
# Recurrence alerts
# ------------------------------------------------------------------


class TestRecurrenceAlerts:
    def test_three_failures_generates_alert(self, manager):
        alert = manager.evaluate_recurrence(
            job_name="JOB_PAYROLL",
            failure_count=3,
            latest_investigation_id="INV-003",
        )
        assert alert is not None
        assert alert.alert_type == AlertType.RECURRING_FAILURE
        assert "3" in alert.description

    def test_two_failures_no_alert(self, manager):
        alert = manager.evaluate_recurrence(
            job_name="JOB_PAYROLL",
            failure_count=2,
            latest_investigation_id="INV-002",
        )
        assert alert is None

    def test_five_failures_alert(self, manager):
        alert = manager.evaluate_recurrence(
            job_name="JOB_X",
            failure_count=5,
            latest_investigation_id="INV-005",
        )
        assert alert is not None
        assert "5" in alert.description

    def test_recurrence_suppressed(self, manager):
        manager.evaluate_recurrence("JOB_A", 3, "INV-001")
        alert2 = manager.evaluate_recurrence("JOB_A", 4, "INV-002")
        assert alert2 is None  # suppressed


# ------------------------------------------------------------------
# Correlation alerts
# ------------------------------------------------------------------


class TestCorrelationAlerts:
    def test_generates_correlation_alert(self, manager):
        alert = manager.evaluate_correlation(
            cluster_id="COR-abc123",
            investigation_ids=["INV-001", "INV-002", "INV-003"],
            max_severity="HIGH",
            summary="3 related failures in PROD",
            environments=["PROD"],
        )
        assert alert is not None
        assert alert.alert_type == AlertType.CORRELATED_INCIDENT
        assert alert.correlation_cluster_id == "COR-abc123"
        assert len(alert.investigation_ids) == 3


# ------------------------------------------------------------------
# Alert lifecycle
# ------------------------------------------------------------------


class TestAlertLifecycle:
    def test_acknowledge_alert(self, manager):
        result = _make_result()
        alerts = manager.evaluate_investigation(result)
        alert_id = alerts[0].alert_id

        updated = manager.acknowledge(alert_id, operator_id="ops-user-1")
        assert updated is not None
        assert updated["status"] == AlertStatus.ACKNOWLEDGED.value
        assert updated["acknowledged_by"] == "ops-user-1"

    def test_resolve_alert(self, manager):
        result = _make_result()
        alerts = manager.evaluate_investigation(result)
        alert_id = alerts[0].alert_id

        resolved = manager.resolve(alert_id)
        assert resolved is not None
        assert resolved["status"] == AlertStatus.RESOLVED.value
        assert resolved["resolved_at"] is not None

    def test_acknowledge_nonexistent(self, manager):
        assert manager.acknowledge("ALR-nonexistent") is None

    def test_resolve_nonexistent(self, manager):
        assert manager.resolve("ALR-nonexistent") is None

    def test_cannot_ack_resolved(self, manager):
        result = _make_result()
        alerts = manager.evaluate_investigation(result)
        alert_id = alerts[0].alert_id
        manager.resolve(alert_id)
        assert manager.acknowledge(alert_id) is None


# ------------------------------------------------------------------
# Queries
# ------------------------------------------------------------------


class TestAlertQueries:
    def test_list_alerts(self, manager):
        manager.evaluate_investigation(_make_result(inv_id="INV-001"))
        manager.evaluate_investigation(_make_result(inv_id="INV-002", job_name="JOB_B"))
        alerts = manager.list_alerts()
        assert len(alerts) == 2

    def test_filter_by_status(self, manager):
        alerts = manager.evaluate_investigation(_make_result())
        manager.resolve(alerts[0].alert_id)
        manager.evaluate_investigation(_make_result(inv_id="INV-002", job_name="JOB_B"))

        open_alerts = manager.list_alerts(status=AlertStatus.OPEN)
        assert len(open_alerts) == 1
        resolved_alerts = manager.list_alerts(status=AlertStatus.RESOLVED)
        assert len(resolved_alerts) == 1

    def test_get_alert(self, manager):
        alerts = manager.evaluate_investigation(_make_result())
        found = manager.get_alert(alerts[0].alert_id)
        assert found is not None
        assert found["alert_id"] == alerts[0].alert_id

    def test_get_alert_not_found(self, manager):
        assert manager.get_alert("ALR-nope") is None

    def test_stats(self, manager):
        manager.evaluate_investigation(_make_result(inv_id="INV-001"))
        manager.evaluate_investigation(_make_result(inv_id="INV-002", job_name="JOB_B"))
        stats = manager.get_stats()
        assert stats["total"] == 2
        assert stats["open_count"] == 2
        assert AlertStatus.OPEN.value in stats["by_status"]

    def test_limit(self, manager):
        for i in range(5):
            manager.evaluate_investigation(
                _make_result(inv_id=f"INV-{i:03d}", job_name=f"JOB_{i}")
            )
        assert len(manager.list_alerts(limit=3)) == 3


# ------------------------------------------------------------------
# Persistence
# ------------------------------------------------------------------


class TestPersistence:
    def test_alerts_persist(self, tmp_path):
        path = tmp_path / "alerts.json"
        m1 = AlertManager(path=path)
        m1.evaluate_investigation(_make_result())
        assert m1.count() == 1

        m2 = AlertManager(path=path)
        assert m2.count() == 1

    def test_clear(self, manager):
        manager.evaluate_investigation(_make_result())
        assert manager.count() > 0
        manager.clear()
        assert manager.count() == 0


# ------------------------------------------------------------------
# Disabled rules
# ------------------------------------------------------------------


class TestDisabledRules:
    def test_disabled_rule_skipped(self, tmp_path):
        rules = [
            AlertRule(
                rule_id="RULE-X",
                name="Disabled rule",
                enabled=False,
                alert_type=AlertType.INVESTIGATION_FAILURE,
                min_severity=Severity.LOW,
            ),
        ]
        manager = AlertManager(path=tmp_path / "alerts.json", rules=rules)
        alerts = manager.evaluate_investigation(_make_result(severity=Severity.HIGH))
        assert len(alerts) == 0
