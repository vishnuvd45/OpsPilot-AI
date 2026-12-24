"""Alert integration service — Phase 3.

Generates structured alerts from investigation results based on
configurable severity thresholds and conditions. Alerts are stored
for delivery via webhooks, email, or external integrations.

Phase 3 scope (read-only, no production actions):
- Alert generation based on severity, recurrence, and correlation
- Alert lifecycle: OPEN → ACKNOWLEDGED → RESOLVED
- Alert suppression for duplicate/flapping conditions
- Structured alert output for external consumption (JSON)

No external webhook calls are made — alerts are stored and served
via API for external systems to poll or for the Streamlit dashboard.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from app.models.schemas import InvestigationResult, Severity

logger = logging.getLogger(__name__)

DEFAULT_ALERT_PATH = Path("data/alerts.json")


class AlertSeverity(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"


class AlertStatus(str, Enum):
    OPEN = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"
    SUPPRESSED = "SUPPRESSED"


class AlertType(str, Enum):
    INVESTIGATION_FAILURE = "INVESTIGATION_FAILURE"
    RECURRING_FAILURE = "RECURRING_FAILURE"
    CORRELATED_INCIDENT = "CORRELATED_INCIDENT"
    SEVERITY_ESCALATION = "SEVERITY_ESCALATION"


class AlertRule(BaseModel):
    """A rule that defines when to generate an alert."""

    rule_id: str
    name: str
    description: str = ""
    enabled: bool = True
    alert_type: AlertType
    min_severity: Severity = Severity.HIGH
    suppress_duration_minutes: int = Field(
        default=30,
        description="Suppress duplicate alerts for this many minutes",
    )


class Alert(BaseModel):
    """A generated alert."""

    alert_id: str
    alert_type: AlertType
    severity: AlertSeverity
    status: AlertStatus = AlertStatus.OPEN
    title: str
    description: str
    investigation_ids: list[str] = Field(default_factory=list)
    correlation_cluster_id: Optional[str] = None
    job_name: Optional[str] = None
    environment: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    acknowledged_by: Optional[str] = None
    resolved_at: Optional[datetime] = None
    suppressed_until: Optional[datetime] = None
    metadata: dict = Field(default_factory=dict)


# Default alert rules
DEFAULT_RULES: list[AlertRule] = [
    AlertRule(
        rule_id="RULE-001",
        name="Critical/High Failure",
        description="Alert on CRITICAL or HIGH severity investigations",
        alert_type=AlertType.INVESTIGATION_FAILURE,
        min_severity=Severity.HIGH,
        suppress_duration_minutes=30,
    ),
    AlertRule(
        rule_id="RULE-002",
        name="Recurring Failure",
        description="Alert when a job fails 3+ times",
        alert_type=AlertType.RECURRING_FAILURE,
        min_severity=Severity.MEDIUM,
        suppress_duration_minutes=60,
    ),
    AlertRule(
        rule_id="RULE-003",
        name="Correlated Incident",
        description="Alert when multiple related failures are detected",
        alert_type=AlertType.CORRELATED_INCIDENT,
        min_severity=Severity.MEDIUM,
        suppress_duration_minutes=60,
    ),
]


_SEVERITY_RANK = {
    Severity.CRITICAL: 0,
    Severity.HIGH: 1,
    Severity.MEDIUM: 2,
    Severity.LOW: 3,
    Severity.INFORMATIONAL: 4,
    Severity.UNASSESSED: 5,
}


def _investigation_severity_meets(inv_severity: Severity, min_severity: Severity) -> bool:
    """Check if an investigation's severity meets or exceeds the minimum."""
    return _SEVERITY_RANK.get(inv_severity, 5) <= _SEVERITY_RANK.get(min_severity, 5)


def _map_severity(inv_severity: Severity) -> AlertSeverity:
    """Map investigation severity to alert severity."""
    mapping = {
        Severity.CRITICAL: AlertSeverity.CRITICAL,
        Severity.HIGH: AlertSeverity.HIGH,
        Severity.MEDIUM: AlertSeverity.MEDIUM,
        Severity.LOW: AlertSeverity.LOW,
        Severity.INFORMATIONAL: AlertSeverity.INFO,
        Severity.UNASSESSED: AlertSeverity.INFO,
    }
    return mapping.get(inv_severity, AlertSeverity.INFO)


