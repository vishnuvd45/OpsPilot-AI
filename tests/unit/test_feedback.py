"""Tests for operator feedback loop."""

import pytest
from datetime import datetime, timezone
from pathlib import Path

from app.models.schemas import (
    ConfidenceAssessment,
    ConfidenceLevel,
    FailureCategory,
    FeedbackAction,
    InvestigationResult,
    InvestigationStatus,
    OperatorFeedback,
    Severity,
)
from app.services.feedback import FeedbackStore


@pytest.fixture
def tmp_feedback(tmp_path):
    """Create a FeedbackStore backed by a temp file."""
    return FeedbackStore(path=tmp_path / "test_feedback.json")


def _make_investigation_dict(
    inv_id: str = "INV-TEST-001",
    job_name: str = "TEST_JOB",
    category: FailureCategory = FailureCategory.MISSING_INPUT_FILE,
    severity: Severity = Severity.HIGH,
) -> dict:
    """Create a minimal investigation result dict for testing."""
    result = InvestigationResult(
        investigation_id=inv_id,
        job_name=job_name,
        failure_category=category,
        severity=severity,
        execution_status="FAILED",
        confidence=ConfidenceAssessment(
            classification=ConfidenceLevel.HIGH,
            root_cause=ConfidenceLevel.MEDIUM,
        ),
        status=InvestigationStatus.AWAITING_OPERATOR_REVIEW,
        recommended_checks=["Check file path", "Verify upstream job"],
        created_at=datetime.now(timezone.utc),
    )
    return result.model_dump(mode="json")


def _make_feedback(
    inv_id: str = "INV-TEST-001",
    action: FeedbackAction = FeedbackAction.ACCEPT,
    **kwargs,
) -> OperatorFeedback:
    return OperatorFeedback(
        feedback_id="",
        investigation_id=inv_id,
        action=action,
        **kwargs,
    )


class TestAcceptFeedback:
    def test_accept_closes_investigation(self, tmp_feedback):
        inv = _make_investigation_dict()
        fb = _make_feedback(action=FeedbackAction.ACCEPT)
        updated = tmp_feedback.submit(fb, inv)
        assert updated["status"] == InvestigationStatus.CLOSED.value

    def test_accept_preserves_category(self, tmp_feedback):
        inv = _make_investigation_dict()
        fb = _make_feedback(action=FeedbackAction.ACCEPT)
        updated = tmp_feedback.submit(fb, inv)
        assert updated["failure_category"] == FailureCategory.MISSING_INPUT_FILE.value

    def test_accept_with_notes(self, tmp_feedback):
        inv = _make_investigation_dict()
        fb = _make_feedback(
            action=FeedbackAction.ACCEPT,
            notes="Confirmed: file was late from vendor.",
        )
        updated = tmp_feedback.submit(fb, inv)
        assert updated["status"] == InvestigationStatus.CLOSED.value
        assert len(updated["operator_feedback"]) == 1
        assert updated["operator_feedback"][0]["notes"] == "Confirmed: file was late from vendor."


class TestRejectFeedback:
    def test_reject_closes_investigation(self, tmp_feedback):
        inv = _make_investigation_dict()
        fb = _make_feedback(action=FeedbackAction.REJECT)
        updated = tmp_feedback.submit(fb, inv)
        assert updated["status"] == InvestigationStatus.CLOSED.value

    def test_reject_updates_category(self, tmp_feedback):
        inv = _make_investigation_dict()
        fb = _make_feedback(
            action=FeedbackAction.REJECT,
            corrected_category=FailureCategory.SFTP_CONNECTION_FAILURE,
        )
        updated = tmp_feedback.submit(fb, inv)
        assert updated["failure_category"] == FailureCategory.SFTP_CONNECTION_FAILURE.value

    def test_reject_updates_root_cause(self, tmp_feedback):
        inv = _make_investigation_dict()
        fb = _make_feedback(
            action=FeedbackAction.REJECT,
            corrected_root_cause="Actually a DNS issue, not missing file.",
        )
        updated = tmp_feedback.submit(fb, inv)
        assert updated["confirmed_root_cause"] == "Actually a DNS issue, not missing file."

    def test_reject_updates_severity(self, tmp_feedback):
        inv = _make_investigation_dict()
        fb = _make_feedback(
            action=FeedbackAction.REJECT,
            corrected_severity=Severity.CRITICAL,
        )
        updated = tmp_feedback.submit(fb, inv)
        assert updated["severity"] == Severity.CRITICAL.value

    def test_reject_updates_all_fields(self, tmp_feedback):
        inv = _make_investigation_dict()
        fb = _make_feedback(
            action=FeedbackAction.REJECT,
            corrected_category=FailureCategory.DNS_RESOLUTION_FAILURE,
            corrected_severity=Severity.CRITICAL,
            corrected_root_cause="DNS outage on internal resolver",
            notes="Happened last week too.",
        )
        updated = tmp_feedback.submit(fb, inv)
        assert updated["failure_category"] == FailureCategory.DNS_RESOLUTION_FAILURE.value
        assert updated["severity"] == Severity.CRITICAL.value
        assert updated["confirmed_root_cause"] == "DNS outage on internal resolver"
        assert updated["status"] == InvestigationStatus.CLOSED.value


