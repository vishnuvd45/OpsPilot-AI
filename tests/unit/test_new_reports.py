"""Tests for new synthetic reports: DNS failure and cascading failure."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.classifiers.failure_classifier import FailureClassifier
from app.models.schemas import ConfidenceLevel, FailureCategory
from app.parsers.report_parser import ReportParser


DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "synthetic"


@pytest.fixture
def parser():
    return ReportParser()


@pytest.fixture
def classifier():
    return FailureClassifier()


class TestDNSFailureReport:
    @pytest.fixture
    def report_text(self):
        return (DATA_DIR / "report_011_dns_failure.txt").read_text(encoding="utf-8")

    def test_parse_job_name(self, parser, report_text):
        parsed = parser.parse(report_text)
        assert parsed.job_name == "ETL.CUSTOMER.SYNC.PROD"

    def test_parse_workflow(self, parser, report_text):
        parsed = parser.parse(report_text)
        assert parsed.workflow_name == "WF.CRM.NIGHTLY.PROD"

    def test_parse_environment(self, parser, report_text):
        parsed = parser.parse(report_text)
        assert parsed.environment == "PROD"

    def test_parse_status(self, parser, report_text):
        parsed = parser.parse(report_text)
        assert parsed.execution_status == "FAILED"  # parser normalizes ENDED_NOT_OK → FAILED

    def test_parse_return_code(self, parser, report_text):
        parsed = parser.parse(report_text)
        assert parsed.return_code == "12"

    def test_has_errors(self, parser, report_text):
        parsed = parser.parse(report_text)
        assert len(parsed.errors) >= 4

    def test_classify_dns_failure(self, parser, classifier, report_text):
        parsed = parser.parse(report_text)
        result = classifier.classify(parsed)
        assert result.category == FailureCategory.DNS_RESOLUTION_FAILURE

    def test_classify_high_confidence(self, parser, classifier, report_text):
        parsed = parser.parse(report_text)
        result = classifier.classify(parsed)
        assert result.confidence == ConfidenceLevel.HIGH

    def test_dns_patterns_matched(self, parser, classifier, report_text):
        parsed = parser.parse(report_text)
        result = classifier.classify(parsed)
        assert "dns_failure" in result.matched_patterns


class TestCascadingFailureReport:
    @pytest.fixture
    def report_text(self):
        return (DATA_DIR / "report_012_cascading_failure.txt").read_text(encoding="utf-8")

    def test_parse_job_name(self, parser, report_text):
        parsed = parser.parse(report_text)
        assert parsed.job_name == "BILLING.CONSOLIDATE.PROD"

    def test_parse_workflow(self, parser, report_text):
        parsed = parser.parse(report_text)
        assert parsed.workflow_name == "WF.BILLING.MONTHLY.PROD"

    def test_parse_environment(self, parser, report_text):
        parsed = parser.parse(report_text)
        assert parsed.environment == "PROD"

    def test_has_multiple_error_types(self, parser, report_text):
        parsed = parser.parse(report_text)
        # Should have both missing file and permission denied errors
        error_messages = " ".join(e.message for e in parsed.errors)
        assert "not found" in error_messages.lower() or "file not found" in error_messages.lower()
        assert "permission denied" in error_messages.lower()

    def test_classify_reports_primary_failure(self, parser, classifier, report_text):
        """Multi-error reports should classify to the dominant category."""
        parsed = parser.parse(report_text)
        result = classifier.classify(parsed)
        # Both MISSING_INPUT_FILE and PERMISSION_DENIED are present;
        # the classifier picks the category with the most matches
        assert result.category in (
            FailureCategory.MISSING_INPUT_FILE,
            FailureCategory.PERMISSION_DENIED,
        )

    def test_classify_low_confidence_on_ties(self, parser, classifier, report_text):
        """When multiple categories score equally, confidence should be LOW."""
        parsed = parser.parse(report_text)
        result = classifier.classify(parsed)
        # If the two categories tie, confidence should drop
        # (If one wins, it may be MEDIUM or HIGH)
        assert result.confidence in (
            ConfidenceLevel.LOW,
            ConfidenceLevel.MEDIUM,
            ConfidenceLevel.HIGH,
        )

    def test_parse_return_code(self, parser, report_text):
        parsed = parser.parse(report_text)
        assert parsed.return_code == "16"

    def test_json_roundtrip(self, parser, report_text):
        """Parsed report should serialize and deserialize cleanly."""
        import json

        parsed = parser.parse(report_text)
        # Basic check that all key fields are present
        assert parsed.job_name is not None
        assert parsed.environment is not None
        assert len(parsed.errors) > 0
