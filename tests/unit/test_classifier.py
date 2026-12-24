"""Unit tests for the failure classifier."""

from pathlib import Path

import pytest

from app.classifiers.failure_classifier import FailureClassifier
from app.models.schemas import ConfidenceLevel, FailureCategory
from app.parsers.report_parser import ReportParser

SYNTHETIC_DIR = Path(__file__).parent.parent.parent / "data" / "synthetic"


@pytest.fixture
def classifier():
    return FailureClassifier()


@pytest.fixture
def parser():
    return ReportParser()


def load_and_parse(parser, filename):
    text = (SYNTHETIC_DIR / filename).read_text(encoding="utf-8")
    return parser.parse(text)


class TestFailureClassifier:
    def test_classify_missing_file(self, classifier, parser):
        report = load_and_parse(parser, "report_001_missing_file.txt")
        result = classifier.classify(report)
        assert result.category == FailureCategory.MISSING_INPUT_FILE
        assert result.confidence in (ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM)
        assert len(result.matched_lines) > 0

    def test_classify_sftp_failure(self, classifier, parser):
        report = load_and_parse(parser, "report_002_sftp_failure.txt")
        result = classifier.classify(report)
        assert result.category == FailureCategory.SFTP_CONNECTION_FAILURE
        assert result.confidence in (ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM)

    def test_classify_peoplesoft_failure(self, classifier, parser):
        report = load_and_parse(parser, "report_003_peoplesoft_ae.txt")
        result = classifier.classify(report)
        assert result.category == FailureCategory.PEOPLESOFT_AE_FAILURE
        assert result.confidence in (ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM)

    def test_classify_empty_report(self, classifier):
        from app.parsers.report_parser import ParsedReport

        report = ParsedReport(is_empty=True)
        result = classifier.classify(report)
        assert result.category == FailureCategory.UNKNOWN
        assert result.confidence == ConfidenceLevel.LOW

    def test_classify_success(self, classifier):
        from app.parsers.report_parser import ParsedReport

        report = ParsedReport(execution_status="SUCCESS")
        result = classifier.classify(report)
        assert result.category == FailureCategory.SUCCESS
        assert result.confidence == ConfidenceLevel.HIGH

    def test_no_fabricated_classification(self, classifier, parser):
        """Classifier must not invent a specific category for unrecognized errors."""
        report = parser.parse(
            "Job Name: UNKNOWN.JOB\nStatus: ENDED_NOT_OK\n"
            "ERROR  Something completely unexpected happened\n"
        )
        result = classifier.classify(report)
        # Should be UNKNOWN, not forced into a specific category
        assert result.category == FailureCategory.UNKNOWN
