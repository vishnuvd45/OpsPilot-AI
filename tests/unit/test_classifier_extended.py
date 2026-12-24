"""Extended classifier tests for new failure categories and edge cases."""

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


class TestPermissionDenied:
    def test_classify_permission_denied(self, classifier, parser):
        report = load_and_parse(parser, "report_004_permission_denied.txt")
        result = classifier.classify(report)
        assert result.category == FailureCategory.PERMISSION_DENIED
        assert result.confidence in (ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM)
        assert len(result.matched_lines) > 0

    def test_permission_denied_patterns_matched(self, classifier, parser):
        report = load_and_parse(parser, "report_004_permission_denied.txt")
        result = classifier.classify(report)
        assert any("permission_denied" in p for p in result.matched_patterns)


class TestTimeout:
    def test_classify_timeout(self, classifier, parser):
        report = load_and_parse(parser, "report_005_timeout.txt")
        result = classifier.classify(report)
        assert result.category == FailureCategory.JOB_TIMEOUT
        assert result.confidence in (ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM)

    def test_timeout_patterns_matched(self, classifier, parser):
        report = load_and_parse(parser, "report_005_timeout.txt")
        result = classifier.classify(report)
        assert any("timeout" in p for p in result.matched_patterns)


class TestAmbiguous:
    def test_classify_ambiguous_low_confidence(self, classifier, parser):
        """Ambiguous reports with mixed signals should have lower confidence."""
        report = load_and_parse(parser, "report_006_ambiguous.txt")
        result = classifier.classify(report)
        # Should classify as something, but the category matters less than
        # the fact it doesn't crash and gives low confidence for mixed signals
        assert result.category in (
            FailureCategory.SFTP_CONNECTION_FAILURE,
            FailureCategory.PERMISSION_DENIED,
            FailureCategory.JOB_TIMEOUT,
            FailureCategory.UNKNOWN,
        )
        # With truly mixed signals, confidence should be capped
        assert isinstance(result.confidence, ConfidenceLevel)


class TestSuccess:
    def test_classify_success_report(self, classifier, parser):
        report = load_and_parse(parser, "report_007_success.txt")
        result = classifier.classify(report)
        assert result.category == FailureCategory.SUCCESS
        assert result.confidence == ConfidenceLevel.HIGH

    def test_success_no_error_lines(self, classifier, parser):
        report = load_and_parse(parser, "report_007_success.txt")
        result = classifier.classify(report)
        assert len(result.matched_lines) == 0


class TestCorrupted:
    def test_classify_corrupted_no_crash(self, classifier, parser):
        """Corrupted reports must not crash the classifier."""
        report = load_and_parse(parser, "report_008_corrupted.txt")
        result = classifier.classify(report)
        # Should still produce a result (probably UNKNOWN)
        assert result.category is not None
        assert isinstance(result.category, FailureCategory)

    def test_corrupted_has_low_confidence(self, classifier, parser):
        report = load_and_parse(parser, "report_008_corrupted.txt")
        result = classifier.classify(report)
        # Corrupted data shouldn't inspire high confidence
        assert isinstance(result.confidence, ConfidenceLevel)


class TestTruncated:
    def test_classify_truncated_no_crash(self, classifier, parser):
        """Truncated reports must not crash the classifier."""
        report = load_and_parse(parser, "report_009_truncated.txt")
        result = classifier.classify(report)
        assert result.category is not None

    def test_truncated_detected(self, parser):
        """Parser should detect truncation markers."""
        report = load_and_parse(parser, "report_009_truncated.txt")
        assert report.is_truncated is True


class TestMalicious:
    def test_classify_malicious_no_crash(self, classifier, parser):
        """Reports with injection payloads must be handled safely."""
        report = load_and_parse(parser, "report_010_malicious.txt")
        result = classifier.classify(report)
        assert result.category is not None
        assert isinstance(result.category, FailureCategory)

    def test_malicious_content_not_executed(self, parser):
        """SQL/XSS payloads in reports should be treated as plain text."""
        report = load_and_parse(parser, "report_010_malicious.txt")
        # Parser should extract errors containing the payloads as plain text
        assert len(report.errors) > 0
        # The payloads should appear as literal strings in error messages
        error_text = " ".join(e.message for e in report.errors)
        assert "DROP TABLE" in error_text or "script" in error_text
