"""Tests for the runbook automation service."""

import pytest

from app.models.schemas import (
    AnalysisMode,
    ConfidenceAssessment,
    ConfidenceLevel,
    Evidence,
    FailureCategory,
    InvestigationResult,
    InvestigationStatus,
    RecoveryReadiness,
    Severity,
)
from app.services.runbook import RunbookService, RunbookStep, Runbook, RunbookSuggestion


@pytest.fixture
def service():
    return RunbookService()


@pytest.fixture
def sample_investigation():
    """Create a sample investigation result for testing."""
    return InvestigationResult(
        investigation_id="INV-TEST-001",
        schema_version="1.0",
        job_name="NIGHTLY_BATCH",
        workflow_name="WF_LOAD",
        environment="PROD",
        failure_category=FailureCategory.MISSING_INPUT_FILE,
        severity=Severity.HIGH,
        confidence=ConfidenceAssessment(
            classification=ConfidenceLevel.HIGH,
            root_cause=ConfidenceLevel.HIGH,
        ),
        evidence=[
            Evidence(
                id="E001",
                source="ORIGINAL_REPORT",
                observation="File /data/input/feed.csv not found",
            )
        ],
        hypotheses=[],
        recommended_checks=["Verify file delivery from upstream", "Check SFTP logs"],
        missing_evidence=[],
        analysis_mode=AnalysisMode.RULES_ONLY,
        status=InvestigationStatus.AWAITING_OPERATOR_REVIEW,
        recovery_readiness=RecoveryReadiness.NOT_ESTABLISHED,
    )


class TestRunbookService:
    """Tests for RunbookService."""

    def test_list_runbooks(self, service):
        """All runbooks should be returned."""
        runbooks = service.list_runbooks()
        assert len(runbooks) >= 6
        ids = [rb.runbook_id for rb in runbooks]
        assert "RB-001" in ids

    def test_get_runbook_existing(self, service):
        """Get runbook for a known category."""
        rb = service.get_runbook(FailureCategory.MISSING_INPUT_FILE)
        assert rb is not None
        assert rb.failure_category == FailureCategory.MISSING_INPUT_FILE
        assert len(rb.steps) > 0

    def test_get_runbook_all_categories(self, service):
        """Every failure category except SUCCESS and UNKNOWN should have a runbook."""
        for cat in FailureCategory:
            rb = service.get_runbook(cat)
            if cat in (FailureCategory.SUCCESS, FailureCategory.UNKNOWN):
                continue
            assert rb is not None, f"No runbook for {cat}"

    def test_get_runbook_steps_have_descriptions(self, service):
        """Each runbook step should have step_number, title, description."""
        rb = service.get_runbook(FailureCategory.SFTP_CONNECTION_FAILURE)
        assert rb is not None
        for step in rb.steps:
            assert step.step_number > 0
            assert step.title
            assert step.description

    def test_suggest_for_investigation(self, service, sample_investigation):
        """Suggestion should match the investigation's failure category."""
        suggestion = service.suggest_for_investigation(sample_investigation)
        assert isinstance(suggestion, RunbookSuggestion)
        assert suggestion.runbook.failure_category == FailureCategory.MISSING_INPUT_FILE
        assert 0.0 <= suggestion.relevance_score <= 1.0
        assert suggestion.investigation_id == "INV-TEST-001"

    def test_suggest_high_confidence_high_relevance(self, service, sample_investigation):
        """High-confidence investigation should produce high relevance."""
        suggestion = service.suggest_for_investigation(sample_investigation)
        assert suggestion.relevance_score >= 0.5

    def test_suggest_unknown_category(self, service):
        """UNKNOWN category should still return a suggestion if a runbook exists."""
        inv = InvestigationResult(
            investigation_id="INV-UNK-001",
            schema_version="1.0",
            job_name="SOME_JOB",
            failure_category=FailureCategory.UNKNOWN,
            severity=Severity.UNASSESSED,
            confidence=ConfidenceAssessment(
                classification=ConfidenceLevel.LOW,
                root_cause=ConfidenceLevel.LOW,
            ),
            evidence=[],
            hypotheses=[],
            recommended_checks=[],
            missing_evidence=[],
            analysis_mode=AnalysisMode.RULES_ONLY,
            status=InvestigationStatus.AWAITING_OPERATOR_REVIEW,
            recovery_readiness=RecoveryReadiness.NOT_ESTABLISHED,
        )
        suggestion = service.suggest_for_investigation(inv)
        assert isinstance(suggestion, RunbookSuggestion)

    def test_runbook_to_dict(self, service):
        """Runbook.to_dict() should produce a serializable dict."""
        rb = service.get_runbook(FailureCategory.DNS_RESOLUTION_FAILURE)
        assert rb is not None
        d = rb.to_dict()
        assert "runbook_id" in d
        assert "failure_category" in d
        assert "steps" in d
        assert isinstance(d["steps"], list)
        assert len(d["steps"]) > 0
        assert "title" in d["steps"][0]

    def test_suggestion_to_dict(self, service, sample_investigation):
        """RunbookSuggestion.to_dict() should include context."""
        suggestion = service.suggest_for_investigation(sample_investigation)
        d = suggestion.to_dict()
        assert "runbook" in d
        assert "relevance_score" in d
        assert "investigation_id" in d

    def test_runbook_step_to_dict(self):
        """RunbookStep.to_dict() should serialize all fields."""
        step = RunbookStep(
            step_number=1,
            title="Check file",
            description="Verify file exists",
            command="ls -la /data/input/",
            expected_output="File listing",
            escalation_note="Contact upstream team",
        )
        d = step.to_dict()
        assert d["step_number"] == 1
        assert d["title"] == "Check file"
        assert d.get("command") == "ls -la /data/input/"
        assert d.get("escalation_note") == "Contact upstream team"

    def test_runbook_step_optional_fields(self):
        """RunbookStep with no optional fields should still serialize."""
        step = RunbookStep(step_number=1, title="Step 1", description="Do something")
        d = step.to_dict()
        assert d["step_number"] == 1
        assert d["title"] == "Step 1"
        # Optional fields may be absent or None
        assert d.get("command") is None
        assert d.get("expected_output") is None
        assert d.get("escalation_note") is None
