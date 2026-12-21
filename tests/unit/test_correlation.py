"""Tests for the multi-report correlation engine — Phase 3."""

from __future__ import annotations

import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.services.correlation import (
    CorrelationEngine,
    CorrelationLink,
    CorrelationCluster,
    MIN_SIMILARITY_SCORE,
    TEMPORAL_WINDOW_MINUTES,
    _common_prefix,
    _tokenize_errors,
    _highest_severity,
)


def _make_inv(
    inv_id: str = "INV-001",
    job_name: str = "JOB_PAYROLL_LOAD",
    environment: str = "PROD",
    failure_category: str = "MISSING_INPUT_FILE",
    severity: str = "HIGH",
    workflow_name: str = "WF_PAYROLL",
    created_at: datetime | None = None,
    errors: list[str] | None = None,
) -> dict:
    return {
        "investigation_id": inv_id,
        "job_name": job_name,
        "environment": environment,
        "failure_category": failure_category,
        "severity": severity,
        "workflow_name": workflow_name,
        "created_at": (created_at or datetime.now(timezone.utc)).isoformat(),
        "errors": errors or [],
    }


@pytest.fixture
def engine(tmp_path):
    return CorrelationEngine(path=tmp_path / "correlations.json")


# ------------------------------------------------------------------
# Helper function tests
# ------------------------------------------------------------------


class TestHelpers:
    def test_common_prefix_matching(self):
        assert _common_prefix("JOB_PAYROLL_LOAD", "JOB_PAYROLL_EXTRACT") == "JOB_PAYROLL"

    def test_common_prefix_no_match(self):
        assert _common_prefix("JOB_A", "TASK_B") == ""

    def test_common_prefix_identical(self):
        assert _common_prefix("JOB_X", "JOB_X") == "JOB_X"

    def test_tokenize_errors(self):
        tokens = _tokenize_errors(["FileNotFoundError: /data/input.csv not found"])
        assert "filenotfounderror" in tokens
        assert "found" in tokens
        assert "data" in tokens

    def test_tokenize_errors_empty(self):
        assert _tokenize_errors([]) == set()

    def test_highest_severity(self):
        assert _highest_severity(["HIGH", "LOW", "MEDIUM"]) == "HIGH"
        assert _highest_severity(["LOW", "INFORMATIONAL"]) == "LOW"
        assert _highest_severity(["UNASSESSED"]) == "UNASSESSED"
        assert _highest_severity([]) == "UNASSESSED"

    def test_highest_severity_critical(self):
        assert _highest_severity(["CRITICAL", "HIGH"]) == "CRITICAL"


# ------------------------------------------------------------------
# Temporal scoring
# ------------------------------------------------------------------


class TestTemporalScoring:
    def test_simultaneous_events(self, engine):
        now = datetime.now(timezone.utc)
        score = engine._temporal_score(now, now)
        assert score == 1.0

    def test_events_outside_window(self, engine):
        now = datetime.now(timezone.utc)
        far = now + timedelta(minutes=TEMPORAL_WINDOW_MINUTES + 1)
        score = engine._temporal_score(now, far)
        assert score == 0.0

    def test_events_half_window(self, engine):
        now = datetime.now(timezone.utc)
        half = now + timedelta(minutes=TEMPORAL_WINDOW_MINUTES / 2)
        score = engine._temporal_score(now, half)
        assert 0.4 <= score <= 0.6

    def test_none_timestamps(self, engine):
        assert engine._temporal_score(None, datetime.now(timezone.utc)) == 0.0
        assert engine._temporal_score(datetime.now(timezone.utc), None) == 0.0
        assert engine._temporal_score(None, None) == 0.0


# ------------------------------------------------------------------
# Category scoring
# ------------------------------------------------------------------


class TestCategoryScoring:
    def test_same_category(self, engine):
        from app.models.schemas import FailureCategory
        score = engine._category_score(
            FailureCategory.MISSING_INPUT_FILE, FailureCategory.MISSING_INPUT_FILE
        )
        assert score == 0.3

    def test_related_categories(self, engine):
        from app.models.schemas import FailureCategory
        score = engine._category_score(
            FailureCategory.SFTP_CONNECTION_FAILURE, FailureCategory.DNS_RESOLUTION_FAILURE
        )
        assert score == 0.15

    def test_unrelated_categories(self, engine):
        from app.models.schemas import FailureCategory
        score = engine._category_score(
            FailureCategory.JOB_TIMEOUT, FailureCategory.PERMISSION_DENIED
        )
        assert score == 0.0


