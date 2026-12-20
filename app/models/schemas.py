"""Core data schemas for OpsPilot AI investigations.

Schema version: 1.0
All investigation outputs conform to these Pydantic models.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class FailureCategory(str, Enum):
    MISSING_INPUT_FILE = "MISSING_INPUT_FILE"
    SFTP_CONNECTION_FAILURE = "SFTP_CONNECTION_FAILURE"
    DNS_RESOLUTION_FAILURE = "DNS_RESOLUTION_FAILURE"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    JOB_TIMEOUT = "JOB_TIMEOUT"
    PEOPLESOFT_AE_FAILURE = "PEOPLESOFT_AE_FAILURE"
    UNKNOWN = "UNKNOWN"
    SUCCESS = "SUCCESS"


class Severity(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFORMATIONAL = "INFORMATIONAL"
    UNASSESSED = "UNASSESSED"


class AnalysisMode(str, Enum):
    RULES_ONLY = "RULES_ONLY"
    RULES_AND_LOCAL_LLM = "RULES_AND_LOCAL_LLM"


class AssessmentLevel(str, Enum):
    CONFIRMED = "CONFIRMED"
    PROBABLE = "PROBABLE"
    POSSIBLE = "POSSIBLE"
    CONTRADICTED = "CONTRADICTED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class ConfidenceLevel(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class RecoveryReadiness(str, Enum):
    READY = "READY"
    NOT_ESTABLISHED = "NOT_ESTABLISHED"
    BLOCKED = "BLOCKED"


class InvestigationStatus(str, Enum):
    IN_PROGRESS = "IN_PROGRESS"
    AWAITING_OPERATOR_REVIEW = "AWAITING_OPERATOR_REVIEW"
    CLOSED = "CLOSED"
    ESCALATED = "ESCALATED"


class EvidenceSourceType(str, Enum):
    ORIGINAL_REPORT = "ORIGINAL_REPORT"
    EXECUTION_METADATA = "EXECUTION_METADATA"
    WORKFLOW_DEPENDENCY = "WORKFLOW_DEPENDENCY"
    DIAGNOSTIC_TOOL = "DIAGNOSTIC_TOOL"
    HISTORICAL_INCIDENT = "HISTORICAL_INCIDENT"
    APPROVED_RUNBOOK = "APPROVED_RUNBOOK"
    OPERATOR_CONFIRMATION = "OPERATOR_CONFIRMATION"


class ToolExecutionStatus(str, Enum):
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    TIMEOUT = "TIMEOUT"
    NOT_PERFORMED = "NOT_PERFORMED"
    UNAVAILABLE = "UNAVAILABLE"


class Evidence(BaseModel):
    """A single piece of evidence collected during investigation."""

    id: str = Field(description="Unique evidence identifier, e.g. E001")
    source: EvidenceSourceType
    source_identifier: Optional[str] = Field(
        default=None, description="File name, tool name, or document ID"
    )
    environment: Optional[str] = None
    execution_id: Optional[str] = None
    observation: str = Field(description="Sanitized observation text")
    line_number: Optional[int] = Field(default=None, description="Line in original report")
    tool_name: Optional[str] = None
    tool_status: Optional[ToolExecutionStatus] = None
    observed_timestamp: Optional[datetime] = None
    collected_timestamp: Optional[datetime] = None
    timezone: Optional[str] = None
    data_freshness: Optional[str] = None
    content_hash: Optional[str] = None


class ConfirmedFact(BaseModel):
    """A factual claim supported by specific evidence."""

    claim: str
    evidence_ids: list[str] = Field(default_factory=list)


class Hypothesis(BaseModel):
    """A root cause hypothesis with supporting and contradictory evidence."""

    cause: str
    assessment: AssessmentLevel
    supporting_evidence: list[str] = Field(default_factory=list)
    contradictory_evidence: list[str] = Field(default_factory=list)
    explanation: Optional[str] = None


class ConfidenceAssessment(BaseModel):
    """Confidence levels for different aspects of the investigation."""

    classification: ConfidenceLevel
    root_cause: ConfidenceLevel
    observed_condition: Optional[ConfidenceLevel] = None
    recovery_readiness: Optional[ConfidenceLevel] = None


class InvestigationResult(BaseModel):
    """Complete investigation output conforming to schema version 1.0."""

    schema_version: str = "1.0"
    incident_id: Optional[str] = None
    investigation_id: str
    job_name: Optional[str] = None
    workflow_name: Optional[str] = None
    environment: Optional[str] = None
    execution_id: Optional[str] = None
    failure_timestamp: Optional[datetime] = None
    execution_status: str = "FAILED"
    failure_category: FailureCategory
    severity: Severity = Severity.UNASSESSED
    analysis_mode: AnalysisMode = AnalysisMode.RULES_ONLY
    confirmed_facts: list[ConfirmedFact] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    confirmed_root_cause: Optional[str] = None
    missing_evidence: list[str] = Field(default_factory=list)
    confidence: ConfidenceAssessment
    recommended_checks: list[str] = Field(default_factory=list)
    recovery_readiness: RecoveryReadiness = RecoveryReadiness.NOT_ESTABLISHED
    approval_required: bool = True
    actions_executed: list[str] = Field(default_factory=list)
    status: InvestigationStatus = InvestigationStatus.AWAITING_OPERATOR_REVIEW
    report_summary: Optional[str] = None
    created_at: Optional[datetime] = None
    operator_feedback: list["OperatorFeedback"] = Field(
        default_factory=list, description="Operator feedback history"
    )


class FeedbackAction(str, Enum):
    ACCEPT = "ACCEPT"
    REJECT = "REJECT"
    MODIFY = "MODIFY"
    ESCALATE = "ESCALATE"


class OperatorFeedback(BaseModel):
    """Operator feedback on an investigation result."""

    feedback_id: str = Field(description="Unique feedback identifier")
    investigation_id: str = Field(description="Investigation this feedback applies to")
    action: FeedbackAction
    operator_id: Optional[str] = Field(
        default=None, description="Operator identifier"
    )
    corrected_category: Optional[FailureCategory] = Field(
        default=None, description="Corrected failure category (for REJECT/MODIFY)"
    )
    corrected_severity: Optional[Severity] = Field(
        default=None, description="Corrected severity (for MODIFY)"
    )
    corrected_root_cause: Optional[str] = Field(
        default=None, description="Corrected root cause explanation"
    )
    additional_recommendations: list[str] = Field(
        default_factory=list, description="Extra recommendations from operator"
    )
    notes: Optional[str] = Field(
        default=None, description="Free-text operator notes"
    )
    created_at: Optional[datetime] = None