class TestModifyFeedback:
    def test_modify_closes_investigation(self, tmp_feedback):
        inv = _make_investigation_dict()
        fb = _make_feedback(action=FeedbackAction.MODIFY)
        updated = tmp_feedback.submit(fb, inv)
        assert updated["status"] == InvestigationStatus.CLOSED.value

    def test_modify_updates_severity(self, tmp_feedback):
        inv = _make_investigation_dict(severity=Severity.MEDIUM)
        fb = _make_feedback(
            action=FeedbackAction.MODIFY,
            corrected_severity=Severity.CRITICAL,
        )
        updated = tmp_feedback.submit(fb, inv)
        assert updated["severity"] == Severity.CRITICAL.value

    def test_modify_updates_root_cause(self, tmp_feedback):
        inv = _make_investigation_dict()
        fb = _make_feedback(
            action=FeedbackAction.MODIFY,
            corrected_root_cause="File was present but zero bytes.",
        )
        updated = tmp_feedback.submit(fb, inv)
        assert updated["confirmed_root_cause"] == "File was present but zero bytes."

    def test_modify_adds_recommendations(self, tmp_feedback):
        inv = _make_investigation_dict()
        original_checks = len(inv["recommended_checks"])
        fb = _make_feedback(
            action=FeedbackAction.MODIFY,
            additional_recommendations=["Check disk space on NAS"],
        )
        updated = tmp_feedback.submit(fb, inv)
        assert len(updated["recommended_checks"]) == original_checks + 1
        assert "Check disk space on NAS" in updated["recommended_checks"]


class TestEscalateFeedback:
    def test_escalate_sets_status(self, tmp_feedback):
        inv = _make_investigation_dict()
        fb = _make_feedback(action=FeedbackAction.ESCALATE)
        updated = tmp_feedback.submit(fb, inv)
        assert updated["status"] == InvestigationStatus.ESCALATED.value

    def test_escalate_with_notes(self, tmp_feedback):
        inv = _make_investigation_dict()
        fb = _make_feedback(
            action=FeedbackAction.ESCALATE,
            notes="Need DBA team to investigate lock contention.",
        )
        updated = tmp_feedback.submit(fb, inv)
        assert updated["status"] == InvestigationStatus.ESCALATED.value
        assert updated["operator_feedback"][0]["notes"] == "Need DBA team to investigate lock contention."


class TestFeedbackPersistence:
    def test_feedback_persists_to_file(self, tmp_path):
        path = tmp_path / "persist_feedback.json"
        store = FeedbackStore(path=path)
        inv = _make_investigation_dict()
        fb = _make_feedback(action=FeedbackAction.ACCEPT)
        store.submit(fb, inv)
        assert path.exists()

        # Reload from disk
        store2 = FeedbackStore(path=path)
        assert store2.count() == 1

    def test_feedback_count(self, tmp_feedback):
        assert tmp_feedback.count() == 0
        inv = _make_investigation_dict()
        tmp_feedback.submit(
            _make_feedback(action=FeedbackAction.ACCEPT), inv
        )
        assert tmp_feedback.count() == 1

    def test_clear(self, tmp_feedback):
        inv = _make_investigation_dict()
        tmp_feedback.submit(
            _make_feedback(action=FeedbackAction.ACCEPT), inv
        )
        tmp_feedback.clear()
        assert tmp_feedback.count() == 0

    def test_handles_corrupt_file(self, tmp_path):
        path = tmp_path / "corrupt.json"
        path.write_text("not json {{{{")
        store = FeedbackStore(path=path)
        assert store.count() == 0

    def test_handles_missing_file(self, tmp_path):
        store = FeedbackStore(path=tmp_path / "nonexistent.json")
        assert store.count() == 0


