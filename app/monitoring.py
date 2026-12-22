"""Lightweight application monitoring for OpsPilot AI.

Tracks investigation counts, latencies, error rates, and system health.
No external dependencies — uses in-memory counters with optional file export.
"""

import json
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any


@dataclass
class InvestigationMetric:
    """A single investigation timing record."""

    investigation_id: str
    failure_category: str
    duration_ms: float
    success: bool
    timestamp: str = ""

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat()


class MetricsCollector:
    """Collects and reports application metrics.

    Thread-safe. Keeps recent metrics in memory and can export to JSON.
    """

    MAX_RECENT = 1000  # Keep last N metrics in memory

    def __init__(self):
        self._lock = Lock()
        self._investigation_metrics: list[InvestigationMetric] = []
        self._counters: dict[str, int] = defaultdict(int)
        self._start_time = datetime.now(timezone.utc)

    def record_investigation(
        self,
        investigation_id: str,
        failure_category: str,
        duration_ms: float,
        success: bool,
    ) -> None:
        """Record an investigation completion."""
        metric = InvestigationMetric(
            investigation_id=investigation_id,
            failure_category=failure_category,
            duration_ms=duration_ms,
            success=success,
        )
        with self._lock:
            self._investigation_metrics.append(metric)
            if len(self._investigation_metrics) > self.MAX_RECENT:
                self._investigation_metrics = self._investigation_metrics[-self.MAX_RECENT :]
            self._counters["investigations_total"] += 1
            if success:
                self._counters["investigations_success"] += 1
            else:
                self._counters["investigations_failed"] += 1
            self._counters[f"category_{failure_category}"] += 1

    def increment(self, counter_name: str, amount: int = 1) -> None:
        """Increment a named counter."""
        with self._lock:
            self._counters[counter_name] += amount

    def get_stats(self) -> dict[str, Any]:
        """Return current metrics summary."""
        with self._lock:
            recent = self._investigation_metrics[-100:]
            durations = [m.duration_ms for m in recent]
            avg_duration = sum(durations) / len(durations) if durations else 0.0
            uptime = (datetime.now(timezone.utc) - self._start_time).total_seconds()

            return {
                "uptime_seconds": round(uptime, 1),
                "counters": dict(self._counters),
                "recent_investigation_count": len(recent),
                "avg_investigation_duration_ms": round(avg_duration, 1),
                "min_investigation_duration_ms": round(min(durations), 1) if durations else 0.0,
                "max_investigation_duration_ms": round(max(durations), 1) if durations else 0.0,
            }

    def export_json(self, path: Path) -> None:
        """Export current metrics to a JSON file."""
        stats = self.get_stats()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(stats, indent=2))

    def clear(self) -> None:
        """Reset all metrics (for testing)."""
        with self._lock:
            self._investigation_metrics.clear()
            self._counters.clear()
            self._start_time = datetime.now(timezone.utc)


# Singleton
_collector: MetricsCollector | None = None


def get_metrics() -> MetricsCollector:
    """Get or create the global metrics collector."""
    global _collector
    if _collector is None:
        _collector = MetricsCollector()
    return _collector
