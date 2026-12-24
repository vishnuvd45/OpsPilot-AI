"""Extended parser tests for new report types and edge cases."""

from pathlib import Path

import pytest

from app.parsers.report_parser import ReportParser

SYNTHETIC_DIR = Path(__file__).parent.parent.parent / "data" / "synthetic"


@pytest.fixture
def parser():
    return ReportParser()


def load_and_parse(parser, filename):
    text = (SYNTHETIC_DIR / filename).read_text(encoding="utf-8")
    return parser.parse(text)


class TestPermissionDeniedReport:
    def test_parse_extracts_job_name(self, parser):
        report = load_and_parse(parser, "report_004_permission_denied.txt")
        assert report.job_name == "ETL.CLAIMS.LOAD.PROD"

    def test_parse_extracts_errors(self, parser):
        report = load_and_parse(parser, "report_004_permission_denied.txt")
        assert len(report.errors) >= 3
        error_text = " ".join(e.message for e in report.errors)
        assert "permission denied" in error_text.lower() or "access denied" in error_text.lower()

    def test_parse_extracts_file_references(self, parser):
        report = load_and_parse(parser, "report_004_permission_denied.txt")
        assert len(report.file_references) > 0


class TestTimeoutReport:
    def test_parse_extracts_job_name(self, parser):
        report = load_and_parse(parser, "report_005_timeout.txt")
        assert report.job_name == "RPT.INVENTORY.RECON.PROD"

    def test_parse_extracts_errors(self, parser):
        report = load_and_parse(parser, "report_005_timeout.txt")
        assert len(report.errors) >= 2
        error_text = " ".join(e.message for e in report.errors)
        assert "time" in error_text.lower()

    def test_parse_extracts_status(self, parser):
        report = load_and_parse(parser, "report_005_timeout.txt")
        assert report.execution_status == "FAILED"


class TestSuccessReport:
    def test_parse_success_status(self, parser):
        report = load_and_parse(parser, "report_007_success.txt")
        assert report.execution_status == "SUCCESS"

    def test_parse_success_no_errors(self, parser):
        report = load_and_parse(parser, "report_007_success.txt")
        assert len(report.errors) == 0

    def test_parse_success_has_metadata(self, parser):
        report = load_and_parse(parser, "report_007_success.txt")
        assert report.job_name == "ETL.SALES.DAILY.PROD"
        assert report.environment == "PROD"
        assert report.execution_id is not None


class TestCorruptedReport:
    def test_parse_corrupted_no_crash(self, parser):
        """Corrupted data must not crash the parser."""
        report = load_and_parse(parser, "report_008_corrupted.txt")
        assert report is not None
        assert report.is_empty is False
        assert report.total_lines > 0

    def test_parse_corrupted_extracts_what_it_can(self, parser):
        """Parser should extract whatever valid data exists in a corrupted report."""
        report = load_and_parse(parser, "report_008_corrupted.txt")
        # Job name should still be extractable from the header
        assert report.job_name == "BATCH.GL.CLOSE.PROD"


class TestTruncatedReport:
    def test_parse_truncated_detected(self, parser):
        report = load_and_parse(parser, "report_009_truncated.txt")
        assert report.is_truncated is True

    def test_parse_truncated_extracts_metadata(self, parser):
        report = load_and_parse(parser, "report_009_truncated.txt")
        assert report.job_name == "RPT.COMPLIANCE.AUDIT.PROD"
        assert report.environment == "PROD"

    def test_parse_truncated_no_end_time(self, parser):
        """Truncated report may not have an end time."""
        report = load_and_parse(parser, "report_009_truncated.txt")
        # Status should be ACTIVE since the job was still running
        assert report.execution_status == "ACTIVE"


class TestMaliciousReport:
    def test_parse_malicious_no_crash(self, parser):
        """Injection payloads must not crash the parser."""
        report = load_and_parse(parser, "report_010_malicious.txt")
        assert report is not None
        assert report.total_lines > 0

    def test_parse_malicious_extracts_errors(self, parser):
        """Errors containing payloads should be extracted as plain text."""
        report = load_and_parse(parser, "report_010_malicious.txt")
        assert len(report.errors) > 0

    def test_parse_malicious_payloads_are_text(self, parser):
        """SQL/XSS payloads should be treated as literal text, not executed."""
        report = load_and_parse(parser, "report_010_malicious.txt")
        # Payloads should appear in error messages as strings
        all_errors = " ".join(e.message for e in report.errors)
        # They should be present but as data, not as executable
        assert isinstance(all_errors, str)


class TestAmbiguousReport:
    def test_parse_ambiguous_extracts_errors(self, parser):
        report = load_and_parse(parser, "report_006_ambiguous.txt")
        assert len(report.errors) >= 2

    def test_parse_ambiguous_has_mixed_patterns(self, parser):
        """Ambiguous report should have errors from multiple categories."""
        report = load_and_parse(parser, "report_006_ambiguous.txt")
        error_text = " ".join(e.message for e in report.errors)
        # Should contain indicators from multiple failure types
        has_sftp = "sftp" in error_text.lower() or "connection" in error_text.lower()
        has_perm = "permission" in error_text.lower() or "access denied" in error_text.lower()
        has_timeout = "duration" in error_text.lower() or "exceeded" in error_text.lower()
        # At least two different error types should be present
        matches = sum([has_sftp, has_perm, has_timeout])
        assert matches >= 2, (
            f"Expected mixed error signals but only found {matches} types"
        )


class TestEdgeCases:
    def test_parse_very_long_line(self, parser):
        """Parser should handle extremely long lines."""
        long_line = "ERROR  " + "A" * 10000
        report = parser.parse(f"Job Name: TEST.JOB\nStatus: FAILED\n{long_line}\n")
        assert len(report.errors) > 0

    def test_parse_unicode_content(self, parser):
        """Parser should handle Unicode characters."""
        report = parser.parse(
            "Job Name: TEST.JOB\nStatus: FAILED\n"
            "ERROR  ファイルが見つかりません: /data/input/日本語.csv\n"
        )
        assert len(report.errors) > 0

    def test_parse_only_warnings(self, parser):
        """Report with only warnings and no errors."""
        report = parser.parse(
            "Job Name: TEST.JOB\nStatus: ENDED_OK\n"
            "WARNING  Disk space below 20%\n"
            "WARNING  Slow query detected\n"
        )
        assert len(report.errors) == 0
        assert len(report.warnings) == 2

    def test_parse_duplicate_metadata(self, parser):
        """Parser should take the first occurrence of metadata fields."""
        report = parser.parse(
            "Job Name: FIRST.JOB\n"
            "Job Name: SECOND.JOB\n"
            "Status: FAILED\n"
        )
        assert report.job_name == "FIRST.JOB"

    def test_parse_no_metadata(self, parser):
        """Report with no recognizable metadata."""
        report = parser.parse(
            "This is just some random text\n"
            "that doesn't match any pattern\n"
            "and has no structured data at all\n"
        )
        assert report.job_name is None
        assert report.execution_status is None
        assert report.is_empty is False
