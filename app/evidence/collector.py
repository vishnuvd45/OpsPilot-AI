"""Evidence collector that builds structured evidence from parsed reports."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from app.models.schemas import Evidence, EvidenceSourceType, ToolExecutionStatus
from app.parsers.report_parser import ParsedReport


class EvidenceCollector:
    """Collects and structures evidence from parsed report data."""

    def __init__(self):
        self._counter = 0

    def _next_id(self) -> str:
        self._counter += 1
        return f"E{self._counter:03d}"

    def collect_from_report(self, report: ParsedReport) -> list[Evidence]:
        """Extract all available evidence from a parsed report."""
        evidence_items: list[Evidence] = []
        now = datetime.now(timezone.utc)

        # E001: Original report metadata
        report_hash = hashlib.sha256(report.raw_text.encode()).hexdigest()[:16]
        evidence_items.append(
            Evidence(
                id=self._next_id(),
                source=EvidenceSourceType.ORIGINAL_REPORT,
                source_identifier="uploaded_report",
                environment=report.environment,
                execution_id=report.execution_id,
                observation=(
                    f"Report received: job={report.job_name or 'unknown'}, "
                    f"status={report.execution_status or 'unknown'}, "
                    f"return_code={report.return_code or 'unknown'}, "
                    f"total_lines={report.total_lines}, "
                    f"errors={len(report.errors)}, warnings={len(report.warnings)}"
                ),
                collected_timestamp=now,
                tool_status=ToolExecutionStatus.SUCCESS,
                content_hash=report_hash,
            )
        )

        # Evidence from each error
        for error in report.errors:
            evidence_items.append(
                Evidence(
                    id=self._next_id(),
                    source=EvidenceSourceType.ORIGINAL_REPORT,
                    source_identifier="uploaded_report",
                    environment=report.environment,
                    execution_id=report.execution_id,
                    observation=error.message,
                    line_number=error.line_number,
                    collected_timestamp=now,
                    tool_status=ToolExecutionStatus.SUCCESS,
                )
            )

        # Evidence from file references
        if report.file_references:
            evidence_items.append(
                Evidence(
                    id=self._next_id(),
                    source=EvidenceSourceType.ORIGINAL_REPORT,
                    source_identifier="uploaded_report",
                    observation=f"File paths referenced: {', '.join(report.file_references)}",
                    collected_timestamp=now,
                    tool_status=ToolExecutionStatus.SUCCESS,
                )
            )

        # Evidence from host references
        if report.source_references:
            evidence_items.append(
                Evidence(
                    id=self._next_id(),
                    source=EvidenceSourceType.ORIGINAL_REPORT,
                    source_identifier="uploaded_report",
                    observation=f"Remote hosts referenced: {', '.join(report.source_references)}",
                    collected_timestamp=now,
                    tool_status=ToolExecutionStatus.SUCCESS,
                )
            )

        # Evidence from PeopleSoft references
        if report.peoplesoft_process_ids:
            evidence_items.append(
                Evidence(
                    id=self._next_id(),
                    source=EvidenceSourceType.ORIGINAL_REPORT,
                    source_identifier="uploaded_report",
                    observation=(
                        f"PeopleSoft process instances: "
                        f"{', '.join(report.peoplesoft_process_ids)}"
                    ),
                    collected_timestamp=now,
                    tool_status=ToolExecutionStatus.SUCCESS,
                )
            )

        # Evidence about report quality
        if report.is_truncated:
            evidence_items.append(
                Evidence(
                    id=self._next_id(),
                    source=EvidenceSourceType.ORIGINAL_REPORT,
                    source_identifier="uploaded_report",
                    observation="Report appears truncated — analysis may be incomplete.",
                    collected_timestamp=now,
                    tool_status=ToolExecutionStatus.SUCCESS,
                )
            )

        return evidence_items
