"""Performance baseline tests for the investigation pipeline.

These tests verify that processing remains within acceptable time limits.
They establish baselines for Phase 1 and catch regressions.
"""

import time
from pathlib import Path

import pytest

from app.classifiers.failure_classifier import FailureClassifier
from app.models.llm_provider import RulesOnlyProvider
from app.parsers.report_parser import ReportParser
from app.services.investigator import InvestigationService

SYNTHETIC_DIR = Path(__file__).parent.parent.parent / "data" / "synthetic"

# Performance thresholds (seconds)
PARSE_MAX_TIME = 0.1  # 100ms per report
CLASSIFY_MAX_TIME = 0.05  # 50ms per report
INVESTIGATE_MAX_TIME = 0.5  # 500ms per full investigation


@pytest.fixture
def parser():
    return ReportParser()


@pytest.fixture
def classifier():
    return FailureClassifier()


@pytest.fixture
def investigator():
    return InvestigationService(llm_provider=RulesOnlyProvider())


class TestParserPerformance:
    def test_parse_all_reports_within_threshold(self, parser):
        """Each report should parse in under 100ms."""
        for report_file in sorted(SYNTHETIC_DIR.glob("report_*.txt")):
            text = report_file.read_text(encoding="utf-8")
            start = time.perf_counter()
            parser.parse(text)
            elapsed = time.perf_counter() - start
            assert elapsed < PARSE_MAX_TIME, (
                f"Parsing {report_file.name} took {elapsed:.4f}s "
                f"(threshold: {PARSE_MAX_TIME}s)"
            )

    def test_parse_large_synthetic_report(self, parser):
        """Parser should handle a 1000-line report within threshold."""
        lines = ["Job Name: PERF.TEST\nStatus: FAILED\n"]
        for i in range(1000):
            lines.append(f"2027-01-01 00:00:{i%60:02d} ERROR  Error on line {i}\n")
        large_report = "\n".join(lines)

        start = time.perf_counter()
        result = parser.parse(large_report)
        elapsed = time.perf_counter() - start

        assert elapsed < 1.0, (
            f"Parsing 1000-line report took {elapsed:.4f}s (threshold: 1.0s)"
        )
        assert len(result.errors) >= 1000


class TestClassifierPerformance:
    def test_classify_all_reports_within_threshold(self, parser, classifier):
        """Each report should classify in under 50ms."""
        for report_file in sorted(SYNTHETIC_DIR.glob("report_*.txt")):
            text = report_file.read_text(encoding="utf-8")
            parsed = parser.parse(text)
            start = time.perf_counter()
            classifier.classify(parsed)
            elapsed = time.perf_counter() - start
            assert elapsed < CLASSIFY_MAX_TIME, (
                f"Classifying {report_file.name} took {elapsed:.4f}s "
                f"(threshold: {CLASSIFY_MAX_TIME}s)"
            )


class TestInvestigationPerformance:
    @pytest.mark.asyncio
    async def test_investigate_all_reports_within_threshold(self, investigator):
        """Full investigation of each report should complete in under 500ms."""
        for report_file in sorted(SYNTHETIC_DIR.glob("report_*.txt")):
            text = report_file.read_text(encoding="utf-8")
            start = time.perf_counter()
            await investigator.investigate(text)
            elapsed = time.perf_counter() - start
            assert elapsed < INVESTIGATE_MAX_TIME, (
                f"Investigating {report_file.name} took {elapsed:.4f}s "
                f"(threshold: {INVESTIGATE_MAX_TIME}s)"
            )

    @pytest.mark.asyncio
    async def test_batch_investigation_throughput(self, investigator):
        """Process all 10 reports sequentially in under 3 seconds."""
        reports = []
        for report_file in sorted(SYNTHETIC_DIR.glob("report_*.txt")):
            reports.append(report_file.read_text(encoding="utf-8"))

        start = time.perf_counter()
        for text in reports:
            await investigator.investigate(text)
        elapsed = time.perf_counter() - start

        assert elapsed < 3.0, (
            f"Batch investigation of {len(reports)} reports took {elapsed:.4f}s "
            f"(threshold: 3.0s)"
        )
