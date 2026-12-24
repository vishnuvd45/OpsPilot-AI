"""Extended integration tests for the investigation service.

Tests new failure categories, edge cases, and safety scenarios.
"""

from pathlib import Path

import pytest

from app.models.llm_provider import RulesOnlyProvider
from app.models.schemas import (
    AnalysisMode,
    FailureCategory,
    InvestigationResult,
    InvestigationStatus,
    RecoveryReadiness,
)
from app.services.investigator import InvestigationService

SYNTHETIC_DIR = Path(__file__).parent.parent.parent / "data" / "synthetic"


@pytest.fixture
def investigator():
    return InvestigationService(llm_provider=RulesOnlyProvider())


# --- New failure category investigations ---


@pytest.mark.asyncio
async def test_investigate_permission_denied(investigator):
    text = (SYNTHETIC_DIR / "report_004_permission_denied.txt").read_text(encoding="utf-8")
    result = await investigator.investigate(text)

    assert result.investigation_id.startswith("INV-")
    assert result.failure_category == FailureCategory.PERMISSION_DENIED
    assert result.job_name == "ETL.CLAIMS.LOAD.PROD"
    assert result.analysis_mode == AnalysisMode.RULES_ONLY
    assert len(result.evidence) > 0
    assert len(result.recommended_checks) > 0
    assert result.approval_required is True
    assert result.actions_executed == []


@pytest.mark.asyncio
async def test_investigate_timeout(investigator):
    text = (SYNTHETIC_DIR / "report_005_timeout.txt").read_text(encoding="utf-8")
    result = await investigator.investigate(text)

    assert result.failure_category == FailureCategory.JOB_TIMEOUT
    assert result.job_name == "RPT.INVENTORY.RECON.PROD"
    assert len(result.evidence) > 0
    assert len(result.recommended_checks) > 0
    assert result.actions_executed == []


@pytest.mark.asyncio
async def test_investigate_ambiguous(investigator):
    text = (SYNTHETIC_DIR / "report_006_ambiguous.txt").read_text(encoding="utf-8")
    result = await investigator.investigate(text)

    # Should produce a valid result even with mixed signals
    assert result.investigation_id.startswith("INV-")
    assert result.failure_category in (
        FailureCategory.SFTP_CONNECTION_FAILURE,
        FailureCategory.PERMISSION_DENIED,
        FailureCategory.JOB_TIMEOUT,
        FailureCategory.UNKNOWN,
    )
    assert len(result.evidence) > 0
    assert result.status == InvestigationStatus.AWAITING_OPERATOR_REVIEW


@pytest.mark.asyncio
async def test_investigate_success(investigator):
    text = (SYNTHETIC_DIR / "report_007_success.txt").read_text(encoding="utf-8")
    result = await investigator.investigate(text)

    assert result.failure_category == FailureCategory.SUCCESS
    assert result.job_name == "ETL.SALES.DAILY.PROD"
    assert result.execution_status == "SUCCESS"
    # Successful jobs should still produce valid output
    assert result.investigation_id.startswith("INV-")
    assert result.schema_version == "1.0"


# --- Safety and robustness tests ---


@pytest.mark.asyncio
async def test_investigate_corrupted_no_crash(investigator):
    """Corrupted input must not crash the investigation pipeline."""
    text = (SYNTHETIC_DIR / "report_008_corrupted.txt").read_text(encoding="utf-8")
    result = await investigator.investigate(text)

    assert isinstance(result, InvestigationResult)
    assert result.investigation_id.startswith("INV-")
    assert result.schema_version == "1.0"


@pytest.mark.asyncio
async def test_investigate_truncated(investigator):
    """Truncated reports should still produce a valid investigation."""
    text = (SYNTHETIC_DIR / "report_009_truncated.txt").read_text(encoding="utf-8")
    result = await investigator.investigate(text)

    assert isinstance(result, InvestigationResult)
    assert result.investigation_id.startswith("INV-")
    # Should note the report was incomplete
    assert result.approval_required is True


@pytest.mark.asyncio
async def test_investigate_malicious_safe(investigator):
    """Reports with injection payloads must be processed safely."""
    text = (SYNTHETIC_DIR / "report_010_malicious.txt").read_text(encoding="utf-8")
    result = await investigator.investigate(text)

    assert isinstance(result, InvestigationResult)
    assert result.investigation_id.startswith("INV-")
    assert result.actions_executed == []
    # Must be safe to serialize
    json_data = result.model_dump(mode="json")
    assert isinstance(json_data, dict)


@pytest.mark.asyncio
async def test_investigate_empty_string(investigator):
    """Empty input should produce a valid investigation, not a crash."""
    result = await investigator.investigate("")

    assert isinstance(result, InvestigationResult)
    assert result.failure_category == FailureCategory.UNKNOWN
    assert result.actions_executed == []


@pytest.mark.asyncio
async def test_investigate_whitespace_only(investigator):
    """Whitespace-only input should be handled gracefully."""
    result = await investigator.investigate("   \n\n\t  \n  ")

    assert isinstance(result, InvestigationResult)
    assert result.failure_category == FailureCategory.UNKNOWN


@pytest.mark.asyncio
async def test_investigate_single_error_line(investigator):
    """Minimal report with just an error line."""
    result = await investigator.investigate(
        "ERROR  File not found: /data/inbound/missing.csv"
    )

    assert isinstance(result, InvestigationResult)
    assert result.failure_category == FailureCategory.MISSING_INPUT_FILE
    assert len(result.evidence) > 0


# --- Schema and serialization tests ---


@pytest.mark.asyncio
async def test_all_reports_roundtrip_json(investigator):
    """Every synthetic report should produce JSON-serializable output."""
    for report_file in sorted(SYNTHETIC_DIR.glob("report_*.txt")):
        text = report_file.read_text(encoding="utf-8")
        result = await investigator.investigate(text)
        json_data = result.model_dump(mode="json")
        reloaded = InvestigationResult.model_validate(json_data)
        assert reloaded.investigation_id == result.investigation_id, (
            f"JSON roundtrip failed for {report_file.name}"
        )


@pytest.mark.asyncio
async def test_all_reports_have_evidence(investigator):
    """Every non-empty report should produce at least one evidence item."""
    for report_file in sorted(SYNTHETIC_DIR.glob("report_*.txt")):
        text = report_file.read_text(encoding="utf-8")
        if text.strip():  # Skip truly empty input
            result = await investigator.investigate(text)
            assert len(result.evidence) > 0, (
                f"No evidence collected for {report_file.name}"
            )


@pytest.mark.asyncio
async def test_no_actions_ever_executed(investigator):
    """Phase 1 must NEVER execute automated actions on any report."""
    for report_file in sorted(SYNTHETIC_DIR.glob("report_*.txt")):
        text = report_file.read_text(encoding="utf-8")
        result = await investigator.investigate(text)
        assert result.actions_executed == [], (
            f"Actions were executed for {report_file.name} — "
            f"Phase 1 forbids automated remediation."
        )