class TestGetFeedback:
    def test_get_feedback_for_investigation(self, tmp_feedback):
        inv = _make_investigation_dict(inv_id="INV-A")
        tmp_feedback.submit(
            _make_feedback(inv_id="INV-A", action=FeedbackAction.ACCEPT), inv
        )
        inv2 = _make_investigation_dict(inv_id="INV-B")
        tmp_feedback.submit(
            _make_feedback(inv_id="INV-B", action=FeedbackAction.REJECT), inv2
        )

        result = tmp_feedback.get_feedback("INV-A")
        assert len(result) == 1
        assert result[0]["action"] == FeedbackAction.ACCEPT.value

    def test_get_feedback_empty(self, tmp_feedback):
        result = tmp_feedback.get_feedback("NONEXISTENT")
        assert result == []

    def test_multiple_feedbacks_same_investigation(self, tmp_feedback):
        inv = _make_investigation_dict(inv_id="INV-MULTI")
        tmp_feedback.submit(
            _make_feedback(inv_id="INV-MULTI", action=FeedbackAction.ESCALATE, notes="First look"),
            inv,
        )
        tmp_feedback.submit(
            _make_feedback(inv_id="INV-MULTI", action=FeedbackAction.ACCEPT, notes="Resolved"),
            inv,
        )
        result = tmp_feedback.get_feedback("INV-MULTI")
        assert len(result) == 2


class TestFeedbackStats:
    def test_stats_empty(self, tmp_feedback):
        stats = tmp_feedback.get_stats()
        assert stats["total_feedback"] == 0
        assert stats["acceptance_rate"] == 0.0

    def test_stats_all_accepted(self, tmp_feedback):
        for i in range(5):
            inv = _make_investigation_dict(inv_id=f"INV-{i}")
            tmp_feedback.submit(
                _make_feedback(inv_id=f"INV-{i}", action=FeedbackAction.ACCEPT),
                inv,
            )
        stats = tmp_feedback.get_stats()
        assert stats["total_feedback"] == 5
        assert stats["acceptance_rate"] == 1.0
        assert stats["rejection_rate"] == 0.0

    def test_stats_mixed(self, tmp_feedback):
        actions = [
            FeedbackAction.ACCEPT,
            FeedbackAction.ACCEPT,
            FeedbackAction.REJECT,
            FeedbackAction.MODIFY,
            FeedbackAction.ESCALATE,
        ]
        for i, action in enumerate(actions):
            inv = _make_investigation_dict(inv_id=f"INV-{i}")
            kwargs = {}
            if action == FeedbackAction.REJECT:
                kwargs["corrected_category"] = FailureCategory.SFTP_CONNECTION_FAILURE
            tmp_feedback.submit(
                _make_feedback(inv_id=f"INV-{i}", action=action, **kwargs),
                inv,
            )
        stats = tmp_feedback.get_stats()
        assert stats["total_feedback"] == 5
        assert stats["acceptance_rate"] == 0.4
        assert stats["rejection_rate"] == 0.2
        assert stats["modification_rate"] == 0.2
        assert stats["escalation_rate"] == 0.2

    def test_stats_common_corrections(self, tmp_feedback):
        for i in range(3):
            inv = _make_investigation_dict(inv_id=f"INV-{i}")
            tmp_feedback.submit(
                _make_feedback(
                    inv_id=f"INV-{i}",
                    action=FeedbackAction.REJECT,
                    corrected_category=FailureCategory.DNS_RESOLUTION_FAILURE,
                ),
                inv,
            )
        stats = tmp_feedback.get_stats()
        assert len(stats["common_corrections"]) >= 1
        assert stats["common_corrections"][0]["category"] == FailureCategory.DNS_RESOLUTION_FAILURE.value
        assert stats["common_corrections"][0]["count"] == 3


class TestFeedbackIdAssignment:
    def test_feedback_gets_id(self, tmp_feedback):
        inv = _make_investigation_dict()
        fb = _make_feedback(action=FeedbackAction.ACCEPT)
        updated = tmp_feedback.submit(fb, inv)
        assert updated["operator_feedback"][0]["feedback_id"].startswith("FB-")

    def test_feedback_gets_timestamp(self, tmp_feedback):
        inv = _make_investigation_dict()
        fb = _make_feedback(action=FeedbackAction.ACCEPT)
        updated = tmp_feedback.submit(fb, inv)
        assert updated["operator_feedback"][0]["created_at"] is not None


class TestOperatorId:
    def test_feedback_records_operator(self, tmp_feedback):
        inv = _make_investigation_dict()
        fb = _make_feedback(
            action=FeedbackAction.ACCEPT,
            operator_id="ops-team-lead",
        )
        updated = tmp_feedback.submit(fb, inv)
        assert updated["operator_feedback"][0]["operator_id"] == "ops-team-lead"
