"""Tests for application monitoring."""

import pytest
from app.monitoring import MetricsCollector, get_metrics


@pytest.fixture
def collector():
    return MetricsCollector()


class TestMetricsCollector:
    def test_record_investigation(self, collector):
        collector.record_investigation("INV-1", "MISSING_INPUT_FILE", 150.5, True)
        stats = collector.get_stats()
        assert stats["counters"]["investigations_total"] == 1
        assert stats["counters"]["investigations_success"] == 1
        assert stats["avg_investigation_duration_ms"] == 150.5

    def test_record_failed(self, collector):
        collector.record_investigation("INV-1", "UNKNOWN", 200.0, False)
        stats = collector.get_stats()
        assert stats["counters"]["investigations_failed"] == 1

    def test_multiple_records(self, collector):
        collector.record_investigation("INV-1", "MISSING_INPUT_FILE", 100.0, True)
        collector.record_investigation("INV-2", "JOB_TIMEOUT", 200.0, True)
        stats = collector.get_stats()
        assert stats["counters"]["investigations_total"] == 2
        assert stats["avg_investigation_duration_ms"] == 150.0

    def test_increment_counter(self, collector):
        collector.increment("api_requests")
        collector.increment("api_requests")
        stats = collector.get_stats()
        assert stats["counters"]["api_requests"] == 2

    def test_uptime(self, collector):
        stats = collector.get_stats()
        assert stats["uptime_seconds"] >= 0

    def test_clear(self, collector):
        collector.record_investigation("INV-1", "X", 100, True)
        collector.clear()
        stats = collector.get_stats()
        assert stats["counters"] == {}

    def test_export_json(self, collector, tmp_path):
        collector.record_investigation("INV-1", "X", 100, True)
        path = tmp_path / "metrics.json"
        collector.export_json(path)
        assert path.exists()
        import json
        data = json.loads(path.read_text(encoding="utf-8"))
        assert "counters" in data

    def test_max_recent_cap(self, collector):
        for i in range(1100):
            collector.record_investigation(f"INV-{i}", "X", 10.0, True)
        stats = collector.get_stats()
        assert stats["recent_investigation_count"] == 100  # capped at 100 for display


class TestLogging:
    def test_structured_formatter(self):
        from app.logging_config import StructuredFormatter
        import logging

        fmt = StructuredFormatter()
        record = logging.LogRecord("test", logging.INFO, "", 0, "hello", (), None)
        output = fmt.format(record)
        import json
        data = json.loads(output)
        assert data["message"] == "hello"
        assert data["level"] == "INFO"

    def test_get_logger(self):
        from app.logging_config import get_logger
        log = get_logger("test_module")
        assert log.name == "opspilot.test_module"
