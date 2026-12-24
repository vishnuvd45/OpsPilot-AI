"""Unit tests for the report parser."""

from pathlib import Path

import pytest

from app.parsers.report_parser import ReportParser

SYNTHETIC_DIR = Path(__file__).parent.parent.parent / "data" / "synthetic"


@pytest.fixture
def parser():
    return ReportParser()


@pytest.fixture
def missing_file_report():
    return (SYNTHETIC_DIR / "report_001_missing_file.txt").read_text(encoding="utf-8")


@pytest.fixture
def sftp_report():
    return (SYNTHETIC_DIR / "report_002_sftp_failure.txt").read_text(encoding="utf-8")


@pytest.fixture
def peoplesoft_report():
    return (SYNTHETIC_DIR / "report_003_peoplesoft_ae.txt").read_text(encoding="utf-8")


class TestReportParser:
    def test_parse_empty_report(self, parser):
        result = parser.parse("")
        assert result.is_empty is True
        assert result.total_lines == 0

    def test_parse_whitespace_only(self, parser):
        result = parser.parse("   \n  \n  ")
        assert result.is_empty is True

    def test_parse_missing_file_report(self, parser, missing_file_report):
        result = parser.parse(missing_file_report)
        assert result.is_empty is False
        assert result.job_name == "DUO.PARSER.CS"
        assert result.workflow_name == "WF.DUO.DAILY.CSTST"
        assert result.environment == "CSTST"
        assert result.execution_id == "1842957"
        assert result.return_code == "12"
        assert result.execution_status == "FAILED"  # ENDED_NOT_OK -> FAILED
        assert len(result.errors) >= 3
        assert any("not found" in e.message.lower() for e in result.errors)
        assert len(result.file_references) > 0

    def test_parse_sftp_report(self, parser, sftp_report):
        result = parser.parse(sftp_report)
        assert result.job_name == "SFTP.PAYROLL.PULL.PROD"
        assert result.environment == "PROD"
        assert result.execution_status == "FAILED"
        assert len(result.errors) >= 3
        assert any("connection" in e.message.lower() for e in result.errors)
        assert len(result.source_references) > 0

    def test_parse_peoplesoft_report(self, parser, peoplesoft_report):
        result = parser.parse(peoplesoft_report)
        assert result.job_name == "PS.AE.GL.JEGEN.PROD"
        assert result.environment == "FSPROD"
        assert result.execution_status == "FAILED"
        assert len(result.errors) >= 3
        assert len(result.peoplesoft_process_ids) > 0
        assert "9284756" in result.peoplesoft_process_ids

    def test_parse_preserves_line_numbers(self, parser, missing_file_report):
        result = parser.parse(missing_file_report)
        for error in result.errors:
            assert error.line_number > 0
            assert error.line_number <= result.total_lines

    def test_parse_distinguishes_warnings(self, parser, missing_file_report):
        result = parser.parse(missing_file_report)
        assert len(result.warnings) > 0
        # Warnings should not be in errors
        warning_lines = {w.line_number for w in result.warnings}
        error_lines = {e.line_number for e in result.errors}
        assert warning_lines.isdisjoint(error_lines)

    def test_truncation_detection(self, parser):
        report = "Job Name: TEST.JOB\nStatus: FAILED\nERROR something\n... continued"
        result = parser.parse(report)
        assert result.is_truncated is True
