"""Tests for batch investigation and Phase 2 integration."""

import pytest
from pathlib import Path

from app.services.investigator import InvestigationService
from app.models.schemas import FailureCategory, Severity


@pytest.fixture
def service(tmp_path):
    return InvestigationService(history_path=tmp_path / "test_history.json")


def _load_report(name: str) -> str:
    return Path(f"data/synthetic/{name}").read_text(encoding="utf-8")


class TestBatchInvestigation:
    @pytest.mark.asyncio
    async def test_batch_multiple_reports(self, service):
        reports = [
            _load_report("report_001_missing_file.txt"),
            _load_report("report_002_sftp_failure.txt"),
            _load_report("report_007_success.txt"),
        ]
        results = await service.investigate_batch(reports)
        assert len(results) == 3
        # Each should have a unique investigation ID
        ids = [r.investigation_id for r in results]
        assert len(set(ids)) == 3

    @pytest.mark.asyncio
    async def test_batch_empty_list(self, service):
        results = await service.investigate_batch([])
        assert results == []

    @pytest.mark.asyncio
    async def test_batch_single_report(self, service):
        reports = [_load_report("report_001_missing_file.txt")]
        results = await service.investigate_batch(reports)
        assert len(results) == 1

    @pytest.mark.asyncio
    async def test_batch_isolates_failures(self, service):
        """An invalid report shouldn't block others in a batch."""
        reports = [
            _load_report("report_001_missing_file.txt"),
            "",  # Empty — should produce an error result gracefully
            _load_report("report_002_sftp_failure.txt"),
        ]
        results = await service.investigate_batch(reports)
        assert len(results) == 3
        # All should have investigation IDs
        assert all(r.investigation_id for r in results)


class TestPhase2Integration:
    """Test that Phase 2 features work through the investigation pipeline."""

    @pytest.mark.asyncio
    async def test_severity_is_assessed(self, service):
        result = await service.investigate(
            _load_report("report_001_missing_file.txt")
        )
        assert result.severity != Severity.UNASSESSED

    @pytest.mark.asyncio
    async def test_success_severity_informational(self, service):
        result = await service.investigate(
            _load_report("report_007_success.txt")
        )
        assert result.severity == Severity.INFORMATIONAL

    @pytest.mark.asyncio
    async def test_confidence_is_refined(self, service):
        from app.models.schemas import ConfidenceLevel

        result = await service.investigate(
            _load_report("report_002_sftp_failure.txt")
        )
        # Should have a meaningful confidence level
        assert result.confidence.classification in (
            ConfidenceLevel.HIGH,
            ConfidenceLevel.MEDIUM,
            ConfidenceLevel.LOW,
            ConfidenceLevel.INSUFFICIENT_EVIDENCE,
        )

    @pytest.mark.asyncio
    async def test_history_records_investigation(self, service):
        assert service.history.count() == 0
        await service.investigate(_load_report("report_001_missing_file.txt"))
        assert service.history.count() == 1

    @pytest.mark.asyncio
    async def test_history_detects_recurrence(self, service):
        report_text = _load_report("report_001_missing_file.txt")
        # Investigate the same report 4 times — the 4th sees 3 prior records
        for _ in range(4):
            result = await service.investigate(report_text)

        # The 4th run should have a recurrence note in confirmed facts
        recurrence_facts = [
            f for f in result.confirmed_facts
            if "failed" in f.claim.lower() and "times" in f.claim.lower()
        ]
        assert len(recurrence_facts) >= 1

    @pytest.mark.asyncio
    async def test_severity_in_summary(self, service):
        result = await service.investigate(
            _load_report("report_001_missing_file.txt")
        )
        assert "Severity:" in result.report_summary

    @pytest.mark.asyncio
    async def test_all_reports_phase2(self, service):
        """All 10 synthetic reports should work with Phase 2 features."""
        import glob

        report_files = sorted(glob.glob("data/synthetic/report_*.txt"))
        assert len(report_files) >= 10

        for path in report_files:
            report_text = Path(path).read_text(encoding="utf-8")
            result = await service.investigate(report_text)
            assert result.investigation_id
            assert result.severity != Severity.UNASSESSED or result.failure_category == FailureCategory.SUCCESS
            assert result.confidence.classification is not None
            assert result.report_summary
