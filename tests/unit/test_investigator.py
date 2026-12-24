"""Integration tests for the investigation service."""

from pathlib import Path

import pytest

from app.models.schemas import (
    AnalysisMode,
    FailureCategory,
    InvestigationStatus,
    RecoveryReadiness,
)
from app.services.investigator import InvestigationService

SYNTHETIC_DIR = Path(__file__).parent.parent.parent / "data" / "synthetic"


@pytest.fixture
def investigator():
    # Force rules-only mode for deterministic tests
    from app.models.llm_provider import RulesOnlyProvider

    return InvestigationService(llm_provider=RulesOnlyProvider())


@pytest.mark.asyncio
async def test_investigate_missing_file(investigator):
    text = (SYNTHETIC_DIR / "report_001_missing_file.txt").read_text(encoding="utf-8")
    result = await investigator.investigate(text)

    assert result.investigation_id.startswith("INV-")
    assert result.job_name == "DUO.PARSER.CS"
    assert result.failure_category == FailureCategory.MISSING_INPUT_FILE
    assert result.analysis_mode == AnalysisMode.RULES_ONLY
    assert len(result.evidence) > 0
    assert len(result.confirmed_facts) > 0
    assert len(result.hypotheses) > 0
    assert result.status == InvestigationStatus.AWAITING_OPERATOR_REVIEW
    assert result.recovery_readiness == RecoveryReadiness.NOT_ESTABLISHED
    assert result.approval_required is True
    assert result.report_summary is not None
    assert result.schema_version == "1.0"

    # Validate JSON serialization
    json_data = result.model_dump(mode="json")
    assert json_data["failure_category"] == "MISSING_INPUT_FILE"


@pytest.mark.asyncio
async def test_investigate_sftp_failure(investigator):
    text = (SYNTHETIC_DIR / "report_002_sftp_failure.txt").read_text(encoding="utf-8")
    result = await investigator.investigate(text)

    assert result.failure_category == FailureCategory.SFTP_CONNECTION_FAILURE
    assert result.job_name == "SFTP.PAYROLL.PULL.PROD"
    assert len(result.recommended_checks) > 0
    assert len(result.missing_evidence) > 0


@pytest.mark.asyncio
async def test_investigate_peoplesoft(investigator):
    text = (SYNTHETIC_DIR / "report_003_peoplesoft_ae.txt").read_text(encoding="utf-8")
    result = await investigator.investigate(text)

    assert result.failure_category == FailureCategory.PEOPLESOFT_AE_FAILURE
    assert result.job_name == "PS.AE.GL.JEGEN.PROD"
    assert len(result.evidence) > 0


@pytest.mark.asyncio
async def test_evidence_has_valid_ids(investigator):
    text = (SYNTHETIC_DIR / "report_001_missing_file.txt").read_text(encoding="utf-8")
    result = await investigator.investigate(text)

    evidence_ids = {e.id for e in result.evidence}
    # All confirmed fact evidence refs must exist
    for fact in result.confirmed_facts:
        for eid in fact.evidence_ids:
            assert eid in evidence_ids, f"Evidence {eid} referenced but not collected"

    # All hypothesis evidence refs must exist
    for h in result.hypotheses:
        for eid in h.supporting_evidence:
            assert eid in evidence_ids, f"Evidence {eid} referenced but not collected"


@pytest.mark.asyncio
async def test_no_actions_executed(investigator):
    """Phase 1 must never execute automated actions."""
    text = (SYNTHETIC_DIR / "report_001_missing_file.txt").read_text(encoding="utf-8")
    result = await investigator.investigate(text)
    assert result.actions_executed == []


@pytest.mark.asyncio
async def test_schema_validation(investigator):
    """Output must conform to the Pydantic schema."""
    text = (SYNTHETIC_DIR / "report_001_missing_file.txt").read_text(encoding="utf-8")
    result = await investigator.investigate(text)

    # Re-validate from JSON roundtrip
    from app.models.schemas import InvestigationResult

    json_data = result.model_dump(mode="json")
    reloaded = InvestigationResult.model_validate(json_data)
    assert reloaded.investigation_id == result.investigation_id