class AlertManager:
    """Manages alert generation, lifecycle, and suppression."""

    def __init__(
        self,
        path: Optional[Path] = None,
        rules: Optional[list[AlertRule]] = None,
    ):
        self._path = path or DEFAULT_ALERT_PATH
        self._rules = rules if rules is not None else list(DEFAULT_RULES)
        self._alerts: list[dict] = []
        self._load()

    def _load(self) -> None:
        if self._path.exists():
            try:
                with open(self._path, encoding="utf-8") as f:
                    data = json.load(f)
                self._alerts = data if isinstance(data, list) else []
            except (json.JSONDecodeError, OSError):
                logger.warning("Could not load alerts from %s — starting fresh", self._path)
                self._alerts = []
        else:
            self._alerts = []

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(self._alerts, f, indent=2, default=str)

    def _is_suppressed(self, alert_type: AlertType, job_name: Optional[str], rule: AlertRule) -> bool:
        """Check if an alert of this type/job is currently suppressed."""
        now = datetime.now(timezone.utc)
        for existing in self._alerts:
            if (
                existing.get("alert_type") == alert_type.value
                and existing.get("job_name") == job_name
                and existing.get("status") != AlertStatus.RESOLVED.value
            ):
                created = _parse_dt(existing.get("created_at"))
                if created:
                    suppress_until = created + timedelta(minutes=rule.suppress_duration_minutes)
                    if now < suppress_until:
                        return True
        return False

    def evaluate_investigation(self, result: InvestigationResult) -> list[Alert]:
        """Evaluate an investigation result against all rules and generate alerts."""
        generated: list[Alert] = []
        now = datetime.now(timezone.utc)

        for rule in self._rules:
            if not rule.enabled:
                continue

            if rule.alert_type == AlertType.INVESTIGATION_FAILURE:
                if _investigation_severity_meets(result.severity, rule.min_severity):
                    if self._is_suppressed(rule.alert_type, result.job_name, rule):
                        continue

                    alert = Alert(
                        alert_id=f"ALR-{uuid.uuid4().hex[:8]}",
                        alert_type=rule.alert_type,
                        severity=_map_severity(result.severity),
                        title=f"{result.severity.value} failure: {result.job_name or 'Unknown job'}",
                        description=(
                            f"Investigation {result.investigation_id} detected a "
                            f"{result.failure_category.value} failure with "
                            f"{result.severity.value} severity."
                        ),
                        investigation_ids=[result.investigation_id],
                        job_name=result.job_name,
                        environment=result.environment,
                        created_at=now,
                        metadata={
                            "failure_category": result.failure_category.value,
                            "rule_id": rule.rule_id,
                        },
                    )
                    generated.append(alert)

        # Store generated alerts
        for alert in generated:
            self._alerts.append(alert.model_dump(mode="json"))
        if generated:
            self._save()

        return generated

    def evaluate_recurrence(
        self,
        job_name: str,
        failure_count: int,
        latest_investigation_id: str,
        severity: Severity = Severity.MEDIUM,
    ) -> Optional[Alert]:
        """Generate an alert for recurring failures (3+ occurrences)."""
        if failure_count < 3:
            return None

        rule = next(
            (r for r in self._rules if r.alert_type == AlertType.RECURRING_FAILURE and r.enabled),
            None,
        )
        if rule is None:
            return None

        if not _investigation_severity_meets(severity, rule.min_severity):
            return None

        if self._is_suppressed(rule.alert_type, job_name, rule):
            return None

        now = datetime.now(timezone.utc)
        alert = Alert(
            alert_id=f"ALR-{uuid.uuid4().hex[:8]}",
            alert_type=AlertType.RECURRING_FAILURE,
            severity=AlertSeverity.HIGH,
            title=f"Recurring failure: {job_name} ({failure_count} occurrences)",
            description=(
                f"Job '{job_name}' has failed {failure_count} times. "
                f"This may indicate a systemic issue requiring attention."
            ),
            investigation_ids=[latest_investigation_id],
            job_name=job_name,
            created_at=now,
            metadata={
                "failure_count": failure_count,
                "rule_id": rule.rule_id,
            },
        )
        self._alerts.append(alert.model_dump(mode="json"))
        self._save()
        return alert

    def evaluate_correlation(
        self,
        cluster_id: str,
        investigation_ids: list[str],
        max_severity: str,
        summary: str,
        environments: list[str],
    ) -> Optional[Alert]:
        """Generate an alert for a correlated incident cluster."""
        rule = next(
            (r for r in self._rules if r.alert_type == AlertType.CORRELATED_INCIDENT and r.enabled),
            None,
        )
        if rule is None:
            return None

        if self._is_suppressed(rule.alert_type, None, rule):
            return None

        now = datetime.now(timezone.utc)
        alert_severity = _map_severity_str(max_severity)

        alert = Alert(
            alert_id=f"ALR-{uuid.uuid4().hex[:8]}",
            alert_type=AlertType.CORRELATED_INCIDENT,
            severity=alert_severity,
            title=f"Correlated incident: {len(investigation_ids)} related failures",
            description=summary,
            investigation_ids=investigation_ids,
            correlation_cluster_id=cluster_id,
            environment=environments[0] if environments else None,
            created_at=now,
            metadata={
                "cluster_id": cluster_id,
                "environments": environments,
                "rule_id": rule.rule_id,
            },
        )
        self._alerts.append(alert.model_dump(mode="json"))
        self._save()
        return alert

    # ------------------------------------------------------------------
    # Alert lifecycle
    # ------------------------------------------------------------------

    def acknowledge(self, alert_id: str, operator_id: Optional[str] = None) -> Optional[dict]:
        """Acknowledge an open alert."""
        for alert in self._alerts:
            if alert.get("alert_id") == alert_id:
                if alert.get("status") == AlertStatus.RESOLVED.value:
                    return None  # can't ack a resolved alert
                alert["status"] = AlertStatus.ACKNOWLEDGED.value
                alert["acknowledged_by"] = operator_id
                alert["updated_at"] = datetime.now(timezone.utc).isoformat()
                self._save()
                return alert
        return None

    def resolve(self, alert_id: str) -> Optional[dict]:
        """Resolve an alert."""
        for alert in self._alerts:
            if alert.get("alert_id") == alert_id:
                alert["status"] = AlertStatus.RESOLVED.value
                now = datetime.now(timezone.utc).isoformat()
                alert["resolved_at"] = now
                alert["updated_at"] = now
                self._save()
                return alert
        return None

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def get_alert(self, alert_id: str) -> Optional[dict]:
        for alert in self._alerts:
            if alert.get("alert_id") == alert_id:
                return alert
        return None

    def list_alerts(
        self,
        status: Optional[AlertStatus] = None,
        severity: Optional[AlertSeverity] = None,
        alert_type: Optional[AlertType] = None,
        limit: int = 50,
    ) -> list[dict]:
        """List alerts with optional filters."""
        result = list(self._alerts)
        if status:
            result = [a for a in result if a.get("status") == status.value]
        if severity:
            result = [a for a in result if a.get("severity") == severity.value]
        if alert_type:
            result = [a for a in result if a.get("alert_type") == alert_type.value]
        # Newest first
        result.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return result[:limit]

    def get_stats(self) -> dict:
        """Return alert statistics."""
        total = len(self._alerts)
        by_status: dict[str, int] = {}
        by_severity: dict[str, int] = {}
        by_type: dict[str, int] = {}
        for a in self._alerts:
            s = a.get("status", "UNKNOWN")
            by_status[s] = by_status.get(s, 0) + 1
            sev = a.get("severity", "UNKNOWN")
            by_severity[sev] = by_severity.get(sev, 0) + 1
            at = a.get("alert_type", "UNKNOWN")
            by_type[at] = by_type.get(at, 0) + 1

        return {
            "total": total,
            "by_status": by_status,
            "by_severity": by_severity,
            "by_type": by_type,
            "open_count": by_status.get(AlertStatus.OPEN.value, 0),
        }

    def count(self) -> int:
        return len(self._alerts)

    def clear(self) -> None:
        self._alerts = []
        self._save()


def _map_severity_str(sev_str: str) -> AlertSeverity:
    mapping = {
        "CRITICAL": AlertSeverity.CRITICAL,
        "HIGH": AlertSeverity.HIGH,
        "MEDIUM": AlertSeverity.MEDIUM,
        "LOW": AlertSeverity.LOW,
        "INFORMATIONAL": AlertSeverity.INFO,
        "UNASSESSED": AlertSeverity.INFO,
    }
    return mapping.get(sev_str, AlertSeverity.INFO)


def _parse_dt(val) -> Optional[datetime]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val
    try:
        return datetime.fromisoformat(val)
    except (ValueError, TypeError):
        return None
