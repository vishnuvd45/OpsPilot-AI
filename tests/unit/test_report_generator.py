"""Tests for the incident report generator — both text summary and markdown paths."""

from __future__ import annotations

import pytest

from app.models.schemas import (
    AnalysisMode,
    AssessmentLevel,
    ConfidenceAssessment,
    ConfidenceLevel,
    ConfirmedFact,
    Evidence,
    EvidenceSourceType,
    FailureCategory,
    Hypothesis,
    InvestigationResult,
    InvestigationStatus,
    RecoveryReadiness,
    Severity,
)
from app.reporting.generator import ReportGenerator


@pytest.fixture
def generator():
    return ReportGenerator()


@pytest.fixture
def full_result():
    """A fully populated InvestigationResult for testing."""
    return InvestigationResult(
        investigation_id="inv-test-001",
        job_name="PAYROLL.LOAD.PROD",
        workflow_name="WF.PAYROLL.DAILY",
        environment="PROD",
        execution_status="ENDED_NOT_OK",
        failure_category=FailureCategory.MISSING_INPUT_FILE,
        severity=Severity.HIGH,
        analysis_mode=AnalysisMode.RULES_ONLY,
        confidence=ConfidenceAssessment(
            classification=ConfidenceLevel.HIGH,
            root_cause=ConfidenceLevel.MEDIUM,
        ),
        evidence=[
            Evidence(
                id="EV-001",
                source=EvidenceSourceType.ORIGINAL_REPORT,
                observation="File not found: /data/payroll.csv",
                line_number=15,
            ),
        ],
        confirmed_facts=[
            ConfirmedFact(
                claim="Input file /data/payroll.csv is missing",
                evidence_ids=["EV-001"],
            ),
            ConfirmedFact(
                claim="Job ended with return code 4",
                evidence_ids=["EV-001"],
            ),
        ],
        hypotheses=[
            Hypothesis(
                cause="File was not delivered by upstream process",
                assessment=AssessmentLevel.PROBABLE,
                supporting_evidence=["EV-001"],
                contradictory_evidence=[],
                explanation="LLM analysis: upstream delivery likely failed",
            ),
        ],
        missing_evidence=["Upstream job execution log", "File transfer receipt"],
        recommended_checks=["Check upstream SFTP job", "Verify file landing zone"],
        recovery_readiness=RecoveryReadiness.READY,
        status=InvestigationStatus.CLOSED,
        approval_required=True,
    )


@pytest.fixture
def minimal_result():
    """A minimal InvestigationResult with no optional fields."""
    return InvestigationResult(
        investigation_id="inv-test-002",
        job_name=None,
        workflow_name=None,
        environment=None,
        execution_status="UNKNOWN",
        failure_category=FailureCategory.UNKNOWN,
        severity=Severity.LOW,
        analysis_mode=AnalysisMode.RULES_ONLY,
        confidence=ConfidenceAssessment(
            classification=ConfidenceLevel.LOW,
            root_cause=ConfidenceLevel.LOW,
        ),
        evidence=[],
        confirmed_facts=[],
        hypotheses=[],
        missing_evidence=[],
        recommended_checks=[],
        recovery_readiness=RecoveryReadiness.NOT_ESTABLISHED,
        status=InvestigationStatus.CLOSED,
        approval_required=False,
    )