# ------------------------------------------------------------------
# Infrastructure scoring
# ------------------------------------------------------------------


class TestInfrastructureScoring:
    def test_same_job(self, engine):
        inv1 = _make_inv(job_name="JOB_A")
        inv2 = _make_inv(job_name="JOB_A")
        score, reasons = engine._infrastructure_score(inv1, inv2)
        assert score >= 0.3
        assert any("same job" in r for r in reasons)

    def test_related_job_names(self, engine):
        inv1 = _make_inv(job_name="JOB_PAYROLL_LOAD")
        inv2 = _make_inv(job_name="JOB_PAYROLL_EXTRACT")
        score, reasons = engine._infrastructure_score(inv1, inv2)
        assert score >= 0.15
        assert any("related" in r for r in reasons)

    def test_same_environment(self, engine):
        inv1 = _make_inv(environment="PROD")
        inv2 = _make_inv(environment="PROD")
        score, reasons = engine._infrastructure_score(inv1, inv2)
        assert score >= 0.15
        assert any("environment" in r for r in reasons)

    def test_same_workflow(self, engine):
        inv1 = _make_inv(workflow_name="WF_BILLING")
        inv2 = _make_inv(workflow_name="WF_BILLING")
        score, reasons = engine._infrastructure_score(inv1, inv2)
        assert any("workflow" in r for r in reasons)

    def test_no_infrastructure_match(self, engine):
        inv1 = _make_inv(job_name="ALPHA_LOAD", environment="DEV", workflow_name="")
        inv2 = _make_inv(job_name="BETA_EXTRACT", environment="PROD", workflow_name="")
        score, reasons = engine._infrastructure_score(inv1, inv2)
        assert score == 0.0


# ------------------------------------------------------------------
# Error text similarity
# ------------------------------------------------------------------


class TestErrorSimilarity:
    def test_identical_errors(self, engine):
        errors = ["Connection refused on port 22"]
        score = engine._error_text_similarity(errors, errors)
        assert score > 0

    def test_different_errors(self, engine):
        e1 = ["Connection refused on port 22"]
        e2 = ["Segmentation fault in module xyz"]
        score = engine._error_text_similarity(e1, e2)
        # Little overlap
        assert score < 0.1

    def test_empty_errors(self, engine):
        assert engine._error_text_similarity([], ["foo"]) == 0.0
        assert engine._error_text_similarity(["foo"], []) == 0.0


# ------------------------------------------------------------------
# Pair scoring
# ------------------------------------------------------------------


class TestPairScoring:
    def test_highly_correlated_pair(self, engine):
        now = datetime.now(timezone.utc)
        inv1 = _make_inv(inv_id="INV-001", created_at=now)
        inv2 = _make_inv(inv_id="INV-002", created_at=now + timedelta(minutes=5))
        link = engine.score_pair(inv1, inv2)
        assert link.score >= MIN_SIMILARITY_SCORE
        assert len(link.reasons) > 0

    def test_uncorrelated_pair(self, engine):
        now = datetime.now(timezone.utc)
        inv1 = _make_inv(
            inv_id="INV-001", job_name="JOB_A", environment="DEV",
            failure_category="MISSING_INPUT_FILE", created_at=now,
        )
        inv2 = _make_inv(
            inv_id="INV-002", job_name="JOB_B", environment="PROD",
            failure_category="JOB_TIMEOUT",
            created_at=now + timedelta(hours=24),
        )
        link = engine.score_pair(inv1, inv2)
        assert link.score < MIN_SIMILARITY_SCORE


# ------------------------------------------------------------------
# Cluster detection
# ------------------------------------------------------------------


