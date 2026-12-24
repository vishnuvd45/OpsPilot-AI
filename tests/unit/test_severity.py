"""Tests for the severity auto-assessor."""

import pytest

from app.classifiers.failure_classifier import ClassificationResult, FailureClassifier
from app.classifiers.severity_assessor import SeverityAssessor
from app.models.schemas import ConfidenceLevel, FailureCategory, Severity
from app.parsers.report_parser import ParsedReport, ReportParser


@pytest.fixture
def assessor():
    return SeverityAssessor()


@pytest.fixture
def parser():
    return ReportParser()


@pytest.fixture
def classifier():
    return FailureClassifier()


class TestBaseSeverity:
    """Base severity should come from the failure category."""

    def test_missing_file_base_high(self, assessor):
        report = ParsedReport(job_name="SOME_JOB", environment="DEV")
        classification = ClassificationResult(
            category=FailureCategory.MISSING_INPUT_FILE,
            confidence=ConfidenceLevel.HIGH,
            matched_patterns=["missing_file"],
            matched_lines=[5],
        )
        severity, reasons = assessor.assess(report, classification)
        # Base for MISSING_INPUT_FILE is HIGH; no escalation factors here
        assert severity == Severity.HIGH
        assert any("MISSING_INPUT_FILE" in r for r in reasons)

    def test_success_is_informational(self, assessor):
        report = ParsedReport(job_name="TEST_JOB")
        classification = ClassificationResult(
            category=FailureCategory.SUCCESS,
            confidence=ConfidenceLevel.HIGH,
            matched_patterns=["status_success"],
            matched_lines=[],
        )
        severity, reasons = assessor.assess(report, classification)
        assert severity == Severity.INFORMATIONAL

    def test_timeout_base_medium(self, assessor):
        report = ParsedReport(job_name="SOME_JOB")
        classification = ClassificationResult(
            category=FailureCategory.JOB_TIMEOUT,
            confidence=ConfidenceLevel.HIGH,
            matched_patterns=["timeout"],
            matched_lines=[10],
        )
        severity, _ = assessor.assess(report, classification)
        assert severity in (Severity.MEDIUM, Severity.HIGH)


class TestJobCriticalityEscalation:
    """Critical job names should escalate severity."""

    def test_payroll_job_escalates(self, assessor):
        report = ParsedReport(job_name="PAYROLL_DAILY_RUN", environment="DEV")
        classification = ClassificationResult(
            category=FailureCategory.MISSING_INPUT_FILE,
            confidence=ConfidenceLevel.HIGH,
            matched_patterns=["missing_file"],
            matched_lines=[5],
        )
        severity, reasons = assessor.assess(report, classification)
        assert severity == Severity.CRITICAL
        assert any("critical business process" in r for r in reasons)

    def test_billing_job_escalates(self, assessor):
        report = ParsedReport(job_name="BILLING_EXTRACT_MONTHLY")
        classification = ClassificationResult(
            category=FailureCategory.PERMISSION_DENIED,
            confidence=ConfidenceLevel.HIGH,
            matched_patterns=["permission_denied"],
            matched_lines=[3],
        )
        severity, reasons = assessor.assess(report, classification)
        assert severity.value in ("CRITICAL", "HIGH")

    def test_etl_job_matches_high_pattern(self, assessor):
        report = ParsedReport(job_name="ETL_CUSTOMER_LOAD")
        classification = ClassificationResult(
            category=FailureCategory.JOB_TIMEOUT,
            confidence=ConfidenceLevel.HIGH,
            matched_patterns=["timeout"],
            matched_lines=[10],
        )
        severity, reasons = assessor.assess(report, classification)
        assert severity.value in ("HIGH", "CRITICAL")


class TestEnvironmentEscalation:
    """Production environment should escalate severity."""

    def test_production_env_escalates(self, assessor):
        report = ParsedReport(job_name="SOME_JOB", environment="PROD")
        classification = ClassificationResult(
            category=FailureCategory.PERMISSION_DENIED,
            confidence=ConfidenceLevel.HIGH,
            matched_patterns=["permission_denied"],
            matched_lines=[3],
        )
        severity, reasons = assessor.assess(report, classification)
        assert severity.value in ("HIGH", "CRITICAL")
        assert any("Production" in r for r in reasons)

    def test_prd_env_matches(self, assessor):
        report = ParsedReport(job_name="SOME_JOB", environment="PRD01")
        classification = ClassificationResult(
            category=FailureCategory.JOB_TIMEOUT,
            confidence=ConfidenceLevel.HIGH,
            matched_patterns=["timeout"],
            matched_lines=[10],
        )
        severity, reasons = assessor.assess(report, classification)
        assert any("Production" in r for r in reasons)


class TestErrorDensity:
    """High error counts should escalate severity."""

    def test_many_errors_escalates(self, assessor):
        from app.parsers.report_parser import ParsedError

        errors = [
            ParsedError(line_number=i, severity="ERROR", message=f"Error {i}", raw_line=f"ERROR: Error {i}")
            for i in range(15)
        ]
        report = ParsedReport(job_name="TEST_JOB", errors=errors)
        classification = ClassificationResult(
            category=FailureCategory.UNKNOWN,
            confidence=ConfidenceLevel.LOW,
            matched_patterns=["unrecognized_errors"],
            matched_lines=list(range(15)),
        )
        severity, reasons = assessor.assess(report, classification)
        assert any("error count" in r.lower() for r in reasons)


class TestTruncatedReport:
    """Truncated reports should note potential understatement."""

    def test_truncated_adds_note(self, assessor):
        report = ParsedReport(job_name="TEST_JOB", is_truncated=True)
        classification = ClassificationResult(
            category=FailureCategory.UNKNOWN,
            confidence=ConfidenceLevel.LOW,
            matched_patterns=["empty_report"],
            matched_lines=[],
        )
        _, reasons = assessor.assess(report, classification)
        assert any("truncated" in r.lower() for r in reasons)


class TestIntegrationWithRealReports:
    """Test severity assessment through the full parse → classify → assess pipeline."""

    def test_missing_file_report(self, parser, classifier, assessor):
        report_text = open("data/synthetic/report_001_missing_file.txt", encoding="utf-8").read()
        parsed = parser.parse(report_text)
        classification = classifier.classify(parsed)
        severity, reasons = assessor.assess(parsed, classification)
        assert severity != Severity.UNASSESSED
        assert severity != Severity.INFORMATIONAL
        assert len(reasons) >= 1

    def test_success_report(self, parser, classifier, assessor):
        report_text = open("data/synthetic/report_007_success.txt", encoding="utf-8").read()
        parsed = parser.parse(report_text)
        classification = classifier.classify(parsed)
        severity, _ = assessor.assess(parsed, classification)
        assert severity == Severity.INFORMATIONAL
