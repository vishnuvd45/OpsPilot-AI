"""Automatic severity assessment based on failure category and job context.

Assigns severity levels (CRITICAL, HIGH, MEDIUM, LOW, INFORMATIONAL)
using deterministic rules based on:
- Failure category
- Job name heuristics (keywords suggesting criticality)
- Environment (production vs non-production)
- Error count and pattern density
"""

from __future__ import annotations

import re
from typing import Optional

from app.classifiers.failure_classifier import ClassificationResult
from app.models.schemas import ConfidenceLevel, FailureCategory, Severity
from app.parsers.report_parser import ParsedReport


# Keywords in job names that suggest critical business processes
_CRITICAL_JOB_PATTERNS = re.compile(
    r"(?:PAYROLL|PAY_RUN|BILLING|INVOICE|GL_POST|LEDGER|"
    r"BANK_FEED|ACH|WIRE_TRANSFER|TAX_FILE|REGULATORY|"
    r"EOD_CLOSE|END_OF_DAY|MONTH_END|YEAR_END|"
    r"PROD_FEED|CUSTOMER_EXTRACT|COMPLIANCE)",
    re.IGNORECASE,
)

_HIGH_JOB_PATTERNS = re.compile(
    r"(?:INTERFACE|FEED|EXTRACT|LOAD|ETL|SYNC|REPLICATE|"
    r"REPORT_GEN|DAILY|NIGHTLY|BATCH_MASTER|SCHEDULER|"
    r"HR_FEED|AP_FEED|AR_FEED|GL_FEED|DATA_WAREHOUSE|"
    r"BACKUP|ARCHIVE|PURGE)",
    re.IGNORECASE,
)

_PRODUCTION_ENV_PATTERNS = re.compile(
    r"(?:PROD|PRD|PRODUCTION|LIVE|P\d{3})",
    re.IGNORECASE,
)

# Base severity by failure category
_CATEGORY_BASE_SEVERITY: dict[FailureCategory, Severity] = {
    FailureCategory.MISSING_INPUT_FILE: Severity.HIGH,
    FailureCategory.SFTP_CONNECTION_FAILURE: Severity.HIGH,
    FailureCategory.DNS_RESOLUTION_FAILURE: Severity.HIGH,
    FailureCategory.PERMISSION_DENIED: Severity.MEDIUM,
    FailureCategory.JOB_TIMEOUT: Severity.MEDIUM,
    FailureCategory.PEOPLESOFT_AE_FAILURE: Severity.HIGH,
    FailureCategory.UNKNOWN: Severity.MEDIUM,
    FailureCategory.SUCCESS: Severity.INFORMATIONAL,
}

# Severity ordering for escalation/de-escalation
_SEVERITY_ORDER = [
    Severity.INFORMATIONAL,
    Severity.LOW,
    Severity.MEDIUM,
    Severity.HIGH,
    Severity.CRITICAL,
]


def _severity_index(sev: Severity) -> int:
    return _SEVERITY_ORDER.index(sev)


def _escalate(sev: Severity, levels: int = 1) -> Severity:
    idx = min(_severity_index(sev) + levels, len(_SEVERITY_ORDER) - 1)
    return _SEVERITY_ORDER[idx]


def _deescalate(sev: Severity, levels: int = 1) -> Severity:
    idx = max(_severity_index(sev) - levels, 0)
    return _SEVERITY_ORDER[idx]


class SeverityAssessor:
    """Deterministic severity auto-assessment."""

    def assess(
        self,
        report: ParsedReport,
        classification: ClassificationResult,
    ) -> tuple[Severity, list[str]]:
        """Assess severity and return (severity, reasons).

        Returns a tuple of the assessed severity and a list of
        human-readable reasons explaining the assessment.
        """
        if classification.category == FailureCategory.SUCCESS:
            return Severity.INFORMATIONAL, ["Job completed successfully"]

        reasons: list[str] = []

        # Start with base severity for the failure category
        base = _CATEGORY_BASE_SEVERITY.get(classification.category, Severity.MEDIUM)
        severity = base
        reasons.append(
            f"Base severity {base.value} for category {classification.category.value}"
        )

        # Factor 1: Job criticality from name
        job_name = report.job_name or ""
        if _CRITICAL_JOB_PATTERNS.search(job_name):
            severity = _escalate(severity)
            reasons.append(f"Job name '{job_name}' matches critical business process pattern")
        elif _HIGH_JOB_PATTERNS.search(job_name):
            if _severity_index(severity) < _severity_index(Severity.HIGH):
                severity = _escalate(severity)
                reasons.append(f"Job name '{job_name}' matches high-priority pattern")

        # Factor 2: Production environment
        env = report.environment or ""
        if _PRODUCTION_ENV_PATTERNS.search(env):
            if _severity_index(severity) < _severity_index(Severity.HIGH):
                severity = _escalate(severity)
            reasons.append(f"Production environment detected: '{env}'")

        # Factor 3: Error density — many errors suggest a broader problem
        error_count = len(report.errors)
        if error_count >= 10:
            severity = _escalate(severity)
            reasons.append(f"High error count ({error_count}) suggests widespread failure")

        # Factor 4: Low confidence classification → bump severity for safety
        if classification.confidence == ConfidenceLevel.LOW:
            if _severity_index(severity) < _severity_index(Severity.MEDIUM):
                severity = _escalate(severity)
            reasons.append("Low classification confidence — elevated for safety")

        # Factor 5: Truncated report → may be missing critical info
        if report.is_truncated:
            if _severity_index(severity) < _severity_index(Severity.MEDIUM):
                severity = _escalate(severity)
            reasons.append("Report is truncated — severity may be understated")

        return severity, reasons
