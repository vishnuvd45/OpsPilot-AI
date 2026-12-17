"""Deterministic parser for Automic/UC4 job execution reports.

Extracts job metadata, error messages, timestamps, return codes,
and PeopleSoft references using pattern matching before any LLM reasoning.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class ParsedError:
    """An error or warning extracted from a report."""

    line_number: int
    severity: str  # ERROR, WARNING, INFO
    message: str
    raw_line: str
    return_code: Optional[str] = None
    timestamp: Optional[str] = None


@dataclass
class ParsedReport:
    """Structured data extracted from an Automic job report."""

    job_name: Optional[str] = None
    workflow_name: Optional[str] = None
    environment: Optional[str] = None
    execution_id: Optional[str] = None
    execution_status: Optional[str] = None
    return_code: Optional[str] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    timezone: Optional[str] = None
    errors: list[ParsedError] = field(default_factory=list)
    warnings: list[ParsedError] = field(default_factory=list)
    file_references: list[str] = field(default_factory=list)
    peoplesoft_process_ids: list[str] = field(default_factory=list)
    source_references: list[str] = field(default_factory=list)
    destination_references: list[str] = field(default_factory=list)
    total_lines: int = 0
    is_truncated: bool = False
    is_empty: bool = False
    raw_text: str = ""


# Common patterns in Automic reports
_PATTERNS = {
    "job_name": re.compile(
        r"(?:Job|Object|Task|Script)\s*(?:Name|ID)?\s*[:=]\s*([A-Z0-9_./-]+)", re.IGNORECASE
    ),
    "workflow_name": re.compile(
        r"(?:Workflow|JobPlan|Schedule)\s*(?:Name)?\s*[:=]\s*([A-Z0-9_./-]+)", re.IGNORECASE
    ),
    "environment": re.compile(
        r"(?:Environment|Env|Client|Agent)\s*[:=]\s*([A-Z0-9_.-]+)", re.IGNORECASE
    ),
    "execution_id": re.compile(
        r"(?:RunID|Run\s*ID|Execution\s*ID|RUNIDF?)\s*[:=]\s*(\d+)", re.IGNORECASE
    ),
    "return_code": re.compile(
        r"(?:Return\s*Code|RetCode|Exit\s*Code|RC)\s*[:=]\s*(\d+)", re.IGNORECASE
    ),
    "status": re.compile(
        r"(?:Status|State|Result)\s*[:=]\s*(ENDED_OK|ENDED_NOT_OK|FAILED|ABEND|SUCCESS|ACTIVE|ERROR)",
        re.IGNORECASE,
    ),
    "start_time": re.compile(
        r"(?:Start(?:ed)?|Begin)\s*(?:Time|At|Date)?\s*[:=]\s*"
        r"(\d{4}[-/]\d{2}[-/]\d{2}[\sT]\d{2}:\d{2}(?::\d{2})?(?:\s*[A-Z]{2,4})?)",
        re.IGNORECASE,
    ),
    "end_time": re.compile(
        r"(?:End(?:ed)?|Finish(?:ed)?|Complet(?:ed|ion))\s*(?:Time|At|Date)?\s*[:=]\s*"
        r"(\d{4}[-/]\d{2}[-/]\d{2}[\sT]\d{2}:\d{2}(?::\d{2})?(?:\s*[A-Z]{2,4})?)",
        re.IGNORECASE,
    ),
    "file_path": re.compile(r"(/[a-zA-Z0-9_./-]{3,}(?:\.[a-zA-Z0-9]+)?)", re.IGNORECASE),
    "ps_process_id": re.compile(
        r"(?:Process\s*Instance|PI|PRCSINSTANCE)\s*[:=]?\s*(\d{5,})", re.IGNORECASE
    ),
    "sftp_host": re.compile(
        r"(?:sftp|scp|ssh|ftp)\s*(?:to|from|host)?\s*[:=]?\s*([a-zA-Z0-9._-]+\.[a-zA-Z]{2,})",
        re.IGNORECASE,
    ),
    "error_line": re.compile(
        r"(?:ERROR|FATAL|ABEND|FAILED|FAILURE|EXCEPTION|CRITICAL)",
        re.IGNORECASE,
    ),
    "warning_line": re.compile(r"(?:WARNING|WARN|CAUTION)", re.IGNORECASE),
    "timestamp_inline": re.compile(
        r"(\d{4}[-/]\d{2}[-/]\d{2}[\sT]\d{2}:\d{2}(?::\d{2})?)"
    ),
}

# Error message patterns for classification hints
ERROR_PATTERNS = {
    "missing_file": re.compile(
        r"(?:file\s+not\s+found|no\s+such\s+file|missing\s+(?:input\s+)?file|"
        r"cannot\s+find|does\s+not\s+exist|not\s+found)",
        re.IGNORECASE,
    ),
    "sftp_failure": re.compile(
        r"(?:connection\s+(?:refused|timed?\s*out|reset|failed|error)|"
        r"sftp\s+(?:error|fail)|ssh\s+(?:error|fail)|"
        r"host\s+(?:not\s+found|unreachable|unknown)|"
        r"network\s+(?:error|unreachable))",
        re.IGNORECASE,
    ),
    "dns_failure": re.compile(
        r"(?:dns\s+(?:resolution|lookup)\s+fail|"
        r"could\s+not\s+resolve\s+host|"
        r"name\s+(?:resolution|lookup)\s+fail)",
        re.IGNORECASE,
    ),
    "permission_denied": re.compile(
        r"(?:permission\s+denied|access\s+denied|not\s+authorized|"
        r"insufficient\s+privilege|operation\s+not\s+permitted)",
        re.IGNORECASE,
    ),
    "timeout": re.compile(
        r"(?:timed?\s*out|timeout|exceeded\s+(?:time|duration)\s+limit|"
        r"max(?:imum)?\s+(?:runtime|duration|time)\s+exceeded)",
        re.IGNORECASE,
    ),
    "peoplesoft_ae": re.compile(
        r"(?:application\s+engine\s+(?:error|fail|abend)|"
        r"AE\s+(?:error|fail|abend)|"
        r"PeopleSoft\s+(?:error|fail)|"
        r"PRCSINSTANCE|Process\s+Scheduler)",
        re.IGNORECASE,
    ),
}


class ReportParser:
    """Deterministic parser for Automic job execution reports."""

    def parse(self, text: str) -> ParsedReport:
        """Parse a raw report text into structured data."""
        report = ParsedReport(raw_text=text)

        if not text or not text.strip():
            report.is_empty = True
            return report

        lines = text.splitlines()
        report.total_lines = len(lines)

        # Check for truncation markers
        if lines and any(
            marker in lines[-1].lower()
            for marker in ["truncated", "... continued", "[end of partial"]
        ):
            report.is_truncated = True

        # Extract metadata from each line
        for line_num, line in enumerate(lines, start=1):
            stripped = line.strip()
            if not stripped:
                continue

            self._extract_metadata(stripped, report)
            self._extract_errors(line_num, stripped, report)
            self._extract_file_refs(stripped, report)
            self._extract_ps_refs(stripped, report)
            self._extract_host_refs(stripped, report)

        # Normalize status
        if report.execution_status:
            report.execution_status = report.execution_status.upper()
            if report.execution_status in ("ENDED_NOT_OK", "ABEND", "ERROR"):
                report.execution_status = "FAILED"
            elif report.execution_status == "ENDED_OK":
                report.execution_status = "SUCCESS"

        return report

    def _extract_metadata(self, line: str, report: ParsedReport) -> None:
        for field_name in (
            "job_name", "workflow_name", "environment",
            "execution_id", "return_code",
        ):
            if getattr(report, field_name) is None:
                m = _PATTERNS[field_name].search(line)
                if m:
                    setattr(report, field_name, m.group(1))

        if report.execution_status is None:
            m = _PATTERNS["status"].search(line)
            if m:
                report.execution_status = m.group(1)

        if report.start_time is None:
            m = _PATTERNS["start_time"].search(line)
            if m:
                report.start_time = m.group(1).strip()

        if report.end_time is None:
            m = _PATTERNS["end_time"].search(line)
            if m:
                report.end_time = m.group(1).strip()

    def _extract_errors(self, line_num: int, line: str, report: ParsedReport) -> None:
        ts_match = _PATTERNS["timestamp_inline"].search(line)
        ts = ts_match.group(1) if ts_match else None

        if _PATTERNS["error_line"].search(line):
            # Extract return code from same line if present
            rc_match = _PATTERNS["return_code"].search(line)
            rc = rc_match.group(1) if rc_match else None
            report.errors.append(
                ParsedError(
                    line_number=line_num,
                    severity="ERROR",
                    message=line,
                    raw_line=line,
                    return_code=rc,
                    timestamp=ts,
                )
            )
        elif _PATTERNS["warning_line"].search(line):
            report.warnings.append(
                ParsedError(
                    line_number=line_num,
                    severity="WARNING",
                    message=line,
                    raw_line=line,
                    timestamp=ts,
                )
            )

    def _extract_file_refs(self, line: str, report: ParsedReport) -> None:
        for m in _PATTERNS["file_path"].finditer(line):
            path = m.group(1)
            if path not in report.file_references and len(path) > 4:
                report.file_references.append(path)

    def _extract_ps_refs(self, line: str, report: ParsedReport) -> None:
        for m in _PATTERNS["ps_process_id"].finditer(line):
            pid = m.group(1)
            if pid not in report.peoplesoft_process_ids:
                report.peoplesoft_process_ids.append(pid)

    def _extract_host_refs(self, line: str, report: ParsedReport) -> None:
        for m in _PATTERNS["sftp_host"].finditer(line):
            host = m.group(1)
            if host not in report.source_references:
                report.source_references.append(host)
