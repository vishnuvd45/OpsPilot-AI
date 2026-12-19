"""Tests for historical pattern matching."""

import json
import pytest
from datetime import datetime, timezone
from pathlib import Path

from app.models.schemas import (
    ConfidenceAssessment,
    ConfidenceLevel,
    FailureCategory,
    InvestigationResult,
    Severity,
)
from app.services.history import HistoryStore


@pytest.fixture
def tmp_history(tmp_path):
    """Create a HistoryStore backed by a temp file."""
    return HistoryStore(path=tmp_path / "test_history.json")


def _make_result(
    inv_id: str = "INV-TEST-001",
    job_name: str = "TEST_JOB",
    category: FailureCategory = FailureCategory.MISSING_INPUT_FILE,
    severity: Severity = Severity.HIGH,
    environment: str = "PROD",
) -> InvestigationResult:
    return InvestigationResult(
        investigation_id=inv_id,
        job_name=job_name,
        environment=environment,
        failure_category=category,
        severity=severity,
        execution_status="FAILED",
        confidence=ConfidenceAssessment(
            classification=ConfidenceLevel.HIGH,
            root_cause=ConfidenceLevel.MEDIUM,
        ),
        created_at=datetime.now(timezone.utc),
    )


class TestHistoryRecord:
    def test_record_and_count(self, tmp_history):
        assert tmp_history.count() == 0
        result = _make_result()
        tmp_history.record(result)
        assert tmp_history.count() == 1

    def test_record_persists_to_file(self, tmp_path):
        path = tmp_path / "persist_test.json"
        store = HistoryStore(path=path)
        store.record(_make_result())
        assert path.exists()

        # Reload from disk
        store2 = HistoryStore(path=path)
        assert store2.count() == 1

    def test_record_multiple(self, tmp_history):
        for i in range(5):
            tmp_history.record(_make_result(inv_id=f"INV-{i}"))
        assert tmp_history.count() == 5

    def test_clear(self, tmp_history):
        tmp_history.record(_make_result())
        tmp_history.clear()
        assert tmp_history.count() == 0


class TestHistoryMatching:
    def test_match_by_job_name(self, tmp_history):
        tmp_history.record(_make_result(job_name="PAYROLL_RUN"))
        matches = tmp_history.find_matches(
            job_name="PAYROLL_RUN",
            failure_category=FailureCategory.UNKNOWN,
        )
        assert matches.total_matches >= 1
        assert matches.matches[0].job_name == "PAYROLL_RUN"
        assert "same job" in matches.matches[0].similarity_reason

    def test_match_by_category(self, tmp_history):
        tmp_history.record(
            _make_result(category=FailureCategory.SFTP_CONNECTION_FAILURE)
        )
        matches = tmp_history.find_matches(
            job_name=None,
            failure_category=FailureCategory.SFTP_CONNECTION_FAILURE,
        )
        assert matches.total_matches >= 1
        assert "same failure category" in matches.matches[0].similarity_reason

    def test_match_by_job_and_category(self, tmp_history):
        tmp_history.record(
            _make_result(
                job_name="ETL_LOAD",
                category=FailureCategory.MISSING_INPUT_FILE,
            )
        )
        matches = tmp_history.find_matches(
            job_name="ETL_LOAD",
            failure_category=FailureCategory.MISSING_INPUT_FILE,
        )
        assert matches.total_matches >= 1
        assert matches.matches[0].similarity_score >= 0.7

    def test_no_matches(self, tmp_history):
        tmp_history.record(_make_result(job_name="JOB_A"))
        matches = tmp_history.find_matches(
            job_name="COMPLETELY_DIFFERENT",
            failure_category=FailureCategory.DNS_RESOLUTION_FAILURE,
        )
        assert matches.total_matches == 0

    def test_max_results_limit(self, tmp_history):
        for i in range(10):
            tmp_history.record(
                _make_result(
                    inv_id=f"INV-{i}",
                    job_name="REPEATED_JOB",
                )
            )
        matches = tmp_history.find_matches(
            job_name="REPEATED_JOB",
            failure_category=FailureCategory.MISSING_INPUT_FILE,
            max_results=3,
        )
        assert len(matches.matches) == 3


class TestRecurrenceDetection:
    def test_recurrence_note_after_three(self, tmp_history):
        for i in range(3):
            tmp_history.record(
                _make_result(inv_id=f"INV-{i}", job_name="FLAKY_JOB")
            )
        matches = tmp_history.find_matches(
            job_name="FLAKY_JOB",
            failure_category=FailureCategory.MISSING_INPUT_FILE,
        )
        assert matches.recurrence_note is not None
        assert "3 times" in matches.recurrence_note

    def test_no_recurrence_note_for_single(self, tmp_history):
        tmp_history.record(_make_result(job_name="ONE_TIME_JOB"))
        matches = tmp_history.find_matches(
            job_name="ONE_TIME_JOB",
            failure_category=FailureCategory.MISSING_INPUT_FILE,
        )
        assert matches.recurrence_note is None


class TestCategoryFrequency:
    def test_category_frequency_tracking(self, tmp_history):
        tmp_history.record(
            _make_result(category=FailureCategory.MISSING_INPUT_FILE)
        )
        tmp_history.record(
            _make_result(inv_id="INV-2", category=FailureCategory.MISSING_INPUT_FILE)
        )
        tmp_history.record(
            _make_result(inv_id="INV-3", category=FailureCategory.SFTP_CONNECTION_FAILURE)
        )
        matches = tmp_history.find_matches(
            job_name=None,
            failure_category=FailureCategory.MISSING_INPUT_FILE,
        )
        assert matches.category_frequency["MISSING_INPUT_FILE"] == 2
        assert matches.category_frequency["SFTP_CONNECTION_FAILURE"] == 1


class TestCorruptedHistory:
    def test_handles_corrupt_file(self, tmp_path):
        path = tmp_path / "corrupt.json"
        path.write_text("not valid json {{{")
        store = HistoryStore(path=path)
        assert store.count() == 0  # Graceful recovery

    def test_handles_missing_file(self, tmp_path):
        store = HistoryStore(path=tmp_path / "nonexistent.json")
        assert store.count() == 0