class TestCorrelation:
    def test_no_investigations(self, engine):
        clusters = engine.correlate([])
        assert clusters == []

    def test_single_investigation(self, engine):
        clusters = engine.correlate([_make_inv()])
        assert clusters == []

    def test_two_correlated_investigations(self, engine):
        now = datetime.now(timezone.utc)
        invs = [
            _make_inv(inv_id="INV-001", created_at=now),
            _make_inv(inv_id="INV-002", created_at=now + timedelta(minutes=5)),
        ]
        clusters = engine.correlate(invs)
        assert len(clusters) == 1
        assert len(clusters[0].investigation_ids) == 2
        assert clusters[0].summary  # has a summary

    def test_three_related_investigations(self, engine):
        now = datetime.now(timezone.utc)
        invs = [
            _make_inv(inv_id="INV-001", created_at=now),
            _make_inv(inv_id="INV-002", created_at=now + timedelta(minutes=5)),
            _make_inv(inv_id="INV-003", created_at=now + timedelta(minutes=10)),
        ]
        clusters = engine.correlate(invs)
        assert len(clusters) == 1
        assert len(clusters[0].investigation_ids) == 3

    def test_two_separate_clusters(self, engine):
        now = datetime.now(timezone.utc)
        invs = [
            # Cluster 1: same job, close in time
            _make_inv(inv_id="INV-001", job_name="JOB_A", environment="PROD",
                      failure_category="MISSING_INPUT_FILE", created_at=now),
            _make_inv(inv_id="INV-002", job_name="JOB_A", environment="PROD",
                      failure_category="MISSING_INPUT_FILE",
                      created_at=now + timedelta(minutes=5)),
            # Cluster 2: different job, different env, different time
            _make_inv(inv_id="INV-003", job_name="JOB_B", environment="DEV",
                      failure_category="JOB_TIMEOUT",
                      created_at=now + timedelta(hours=10)),
            _make_inv(inv_id="INV-004", job_name="JOB_B", environment="DEV",
                      failure_category="JOB_TIMEOUT",
                      created_at=now + timedelta(hours=10, minutes=5)),
        ]
        clusters = engine.correlate(invs)
        assert len(clusters) == 2

    def test_uncorrelated_investigations(self, engine):
        now = datetime.now(timezone.utc)
        invs = [
            _make_inv(inv_id="INV-001", job_name="JOB_A", environment="DEV",
                      failure_category="MISSING_INPUT_FILE", created_at=now),
            _make_inv(inv_id="INV-002", job_name="JOB_B", environment="PROD",
                      failure_category="JOB_TIMEOUT",
                      created_at=now + timedelta(hours=24)),
        ]
        clusters = engine.correlate(invs)
        assert len(clusters) == 0

    def test_cluster_persisted(self, engine):
        now = datetime.now(timezone.utc)
        invs = [
            _make_inv(inv_id="INV-001", created_at=now),
            _make_inv(inv_id="INV-002", created_at=now + timedelta(minutes=5)),
        ]
        engine.correlate(invs)
        assert engine.count() == 1

        # Reload from disk
        engine2 = CorrelationEngine(path=engine._path)
        assert engine2.count() == 1

    def test_cluster_has_metadata(self, engine):
        now = datetime.now(timezone.utc)
        invs = [
            _make_inv(inv_id="INV-001", severity="CRITICAL", created_at=now),
            _make_inv(inv_id="INV-002", severity="HIGH", created_at=now + timedelta(minutes=5)),
        ]
        clusters = engine.correlate(invs)
        c = clusters[0]
        assert c.max_severity == "CRITICAL"
        assert len(c.failure_categories) > 0
        assert len(c.environments) > 0

    def test_get_cluster_by_id(self, engine):
        now = datetime.now(timezone.utc)
        invs = [
            _make_inv(inv_id="INV-001", created_at=now),
            _make_inv(inv_id="INV-002", created_at=now + timedelta(minutes=5)),
        ]
        clusters = engine.correlate(invs)
        found = engine.get_cluster(clusters[0].cluster_id)
        assert found is not None
        assert found["cluster_id"] == clusters[0].cluster_id

    def test_get_cluster_not_found(self, engine):
        assert engine.get_cluster("COR-nonexistent") is None

    def test_clear(self, engine):
        now = datetime.now(timezone.utc)
        invs = [
            _make_inv(inv_id="INV-001", created_at=now),
            _make_inv(inv_id="INV-002", created_at=now + timedelta(minutes=5)),
        ]
        engine.correlate(invs)
        assert engine.count() > 0
        engine.clear()
        assert engine.count() == 0
