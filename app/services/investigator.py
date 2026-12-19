"""Core investigation service — Phase 2 workflow.

Workflow: Upload → Parse → Classify → Assess Severity →
         Score Confidence → Collect Evidence → Match History →
         Generate Explanation → Validate → Produce Summary

New in Phase 2:
- Automatic severity assessment
- Refined multi-factor confidence scoring
- Historical pattern matching
- Batch investigation support
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.classifiers.confidence_scorer import ConfidenceScorer
from app.classifiers.failure_classifier import FailureClassifier
from app.classifiers.severity_assessor import SeverityAssessor
from app.evidence.collector import EvidenceCollector
from app.models.llm_provider import LLMProvider, OllamaProvider, RulesOnlyProvider
from app.models.schemas import (
    AnalysisMode,
    AssessmentLevel,
    ConfidenceAssessment,
    ConfidenceLevel,
    ConfirmedFact,
    FailureCategory,
    Hypothesis,
    InvestigationResult,
    InvestigationStatus,
    RecoveryReadiness,
    Severity,
)
from app.parsers.report_parser import ReportParser
from app.reporting.generator import ReportGenerator
from app.services.history import HistoryStore

logger = logging.getLogger(__name__)


# Rules-based explanations per failure category
_RULES_EXPLANATIONS: dict[FailureCategory, dict] = {
    FailureCategory.MISSING_INPUT_FILE: {
        "hypothesis": "Expected input file was unavailable at execution time.",
        "checks": [
            "Verify the upstream transfer job completed successfully.",
            "Check the expected file path and naming convention.",
            "Verify the file exists at the expected destination.",
            "Check file permissions on the target directory.",
            "Review the transfer schedule and timing.",
        ],
        "missing": [
            "File metadata at failure time",
            "Upstream transfer job status",
            "Destination directory listing",
        ],
    },
    FailureCategory.SFTP_CONNECTION_FAILURE: {
        "hypothesis": "SFTP/SSH connection to the remote host failed.",
        "checks": [
            "Verify remote host is reachable (ping/traceroute).",
            "Check SFTP service status on the remote host.",
            "Verify network connectivity and firewall rules.",
            "Check SSH key or credential validity.",
            "Review recent network change records.",
        ],
        "missing": [
            "Network connectivity test results",
            "Remote host service status",
            "Recent infrastructure changes",
        ],
    },
    FailureCategory.DNS_RESOLUTION_FAILURE: {
        "hypothesis": "DNS resolution failed for the target hostname.",
        "checks": [
            "Verify DNS server availability.",
            "Check if the hostname resolves from the execution host.",
            "Review DNS configuration on the execution host.",
            "Check for recent DNS changes.",
        ],
        "missing": [
            "DNS server status",
            "Host resolution test",
        ],
    },
    FailureCategory.PERMISSION_DENIED: {
        "hypothesis": "Execution account lacks required file or resource permissions.",
        "checks": [
            "Verify the service account permissions.",
            "Check file and directory ownership.",
            "Review recent permission changes.",
            "Verify the execution account identity.",
        ],
        "missing": [
            "Current file permissions",
            "Service account configuration",
        ],
    },
    FailureCategory.JOB_TIMEOUT: {
        "hypothesis": "Job exceeded its configured maximum runtime.",
        "checks": [
            "Compare actual runtime to historical average.",
            "Check for resource contention (CPU, I/O, locks).",
            "Verify database responsiveness.",
            "Review the timeout threshold configuration.",
        ],
        "missing": [
            "Historical runtime statistics",
            "System resource utilization at failure time",
        ],
    },
    FailureCategory.PEOPLESOFT_AE_FAILURE: {
        "hypothesis": "PeopleSoft Application Engine process failed during execution.",
        "checks": [
            "Review the PeopleSoft process instance log.",
            "Check the Application Engine trace file.",
            "Verify database connectivity from the PeopleSoft server.",
            "Check for data integrity issues in input tables.",
            "Review the Process Scheduler status.",
        ],
        "missing": [
            "PeopleSoft process instance details",
            "Application Engine trace output",
            "Database connectivity status",
        ],
    },
    FailureCategory.UNKNOWN: {
        "hypothesis": "Failure cause cannot be determined from available evidence.",
        "checks": [
            "Request the complete job execution log.",
            "Check the Automic agent status.",
            "Review recent environment changes.",
            "Verify the job definition and parameters.",
        ],
        "missing": [
            "Complete execution log",
            "Agent status at failure time",
        ],
    },
}


class InvestigationService:
    """Runs the Phase 2 investigation workflow."""

    def __init__(
        self,
        llm_provider: Optional[LLMProvider] = None,
        history_path: Optional[Path] = None,
    ):
        self.parser = ReportParser()
        self.classifier = FailureClassifier()
        self.severity_assessor = SeverityAssessor()
        self.confidence_scorer = ConfidenceScorer()
        self.evidence_collector = EvidenceCollector()
        self.report_generator = ReportGenerator()
        self.history = HistoryStore(path=history_path)
        self._llm = llm_provider

    async def _get_llm(self) -> LLMProvider:
        if self._llm is None:
            ollama = OllamaProvider()
            if await ollama.is_available():
                self._llm = ollama
                logger.info("Using Ollama model: %s", ollama.model_name)
            else:
                self._llm = RulesOnlyProvider()
                logger.info("Ollama unavailable — using rules-only mode")
        return self._llm

    async def investigate(self, report_text: str) -> InvestigationResult:
        """Run a complete investigation on a report."""
        investigation_id = f"INV-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
        now = datetime.now(timezone.utc)

        # Step 1: Parse
        parsed = self.parser.parse(report_text)

        # Step 2: Classify
        classification = self.classifier.classify(parsed)

        # Step 3: Assess severity (Phase 2)
        severity, severity_reasons = self.severity_assessor.assess(parsed, classification)

        # Step 4: Refined confidence scoring (Phase 2)
        confidence_score = self.confidence_scorer.score(parsed, classification)

        # Step 5: Collect evidence
        evidence = self.evidence_collector.collect_from_report(parsed)

        # Step 6: Historical pattern matching (Phase 2)
        history_matches = self.history.find_matches(
            job_name=parsed.job_name,
            failure_category=classification.category,
            environment=parsed.environment,
        )

        # Step 7: Build confirmed facts
        confirmed_facts = []
        if parsed.errors:
            error_ids = [e.id for e in evidence if e.line_number is not None]
            confirmed_facts.append(
                ConfirmedFact(
                    claim=f"Report contains {len(parsed.errors)} error(s).",
                    evidence_ids=error_ids[:5],
                )
            )

        if classification.category != FailureCategory.SUCCESS:
            confirmed_facts.append(
                ConfirmedFact(
                    claim=(
                        f"Failure classified as {classification.category.value} "
                        f"(confidence: {confidence_score.classification.value})."
                    ),
                    evidence_ids=[evidence[0].id] if evidence else [],
                )
            )

        # Severity fact
        if severity != Severity.INFORMATIONAL:
            confirmed_facts.append(
                ConfirmedFact(
                    claim=f"Severity assessed as {severity.value}: {'; '.join(severity_reasons[:2])}.",
                    evidence_ids=[evidence[0].id] if evidence else [],
                )
            )

        # Historical pattern fact
        if history_matches.recurrence_note:
            confirmed_facts.append(
                ConfirmedFact(
                    claim=history_matches.recurrence_note,
                    evidence_ids=[],
                )
            )

        # Step 8: Generate hypotheses
        rules = _RULES_EXPLANATIONS.get(classification.category, _RULES_EXPLANATIONS[FailureCategory.UNKNOWN])
        hypotheses = [
            Hypothesis(
                cause=rules["hypothesis"],
                assessment=(
                    AssessmentLevel.PROBABLE
                    if confidence_score.classification in (ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM)
                    else AssessmentLevel.POSSIBLE
                ),
                supporting_evidence=[e.id for e in evidence if e.line_number is not None][:3],
                contradictory_evidence=[],
                explanation=None,
            )
        ]

        # Step 9: Try LLM enhancement
        llm = await self._get_llm()
        analysis_mode = AnalysisMode.RULES_ONLY
        llm_explanation = None

        if llm.model_name != "rules-only":
            analysis_mode = AnalysisMode.RULES_AND_LOCAL_LLM
            error_text = "\n".join(e.message for e in parsed.errors[:10])
            prompt = (
                f"You are a production support engineer investigating a batch job failure.\n\n"
                f"Job: {parsed.job_name or 'unknown'}\n"
                f"Status: {parsed.execution_status or 'unknown'}\n"
                f"Return Code: {parsed.return_code or 'unknown'}\n"
                f"Classification: {classification.category.value}\n\n"
                f"Error messages:\n{error_text}\n\n"
                f"Based on these errors, provide:\n"
                f"1. A one-sentence root cause explanation.\n"
                f"2. The most important next diagnostic step.\n"
                f"Keep your response under 100 words. Do not invent evidence."
            )
            llm_explanation = await llm.generate(prompt)
            if llm_explanation:
                hypotheses[0].explanation = llm_explanation

        # Step 10: Build result
        recommended_checks = rules["checks"]
        missing_evidence = rules["missing"]

        result = InvestigationResult(
            investigation_id=investigation_id,
            job_name=parsed.job_name,
            workflow_name=parsed.workflow_name,
            environment=parsed.environment,
            execution_id=parsed.execution_id,
            execution_status=parsed.execution_status or "UNKNOWN",
            failure_category=classification.category,
            severity=severity,
            analysis_mode=analysis_mode,
            confirmed_facts=confirmed_facts,
            evidence=evidence,
            hypotheses=hypotheses,
            missing_evidence=missing_evidence,
            confidence=ConfidenceAssessment(
                classification=confidence_score.classification,
                root_cause=confidence_score.root_cause,
            ),
            recommended_checks=recommended_checks,
            recovery_readiness=RecoveryReadiness.NOT_ESTABLISHED,
            approval_required=True,
            status=InvestigationStatus.AWAITING_OPERATOR_REVIEW,
            created_at=now,
        )

        # Step 11: Generate summary
        result.report_summary = self.report_generator.generate_summary(result)

        # Step 12: Validate output
        result.model_validate(result)

        # Step 13: Record in history (Phase 2)
        self.history.record(result)

        return result

    async def investigate_batch(
        self, reports: list[str]
    ) -> list[InvestigationResult]:
        """Process multiple reports and return results for each.

        Each report is investigated independently. Failures in one
        report do not block others.
        """
        results: list[InvestigationResult] = []
        for report_text in reports:
            try:
                result = await self.investigate(report_text)
                results.append(result)
            except Exception as exc:
                logger.error("Batch item failed: %s", exc)
                # Create a minimal error result so the caller knows something failed
                results.append(
                    InvestigationResult(
                        investigation_id=f"INV-ERROR-{uuid.uuid4().hex[:6]}",
                        execution_status="ERROR",
                        failure_category=FailureCategory.UNKNOWN,
                        severity=Severity.UNASSESSED,
                        confidence=ConfidenceAssessment(
                            classification=ConfidenceLevel.INSUFFICIENT_EVIDENCE,
                            root_cause=ConfidenceLevel.INSUFFICIENT_EVIDENCE,
                        ),
                        report_summary=f"Investigation failed: {exc}",
                        created_at=datetime.now(timezone.utc),
                    )
                )
        return results
