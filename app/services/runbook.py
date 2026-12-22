"""Runbook automation service — Phase 3.

Provides read-only runbook suggestions based on failure categories
and investigation results. Runbooks are structured step-by-step
procedures that operators can follow to diagnose and resolve issues.

Phase 3 scope: READ-ONLY suggestions only. No automated execution.
All actions require human review and manual execution.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from app.models.schemas import FailureCategory, InvestigationResult, Severity

logger = logging.getLogger(__name__)


@dataclass
class RunbookStep:
    """A single step in a runbook procedure."""

    step_number: int
    title: str
    description: str
    command: Optional[str] = None  # suggested command (not executed)
    expected_output: Optional[str] = None
    escalation_note: Optional[str] = None
    is_optional: bool = False

    def to_dict(self) -> dict:
        d = {
            "step_number": self.step_number,
            "title": self.title,
            "description": self.description,
            "is_optional": self.is_optional,
        }
        if self.command:
            d["command"] = self.command
        if self.expected_output:
            d["expected_output"] = self.expected_output
        if self.escalation_note:
            d["escalation_note"] = self.escalation_note
        return d


@dataclass
class Runbook:
    """A complete runbook for a failure category."""

    runbook_id: str
    title: str
    description: str
    failure_category: FailureCategory
    severity_applicable: list[Severity] = field(default_factory=list)
    steps: list[RunbookStep] = field(default_factory=list)
    estimated_time_minutes: int = 15
    requires_escalation: bool = False
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "runbook_id": self.runbook_id,
            "title": self.title,
            "description": self.description,
            "failure_category": self.failure_category.value,
            "severity_applicable": [s.value for s in self.severity_applicable],
            "steps": [s.to_dict() for s in self.steps],
            "estimated_time_minutes": self.estimated_time_minutes,
            "requires_escalation": self.requires_escalation,
            "tags": self.tags,
        }


@dataclass
class RunbookSuggestion:
    """A runbook suggestion for a specific investigation."""

    investigation_id: str
    runbook: Runbook
    relevance_score: float  # 0.0 to 1.0
    context_notes: list[str] = field(default_factory=list)
    generated_at: str = ""

    def __post_init__(self):
        if not self.generated_at:
            self.generated_at = datetime.now(timezone.utc).isoformat()

    def to_dict(self) -> dict:
        return {
            "investigation_id": self.investigation_id,
            "runbook": self.runbook.to_dict(),
            "relevance_score": self.relevance_score,
            "context_notes": self.context_notes,
            "generated_at": self.generated_at,
        }


# ---- Built-in Runbook Library ----

_RUNBOOKS: dict[FailureCategory, Runbook] = {}


def _build_runbook_library() -> None:
    """Build the static runbook library for all known failure categories."""

    _RUNBOOKS[FailureCategory.MISSING_INPUT_FILE] = Runbook(
        runbook_id="RB-001",
        title="Missing Input File Recovery",
        description="Steps to diagnose and resolve missing input file failures in batch jobs.",
        failure_category=FailureCategory.MISSING_INPUT_FILE,
        severity_applicable=[Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL],
        estimated_time_minutes=15,
        tags=["file", "input", "batch"],
        steps=[
            RunbookStep(
                step_number=1,
                title="Verify file path",
                description="Check whether the expected file path exists and is accessible.",
                command="ls -la /path/to/expected/file",
                expected_output="File listing or 'No such file or directory'",
            ),
            RunbookStep(
                step_number=2,
                title="Check upstream job status",
                description="Verify the job that produces this file completed successfully.",
                command="Check Automic/UC4 job history for the upstream producer job",
            ),
            RunbookStep(
                step_number=3,
                title="Check file transfer logs",
                description="If the file comes from an external source, review SFTP/FTP transfer logs.",
                command="grep 'filename' /var/log/sftp_transfers.log",
                is_optional=True,
            ),
            RunbookStep(
                step_number=4,
                title="Verify filesystem permissions",
                description="Ensure the service account has read permissions on the directory.",
                command="stat /path/to/directory",
            ),
            RunbookStep(
                step_number=5,
                title="Restart or re-trigger the job",
                description="Once the file is available, re-trigger the failed job from Automic.",
                escalation_note="If the upstream producer job also failed, escalate to the upstream team.",
            ),
        ],
    )

    _RUNBOOKS[FailureCategory.SFTP_CONNECTION_FAILURE] = Runbook(
        runbook_id="RB-002",
        title="SFTP Connection Failure Recovery",
        description="Steps to diagnose and resolve SFTP connection failures.",
        failure_category=FailureCategory.SFTP_CONNECTION_FAILURE,
        severity_applicable=[Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL],
        estimated_time_minutes=20,
        requires_escalation=True,
        tags=["sftp", "network", "connectivity"],
        steps=[
            RunbookStep(
                step_number=1,
                title="Test SFTP connectivity",
                description="Attempt a manual SFTP connection to the target host.",
                command="sftp -o ConnectTimeout=10 user@sftp.host.com",
                expected_output="Connected or connection refused/timeout",
            ),
            RunbookStep(
                step_number=2,
                title="Check DNS resolution",
                description="Verify the SFTP hostname resolves to an IP address.",
                command="nslookup sftp.host.com",
            ),
            RunbookStep(
                step_number=3,
                title="Check network path",
                description="Trace the network path and check for firewall blocks.",
                command="traceroute sftp.host.com",
            ),
            RunbookStep(
                step_number=4,
                title="Verify credentials",
                description="Check if SSH keys or passwords are valid and not expired.",
                command="ssh-keygen -lf ~/.ssh/id_rsa",
                is_optional=True,
            ),
            RunbookStep(
                step_number=5,
                title="Check remote host status",
                description="Contact the remote host administrator to verify the SFTP service is running.",
                escalation_note="Escalate to network team if firewall or routing issues are suspected.",
            ),
            RunbookStep(
                step_number=6,
                title="Retry the transfer",
                description="Once connectivity is restored, retry the failed transfer job.",
            ),
        ],
    )

    _RUNBOOKS[FailureCategory.DNS_RESOLUTION_FAILURE] = Runbook(
        runbook_id="RB-003",
        title="DNS Resolution Failure Recovery",
        description="Steps to diagnose and resolve DNS resolution failures.",
        failure_category=FailureCategory.DNS_RESOLUTION_FAILURE,
        severity_applicable=[Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL],
        estimated_time_minutes=15,
        requires_escalation=True,
        tags=["dns", "network", "resolution"],
        steps=[
            RunbookStep(
                step_number=1,
                title="Test DNS resolution",
                description="Try resolving the hostname from the affected server.",
                command="nslookup hostname.example.com",
            ),
            RunbookStep(
                step_number=2,
                title="Check /etc/resolv.conf",
                description="Verify DNS server configuration on the affected host.",
                command="cat /etc/resolv.conf",
            ),
            RunbookStep(
                step_number=3,
                title="Test alternate DNS servers",
                description="Try resolving against a known-good DNS server.",
                command="nslookup hostname.example.com 8.8.8.8",
            ),
            RunbookStep(
                step_number=4,
                title="Check DNS server health",
                description="Verify the configured DNS servers are responding.",
                escalation_note="Escalate to network/infrastructure team if DNS servers are down.",
            ),
            RunbookStep(
                step_number=5,
                title="Retry the job",
                description="Once DNS resolution is working, retry the failed job.",
            ),
        ],
    )

    _RUNBOOKS[FailureCategory.PERMISSION_DENIED] = Runbook(
        runbook_id="RB-004",
        title="Permission Denied Recovery",
        description="Steps to diagnose and resolve permission denied failures.",
        failure_category=FailureCategory.PERMISSION_DENIED,
        severity_applicable=[Severity.LOW, Severity.MEDIUM, Severity.HIGH],
        estimated_time_minutes=20,
        tags=["permissions", "access", "security"],
        steps=[
            RunbookStep(
                step_number=1,
                title="Identify the denied resource",
                description="Check the error message for the specific file, directory, or resource that was denied.",
            ),
            RunbookStep(
                step_number=2,
                title="Check current permissions",
                description="View the permissions on the denied resource.",
                command="ls -la /path/to/resource",
            ),
            RunbookStep(
                step_number=3,
                title="Verify service account",
                description="Confirm which user account the job runs as.",
                command="Check the Automic agent configuration for the execution user",
            ),
            RunbookStep(
                step_number=4,
                title="Check group membership",
                description="Verify the service account belongs to the required groups.",
                command="id service_account_name",
            ),
            RunbookStep(
                step_number=5,
                title="Request access change",
                description="Submit a change request to grant the necessary permissions.",
                escalation_note="Permission changes may require security team approval.",
            ),
        ],
    )

    _RUNBOOKS[FailureCategory.JOB_TIMEOUT] = Runbook(
        runbook_id="RB-005",
        title="Job Timeout Recovery",
        description="Steps to diagnose and resolve job timeout failures.",
        failure_category=FailureCategory.JOB_TIMEOUT,
        severity_applicable=[Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL],
        estimated_time_minutes=25,
        tags=["timeout", "performance", "long-running"],
        steps=[
            RunbookStep(
                step_number=1,
                title="Check job runtime history",
                description="Compare the failed run's duration against historical averages.",
                command="Review Automic job history for runtime trends",
            ),
            RunbookStep(
                step_number=2,
                title="Check system resource usage",
                description="Verify CPU, memory, and disk I/O on the execution host.",
                command="top -bn1 | head -20 && df -h && iostat -x 1 3",
            ),
            RunbookStep(
                step_number=3,
                title="Check for database locks",
                description="If the job accesses a database, check for blocking locks.",
                command="Query database for active locks and long-running queries",
                is_optional=True,
            ),
            RunbookStep(
                step_number=4,
                title="Check data volume",
                description="Verify if the input data volume is unusually large.",
            ),
            RunbookStep(
                step_number=5,
                title="Increase timeout or optimize",
                description="Either increase the job's timeout threshold or investigate the root cause of slow execution.",
                escalation_note="If the job routinely times out, escalate for performance investigation.",
            ),
        ],
    )

    _RUNBOOKS[FailureCategory.PEOPLESOFT_AE_FAILURE] = Runbook(
        runbook_id="RB-006",
        title="PeopleSoft Application Engine Failure Recovery",
        description="Steps to diagnose and resolve PeopleSoft Application Engine failures.",
        failure_category=FailureCategory.PEOPLESOFT_AE_FAILURE,
        severity_applicable=[Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL],
        estimated_time_minutes=30,
        requires_escalation=True,
        tags=["peoplesoft", "application-engine", "erp"],
        steps=[
            RunbookStep(
                step_number=1,
                title="Check PeopleSoft Process Monitor",
                description="Open PeopleSoft Process Monitor to find the failed process instance and its status.",
                command="Navigate to PeopleTools > Process Scheduler > Process Monitor",
            ),
            RunbookStep(
                step_number=2,
                title="Review Application Engine trace",
                description="Check the AE trace/log file for the specific step that failed.",
                command="Check PS_HOME/log/AE_<program>_<instance>.log",
            ),
            RunbookStep(
                step_number=3,
                title="Check process scheduler status",
                description="Verify the Process Scheduler server is running and accepting requests.",
                command="psadmin -p status -d <database>",
            ),
            RunbookStep(
                step_number=4,
                title="Check database connectivity",
                description="Verify PeopleSoft can connect to the database.",
                is_optional=True,
            ),
            RunbookStep(
                step_number=5,
                title="Restart or re-queue the process",
                description="Re-submit the failed AE process through Process Scheduler.",
                escalation_note="Escalate to PeopleSoft DBA if the failure involves data corruption or schema issues.",
            ),
        ],
    )

    _RUNBOOKS[FailureCategory.UNKNOWN] = Runbook(
        runbook_id="RB-007",
        title="Unknown Failure — General Triage",
        description="General triage steps when the failure category cannot be determined.",
        failure_category=FailureCategory.UNKNOWN,
        severity_applicable=[Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL],
        estimated_time_minutes=20,
        requires_escalation=True,
        tags=["unknown", "triage", "general"],
        steps=[
            RunbookStep(
                step_number=1,
                title="Review the full job log",
                description="Read through the complete job execution log looking for any error patterns.",
            ),
            RunbookStep(
                step_number=2,
                title="Check system health",
                description="Verify CPU, memory, disk, and network on the execution host.",
                command="top -bn1 | head -20 && df -h && free -m",
            ),
            RunbookStep(
                step_number=3,
                title="Check recent changes",
                description="Review any recent deployments, config changes, or infrastructure changes that might be related.",
            ),
            RunbookStep(
                step_number=4,
                title="Check correlated failures",
                description="Look for other jobs failing around the same time that might indicate a broader issue.",
            ),
            RunbookStep(
                step_number=5,
                title="Escalate with context",
                description="If the root cause cannot be determined, escalate with all collected evidence.",
                escalation_note="Include: job name, timestamp, error messages, system health snapshot, recent changes.",
            ),
        ],
    )

    _RUNBOOKS[FailureCategory.SUCCESS] = Runbook(
        runbook_id="RB-008",
        title="Successful Execution — No Action Required",
        description="The job completed successfully. No remediation steps needed.",
        failure_category=FailureCategory.SUCCESS,
        severity_applicable=[],
        estimated_time_minutes=0,
        tags=["success", "no-action"],
        steps=[
            RunbookStep(
                step_number=1,
                title="Verify output",
                description="Confirm the job produced expected output files or database records.",
            ),
        ],
    )


# Initialize library on module load
_build_runbook_library()


class RunbookService:
    """Provides read-only runbook suggestions for investigations."""

    def get_runbook(self, category: FailureCategory) -> Optional[Runbook]:
        """Get the runbook for a failure category."""
        return _RUNBOOKS.get(category)

    def suggest_for_investigation(
        self, result: InvestigationResult
    ) -> RunbookSuggestion:
        """Generate a runbook suggestion based on investigation results."""
        category = result.failure_category
        runbook = self.get_runbook(category)

        if runbook is None:
            runbook = _RUNBOOKS[FailureCategory.UNKNOWN]

        # Calculate relevance based on confidence and severity
        relevance = self._calculate_relevance(result, runbook)

        # Build context notes from the investigation
        context = self._build_context(result)

        return RunbookSuggestion(
            investigation_id=result.investigation_id,
            runbook=runbook,
            relevance_score=relevance,
            context_notes=context,
        )

    def list_runbooks(self) -> list[Runbook]:
        """List all available runbooks."""
        return list(_RUNBOOKS.values())

    def _calculate_relevance(
        self, result: InvestigationResult, runbook: Runbook
    ) -> float:
        """Score how relevant a runbook is to a specific investigation."""
        score = 0.5  # base

        # Higher confidence in classification → higher relevance
        conf = result.confidence.classification.value
        if conf == "HIGH":
            score += 0.3
        elif conf == "MEDIUM":
            score += 0.15
        elif conf == "LOW":
            score += 0.05

        # Matching severity range
        if hasattr(result, "severity") and result.severity in runbook.severity_applicable:
            score += 0.1

        # Evidence strength
        if result.evidence:
            score += min(0.1, len(result.evidence) * 0.02)

        return min(1.0, round(score, 2))

    def _build_context(self, result: InvestigationResult) -> list[str]:
        """Build context-specific notes for the runbook suggestion."""
        notes: list[str] = []

        if result.job_name:
            notes.append(f"Affected job: {result.job_name}")

        if result.environment:
            notes.append(f"Environment: {result.environment}")

        if result.failure_category == FailureCategory.SUCCESS:
            notes.append("Job completed successfully — no action required.")
            return notes

        # Add evidence-based context
        for ev in result.evidence[:3]:
            if "file" in ev.observation.lower() or "path" in ev.observation.lower():
                notes.append(f"File reference found: {ev.observation[:100]}")
                break

        for ev in result.evidence[:3]:
            if "sftp" in ev.observation.lower() or "host" in ev.observation.lower():
                notes.append(f"Host reference found: {ev.observation[:100]}")
                break

        if result.missing_evidence:
            notes.append(
                f"Missing evidence ({len(result.missing_evidence)} items) — "
                "runbook steps may need adjustment."
            )

        if result.recommended_checks:
            notes.append(
                f"Investigation recommends {len(result.recommended_checks)} checks."
            )

        return notes