class TestGenerateSummary:
    def test_header(self, generator, full_result):
        summary = generator.generate_summary(full_result)
        assert "=== INCIDENT INVESTIGATION SUMMARY ===" in summary
        assert "inv-test-001" in summary
        assert "RULES_ONLY" in summary

    def test_job_info(self, generator, full_result):
        summary = generator.generate_summary(full_result)
        assert "PAYROLL.LOAD.PROD" in summary
        assert "WF.PAYROLL.DAILY" in summary
        assert "PROD" in summary
        assert "MISSING_INPUT_FILE" in summary
        assert "HIGH" in summary

    def test_confirmed_facts(self, generator, full_result):
        summary = generator.generate_summary(full_result)
        assert "--- Confirmed Observations ---" in summary
        assert "Input file /data/payroll.csv is missing" in summary
        assert "[EV-001]" in summary

    def test_hypotheses(self, generator, full_result):
        summary = generator.generate_summary(full_result)
        assert "--- Root Cause Analysis ---" in summary
        assert "PROBABLE" in summary
        assert "File was not delivered by upstream process" in summary
        assert "LLM Analysis:" in summary

    def test_confidence(self, generator, full_result):
        summary = generator.generate_summary(full_result)
        assert "--- Confidence ---" in summary
        assert "Classification: HIGH" in summary
        assert "Root Cause: MEDIUM" in summary

    def test_missing_evidence(self, generator, full_result):
        summary = generator.generate_summary(full_result)
        assert "--- Missing Evidence ---" in summary
        assert "Upstream job execution log" in summary

    def test_recommendations(self, generator, full_result):
        summary = generator.generate_summary(full_result)
        assert "--- Recommended Next Steps ---" in summary
        assert "1. Check upstream SFTP job" in summary
        assert "2. Verify file landing zone" in summary

    def test_footer(self, generator, full_result):
        summary = generator.generate_summary(full_result)
        assert "Recovery Readiness: READY" in summary
        assert "Approval Required: Yes" in summary

    def test_minimal_result(self, generator, minimal_result):
        summary = generator.generate_summary(minimal_result)
        assert "Job Name: Unknown" in summary
        assert "Environment: Unknown" in summary
        assert "Approval Required: No" in summary
        # Should not have confirmed facts or hypotheses sections
        assert "--- Confirmed Observations ---" not in summary
        assert "--- Root Cause Analysis ---" not in summary
        assert "--- Missing Evidence ---" not in summary
        assert "--- Recommended Next Steps ---" not in summary

    def test_fact_without_evidence_refs(self, generator, full_result):
        full_result.confirmed_facts = [
            ConfirmedFact(claim="Unref'd claim", evidence_ids=[]),
        ]
        summary = generator.generate_summary(full_result)
        assert "no evidence ref" in summary

    def test_hypothesis_without_explanation(self, generator, full_result):
        full_result.hypotheses = [
            Hypothesis(
                cause="Some cause",
                assessment=AssessmentLevel.POSSIBLE,
                supporting_evidence=["EV-001"],
                contradictory_evidence=["EV-002"],
            ),
        ]
        summary = generator.generate_summary(full_result)
        assert "Some cause" in summary
        assert "POSSIBLE" in summary
        assert "EV-002" in summary
        assert "LLM Analysis:" not in summary


class TestGenerateMarkdown:
    def test_title(self, generator, full_result):
        md = generator.generate_markdown(full_result)
        assert md.startswith("# Incident Investigation: PAYROLL.LOAD.PROD")

    def test_metadata(self, generator, full_result):
        md = generator.generate_markdown(full_result)
        assert "**Investigation ID:** inv-test-001" in md
        assert "**Analysis Mode:** RULES_ONLY" in md
        assert "**Failure Category:** MISSING_INPUT_FILE" in md
        assert "**Severity:** HIGH" in md
        assert "**Environment:** PROD" in md

    def test_confirmed_observations(self, generator, full_result):
        md = generator.generate_markdown(full_result)
        assert "## Confirmed Observations" in md
        assert "- Input file /data/payroll.csv is missing *[EV-001]*" in md

    def test_root_cause_analysis(self, generator, full_result):
        md = generator.generate_markdown(full_result)
        assert "## Root Cause Analysis" in md
        assert "**PROBABLE:**" in md
        assert "LLM analysis:" in md

    def test_missing_evidence_section(self, generator, full_result):
        md = generator.generate_markdown(full_result)
        assert "## Missing Evidence" in md
        assert "- Upstream job execution log" in md

    def test_next_steps(self, generator, full_result):
        md = generator.generate_markdown(full_result)
        assert "## Recommended Next Steps" in md
        assert "1. Check upstream SFTP job" in md
        assert "2. Verify file landing zone" in md

    def test_minimal_result_title(self, generator, minimal_result):
        md = generator.generate_markdown(minimal_result)
        assert "# Incident Investigation: Unknown Job" in md
        assert "**Environment:** Unknown" in md

    def test_hypothesis_without_explanation_no_quote(self, generator, full_result):
        full_result.hypotheses = [
            Hypothesis(
                cause="Just a plain cause",
                assessment=AssessmentLevel.POSSIBLE,
                supporting_evidence=[],
            ),
        ]
        md = generator.generate_markdown(full_result)
        assert "**POSSIBLE:** Just a plain cause" in md
        assert ">" not in md.split("## Root Cause Analysis")[1].split("##")[0]
