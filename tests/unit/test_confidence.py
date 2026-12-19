"""Tests for the refined confidence scorer."""

import pytest

from app.classifiers.confidence_scorer import ConfidenceScorer
from app.classifiers.failure_classifier import ClassificationResult
from app.models.schemas import ConfidenceLevel, FailureCategory
from app.parsers.report_parser import ParsedError, ParsedReport


@pytest.fixture
def scorer():
    return ConfidenceScorer()


class TestConfidenceFactors:
    """Individual confidence factors should be computed correctly."""

    def test_high_pattern_density(self, scorer):
        classification = ClassificationResult(
            category=FailureCategory.MISSING_INPUT_FILE,
            confidence=ConfidenceLevel.HIGH,
            matched_patterns=["missing_file"],
            matched_lines=[1, 2, 3, 4, 5],
        )
        report = ParsedReport(
            job_name="TEST_JOB",
            environment="PROD",
            execution_status="FAILED",
            return_code="1",
            errors=[
                ParsedError(line_number=i, severity="ERROR", message=f"file not found", raw_line=f"ERROR: file not found")
                for i in range(5)
            ],
        )
        score = scorer.score(report, classification)
        assert score.factors["pattern_density"] == 1.0

    def test_low_pattern_density(self, scorer):
        classification = ClassificationResult(
            category=FailureCategory.UNKNOWN,
            confidence=ConfidenceLevel.LOW,
            matched_patterns=["unrecognized_errors"],
            matched_lines=[],
        )
        report = ParsedReport()
        score = scorer.score(report, classification)
        assert score.factors["pattern_density"] <= 0.2

    def test_single_pattern_high_specificity(self, scorer):
        classification = ClassificationResult(
            category=FailureCategory.MISSING_INPUT_FILE,
            confidence=ConfidenceLevel.MEDIUM,
            matched_patterns=["missing_file"],
            matched_lines=[5],
        )
        report = ParsedReport()
        score = scorer.score(report, classification)
        assert score.factors["pattern_specificity"] == 1.0

    def test_many_patterns_low_specificity(self, scorer):
        classification = ClassificationResult(
            category=FailureCategory.UNKNOWN,
            confidence=ConfidenceLevel.LOW,
            matched_patterns=["missing_file", "sftp_failure", "timeout"],
            matched_lines=[1, 2, 3],
        )
        report = ParsedReport()
        score = scorer.score(report, classification)
        assert score.factors["pattern_specificity"] <= 0.5

    def test_complete_metadata_high_score(self, scorer):
        classification = ClassificationResult(
            category=FailureCategory.MISSING_INPUT_FILE,
            confidence=ConfidenceLevel.HIGH,
            matched_patterns=["missing_file"],
            matched_lines=[5],
        )
        report = ParsedReport(
            job_name="JOB1",
            workflow_name="WF1",
            environment="PROD",
            execution_id="12345",
            execution_status="FAILED",
            return_code="1",
            start_time="2026-01-01 00:00:00",
            end_time="2026-01-01 00:05:00",
        )
        score = scorer.score(report, classification)
        assert score.factors["metadata_completeness"] == 1.0

    def test_empty_report_zero_quality(self, scorer):
        classification = ClassificationResult(
            category=FailureCategory.UNKNOWN,
            confidence=ConfidenceLevel.LOW,
            matched_patterns=["empty_report"],
            matched_lines=[],
        )
        report = ParsedReport(is_empty=True)
        score = scorer.score(report, classification)
        assert score.factors["report_quality"] == 0.0

    def test_truncated_lowers_quality(self, scorer):
        classification = ClassificationResult(
            category=FailureCategory.UNKNOWN,
            confidence=ConfidenceLevel.LOW,
            matched_patterns=["empty_report"],
            matched_lines=[],
        )
        report = ParsedReport(is_truncated=True, total_lines=50)
        score = scorer.score(report, classification)
        assert score.factors["report_quality"] < 1.0


class TestOverallConfidence:
    """Overall confidence should map to expected levels."""

    def test_rich_report_high_confidence(self, scorer):
        """A well-structured report with clear errors should get high confidence."""
        classification = ClassificationResult(
            category=FailureCategory.SFTP_CONNECTION_FAILURE,
            confidence=ConfidenceLevel.HIGH,
            matched_patterns=["sftp_failure"],
            matched_lines=[10, 11, 12, 13, 14],
        )
        report = ParsedReport(
            job_name="SFTP_FEED",
            workflow_name="NIGHTLY_BATCH",
            environment="PROD",
            execution_id="99999",
            execution_status="FAILED",
            return_code="12",
            start_time="2026-01-01 00:00:00",
            end_time="2026-01-01 00:05:00",
            errors=[
                ParsedError(
                    line_number=i, severity="ERROR",
                    message=f"Connection refused to sftp.example.com",
                    raw_line=f"ERROR: Connection refused to sftp.example.com",
                )
                for i in range(5)
            ],
            source_references=["sftp.example.com"],
            file_references=["/data/input/feed.csv"],
        )
        score = scorer.score(report, classification)
        assert score.classification == ConfidenceLevel.HIGH
        assert score.overall_score >= 0.7

    def test_empty_report_low_confidence(self, scorer):
        classification = ClassificationResult(
            category=FailureCategory.UNKNOWN,
            confidence=ConfidenceLevel.LOW,
            matched_patterns=["empty_report"],
            matched_lines=[],
        )
        report = ParsedReport(is_empty=True)
        score = scorer.score(report, classification)
        assert score.classification in (
            ConfidenceLevel.LOW,
            ConfidenceLevel.INSUFFICIENT_EVIDENCE,
        )

    def test_root_cause_always_lower_than_classification(self, scorer):
        """Root cause confidence should never exceed classification confidence."""
        classification = ClassificationResult(
            category=FailureCategory.MISSING_INPUT_FILE,
            confidence=ConfidenceLevel.HIGH,
            matched_patterns=["missing_file"],
            matched_lines=[5, 6, 7],
        )
        report = ParsedReport(
            job_name="JOB",
            execution_status="FAILED",
            errors=[
                ParsedError(line_number=5, severity="ERROR", message="file not found", raw_line="ERROR: file not found"),
            ],
        )
        score = scorer.score(report, classification)
        confidence_order = [
            ConfidenceLevel.INSUFFICIENT_EVIDENCE,
            ConfidenceLevel.LOW,
            ConfidenceLevel.MEDIUM,
            ConfidenceLevel.HIGH,
        ]
        assert confidence_order.index(score.root_cause) <= confidence_order.index(score.classification)

    def test_overall_score_bounded(self, scorer):
        classification = ClassificationResult(
            category=FailureCategory.MISSING_INPUT_FILE,
            confidence=ConfidenceLevel.HIGH,
            matched_patterns=["missing_file"],
            matched_lines=[5],
        )
        report = ParsedReport()
        score = scorer.score(report, classification)
        assert 0.0 <= score.overall_score <= 1.0
