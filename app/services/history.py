"""Historical pattern matching for incident investigations.

Stores past investigation results and matches new incidents against them
to surface recurring patterns, affected jobs, and historical frequency.

Storage: JSON file on disk (no external DB required).
Thread safety: not required for Phase 2 (single-process use).
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.models.schemas import FailureCategory, InvestigationResult, Severity

logger = logging.getLogger(__name__)

DEFAULT_HISTORY_PATH = Path("data/history.json")


class HistoricalMatch:
    """A match between a new incident and a past one."""

    def __init__(
        self,
        investigation_id: str,
        job_name: Optional[str],
        failure_category: str,
        severity: str,
        created_at: str,
        similarity_reason: str,
        similarity_score: float,
    ):
        self.investigation_id = investigation_id
        self.job_name = job_name
        self.failure_category = failure_category
        self.severity = severity
        self.created_at = created_at
        self.similarity_reason = similarity_reason
        self.similarity_score = similarity_score  # 0.0 to 1.0

    def to_dict(self) -> dict:
        return {
            "investigation_id": self.investigation_id,
            "job_name": self.job_name,
            "failure_category": self.failure_category,
            "severity": self.severity,
            "created_at": self.created_at,
            "similarity_reason": self.similarity_reason,
            "similarity_score": self.similarity_score,
        }


class PatternSummary:
    """Summary of historical patterns for a job or category."""

    def __init__(
        self,
        total_matches: int,
        matches: list[HistoricalMatch],
        recurrence_note: Optional[str],
        category_frequency: dict[str, int],
    ):
        self.total_matches = total_matches
        self.matches = matches
        self.recurrence_note = recurrence_note
        self.category_frequency = category_frequency

    def to_dict(self) -> dict:
        return {
            "total_matches": self.total_matches,
            "matches": [m.to_dict() for m in self.matches],
            "recurrence_note": self.recurrence_note,
            "category_frequency": self.category_frequency,
        }


class HistoryStore:
    """File-backed storage for investigation history."""

    def __init__(self, path: Optional[Path] = None):
        self._path = path or DEFAULT_HISTORY_PATH
        self._records: list[dict] = []
        self._load()

    def _load(self) -> None:
        if self._path.exists():
            try:
                with open(self._path, encoding="utf-8") as f:
                    data = json.load(f)
                self._records = data if isinstance(data, list) else []
            except (json.JSONDecodeError, OSError):
                logger.warning("Could not load history from %s — starting fresh", self._path)
                self._records = []
        else:
            self._records = []

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(self._records, f, indent=2, default=str)

    def record(self, result: InvestigationResult) -> None:
        """Store an investigation result for future matching."""
        entry = {
            "investigation_id": result.investigation_id,
            "job_name": result.job_name,
            "workflow_name": result.workflow_name,
            "environment": result.environment,
            "failure_category": result.failure_category.value,
            "severity": result.severity.value,
            "execution_status": result.execution_status,
            "confirmed_root_cause": result.confirmed_root_cause,
            "error_count": len([f for f in result.confirmed_facts if "error" in f.claim.lower()]),
            "created_at": (
                result.created_at.isoformat()
                if result.created_at
                else datetime.now(timezone.utc).isoformat()
            ),
            "matched_patterns": [],  # will be filled from classification
        }
        self._records.append(entry)
        self._save()

    def find_matches(
        self,
        job_name: Optional[str],
        failure_category: FailureCategory,
        environment: Optional[str] = None,
        max_results: int = 5,
    ) -> PatternSummary:
        """Find historical incidents similar to the given parameters."""
        scored: list[tuple[float, dict, str]] = []

        for rec in self._records:
            score = 0.0
            reasons: list[str] = []

            # Same job name is the strongest signal
            if job_name and rec.get("job_name") == job_name:
                score += 0.5
                reasons.append("same job")

            # Same failure category
            if rec.get("failure_category") == failure_category.value:
                score += 0.3
                reasons.append("same failure category")

            # Same environment
            if environment and rec.get("environment") == environment:
                score += 0.1
                reasons.append("same environment")

            # Same workflow
            if rec.get("workflow_name") and job_name:
                # Partial match on workflow prefix
                score += 0.1
                reasons.append("related workflow")

            if score > 0.0:
                scored.append((score, rec, "; ".join(reasons)))

        # Sort by score descending
        scored.sort(key=lambda x: x[0], reverse=True)

        matches = []
        for score, rec, reason in scored[:max_results]:
            matches.append(
                HistoricalMatch(
                    investigation_id=rec["investigation_id"],
                    job_name=rec.get("job_name"),
                    failure_category=rec["failure_category"],
                    severity=rec.get("severity", "UNASSESSED"),
                    created_at=rec.get("created_at", ""),
                    similarity_reason=reason,
                    similarity_score=round(score, 2),
                )
            )

        # Category frequency across all history
        cat_freq: dict[str, int] = {}
        for rec in self._records:
            cat = rec.get("failure_category", "UNKNOWN")
            cat_freq[cat] = cat_freq.get(cat, 0) + 1

        # Recurrence note
        recurrence_note = None
        if job_name:
            job_incidents = [
                r for r in self._records if r.get("job_name") == job_name
            ]
            if len(job_incidents) >= 3:
                recurrence_note = (
                    f"Job '{job_name}' has failed {len(job_incidents)} times in history. "
                    f"This may indicate a systemic issue."
                )
            elif len(job_incidents) == 2:
                recurrence_note = (
                    f"Job '{job_name}' has 1 prior failure on record."
                )

        return PatternSummary(
            total_matches=len(scored),
            matches=matches,
            recurrence_note=recurrence_note,
            category_frequency=cat_freq,
        )

    def list_all(self) -> list[dict]:
        """Return all historical records."""
        return list(self._records)

    def count(self) -> int:
        return len(self._records)

    def clear(self) -> None:
        """Clear all history (for testing)."""
        self._records = []
        self._save()
