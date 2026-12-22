"""Tests for input validation utilities."""

import pytest
from app.validation import (
    validate_file_extension,
    validate_report_content,
    validate_upload_size,
    validate_batch_size,
    validate_investigation_id,
    validate_pagination,
    MAX_UPLOAD_SIZE,
    MAX_BATCH_SIZE,
    MAX_TEXT_LENGTH,
    MIN_REPORT_LENGTH,
)


class TestFileExtension:
    def test_valid_txt(self):
        assert validate_file_extension("report.txt") == ".txt"

    def test_valid_log(self):
        assert validate_file_extension("output.log") == ".log"

    def test_valid_json(self):
        assert validate_file_extension("data.json") == ".json"

    def test_invalid_extension(self):
        with pytest.raises(ValueError, match="Unsupported file type"):
            validate_file_extension("file.exe")

    def test_no_extension(self):
        with pytest.raises(ValueError):
            validate_file_extension("noext")


class TestReportContent:
    def test_valid_content(self):
        content = "A" * 50
        assert validate_report_content(content) == content

    def test_empty(self):
        with pytest.raises(ValueError, match="Empty"):
            validate_report_content("")

    def test_whitespace_only(self):
        with pytest.raises(ValueError, match="Empty"):
            validate_report_content("   \n  ")

    def test_too_short(self):
        with pytest.raises(ValueError, match="too short"):
            validate_report_content("hi")

    def test_too_long(self):
        with pytest.raises(ValueError, match="too large"):
            validate_report_content("x" * (MAX_TEXT_LENGTH + 1))

    def test_strips_whitespace(self):
        result = validate_report_content("   " + "x" * 30 + "   ")
        assert not result.startswith(" ")


class TestUploadSize:
    def test_valid_size(self):
        validate_upload_size(1000)  # No exception

    def test_too_large(self):
        with pytest.raises(ValueError, match="too large"):
            validate_upload_size(MAX_UPLOAD_SIZE + 1)


class TestBatchSize:
    def test_valid(self):
        validate_batch_size(5)

    def test_zero(self):
        with pytest.raises(ValueError, match="No files"):
            validate_batch_size(0)

    def test_too_many(self):
        with pytest.raises(ValueError, match="Too many"):
            validate_batch_size(MAX_BATCH_SIZE + 1)


class TestInvestigationId:
    def test_valid(self):
        assert validate_investigation_id("INV-abc-123") == "INV-abc-123"

    def test_empty(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            validate_investigation_id("")

    def test_too_long(self):
        with pytest.raises(ValueError, match="too long"):
            validate_investigation_id("x" * 101)

    def test_strips(self):
        assert validate_investigation_id("  INV-1  ") == "INV-1"


class TestPagination:
    def test_valid(self):
        assert validate_pagination(0, 50) == (0, 50)

    def test_negative_offset(self):
        with pytest.raises(ValueError, match="Offset"):
            validate_pagination(-1, 10)

    def test_zero_limit(self):
        with pytest.raises(ValueError, match="Limit must be >= 1"):
            validate_pagination(0, 0)

    def test_limit_too_high(self):
        with pytest.raises(ValueError, match="Limit must be <= 500"):
            validate_pagination(0, 501)
