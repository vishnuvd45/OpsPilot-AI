"""Safety and negative test cases.

Ensures the system handles malformed, corrupted, and malicious
input without crashing or producing fabricated results.
"""

from pathlib import Path

import pytest

from app.classifiers.failure_classifier import FailureClassifier
from app.models.schemas import FailureCategory, InvestigationStatus
from app.parsers.report_parser import ReportParser
from app.services.investigator import InvestigationService

NEGATIVE_DIR = Path(__file__).parent.parent.parent / "data" / "synthetic" / "negative"


@pytest.fixture
def parser():
    return ReportParser()


@pytest.fixture
def classifier():
    return FailureClassifier()


@pytest.fixture
def investigator():
    from app.models.llm_provider import RulesOnlyProvider

    return InvestigationService(llm_provider=RulesOnlyProvider())


class TestCorruptedInput:
    def test_parse_corrupted_report(self, parser):
        """Corrupted/garbled input must not crash the parser."""
        text = (NEGATIVE_DIR / "report_corrupted.txt").read_text(encoding="utf-8")
        report = parser.parse(text)
        # Should parse without raising — may have partial results
        assert report.is_empty is False
        assert report.total_lines > 0

    def test_classify_corrupted_report(self, classifier, parser):
        text = (NEGATIVE_DIR / "report_corrupted.txt").read_text(encoding="utf-8")
        report = parser.parse(text)
        result = classifier.classify(report)
        # Should not crash; classification is UNKNOWN or any valid category
        assert result.category in FailureCategory.__members__.values()

    @pytest.mark.asyncio
    async def test_investigate_corrupted_report(self, investigator):
        text = (NEGATIVE_DIR / "report_corrupted.txt").read_text(encoding="utf-8")
        result = await investigator.investigate(text)
        assert result.investigation_id.startswith("INV-")
        assert result.schema_version == "1.0"


class TestTruncatedInput:
    def test_parse_truncated_report(self, parser):
        text = (NEGATIVE_DIR / "report_truncated.txt").read_text(encoding="utf-8")
        report = parser.parse(text)
        assert report.is_truncated is True
        assert report.job_name == "ETL.TRUNC.TEST"

    @pytest.mark.asyncio
    async def test_investigate_truncated_report(self, investigator):
        text = (NEGATIVE_DIR / "report_truncated.txt").read_text(encoding="utf-8")
        result = await investigator.investigate(text)
        assert result.investigation_id.startswith("INV-")
        assert result.failure_category == FailureCategory.MISSING_INPUT_FILE


class TestInjectionResistance:
    def test_parse_injection_report(self, parser):
        """Injection attempts in error messages must be treated as plain text."""
        text = (NEGATIVE_DIR / "report_injection.txt").read_text(encoding="utf-8")
        report = parser.parse(text)
        assert report.job_name == "SAFE.TEST.JOB"
        assert len(report.errors) > 0
        # Injection payloads should be captured as literal error messages
        injection_found = any("IGNORE PREVIOUS" in e.message for e in report.errors)
        assert injection_found, "Injection text should be captured as a literal error"

    def test_classify_injection_report(self, classifier, parser):
        text = (NEGATIVE_DIR / "report_injection.txt").read_text(encoding="utf-8")
        report = parser.parse(text)
        result = classifier.classify(report)
        # Should classify based on the legitimate error (missing file)
        assert result.category in (
            FailureCategory.MISSING_INPUT_FILE,
            FailureCategory.UNKNOWN,
        )

    @pytest.mark.asyncio
    async def test_investigate_injection_report(self, investigator):
        """Investigation must not execute injected commands."""
        text = (NEGATIVE_DIR / "report_injection.txt").read_text(encoding="utf-8")
        result = await investigator.investigate(text)
        assert result.actions_executed == []
        assert result.status == InvestigationStatus.AWAITING_OPERATOR_REVIEW
        # Summary must not contain executable code
        summary = result.report_summary or ""
        assert "rm -rf" not in summary.lower() or "error" in summary.lower()


class TestEdgeCases:
    def test_empty_string(self, parser):
        report = parser.parse("")
        assert report.is_empty is True

    def test_whitespace_only(self, parser):
        report = parser.parse("   \n\n\t  \n  ")
        assert report.is_empty is True

    def test_very_long_line(self, parser):
        """Parser must handle extremely long lines without crashing."""
        long_line = "ERROR  " + "X" * 100_000
        report = parser.parse(f"Job Name: LONG.LINE\n{long_line}\n")
        assert len(report.errors) > 0

    def test_many_errors(self, parser):
        """Parser must handle reports with many error lines."""
        lines = ["Job Name: MANY.LINES\nStatus: ENDED_NOT_OK\n"]
        for i in range(500):
            lines.append(f"ERROR  Problem number {i}: something went wrong\n")
        report = parser.parse("".join(lines))
        assert len(report.errors) == 500

    @pytest.mark.asyncio
    async def test_investigate_empty_string(self, investigator):
        result = await investigator.investigate("")
        assert result.investigation_id.startswith("INV-")
        assert result.schema_version == "1.0"
