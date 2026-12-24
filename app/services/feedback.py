"""Operator feedback loop for investigation results.

Allows operators to accept, reject, modify, or escalate investigation
findings. Feedback is stored in a JSON file and applied to update
investigation status and details.

Storage: JSON file on disk (consistent with HistoryStore pattern).
"""

from __future__ import annotations

import json
import logging
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.models.schemas import (
    FeedbackAction,
    InvestigationStatus,
    OperatorFeedback,
)

logger = logging.getLogger(__name__)

DEFAULT_FEEDBACK_PATH = Path("data/feedback.json")


class FeedbackStore:
    """File-backed storage for operator feedback on investigations."""

    def __init__(self, path: Optional[Path] = None):
        self._path = path or DEFAULT_FEEDBACK_PATH
        self._records: list[dict] = []
        self._load()

    def _load(self) -> None:
        if self._path.exists():
            try:
                with open(self._path, encoding="utf-8") as f:
                    data = json.load(f)
                self._records = data if isinstance(data, list) else []
            except (json.JSONDecodeError, OSError):
                logger.warning(
                    "Could not load feedback from %s — starting fresh",
                    self._path,
                )
                self._records = []
        else:
            self._records = []

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._path, "w", encoding="utf-8") as f:
            json.dump(self._records, f, indent=2, default=str)

    def submit(
        self, feedback: OperatorFeedback, investigation: dict
    ) -> dict:
        """Apply operator feedback to an investigation and return the updated result.

        The investigation dict is modified in place and also returned.
        """
        now = datetime.now(timezone.utc)
        feedback.created_at = now
        feedback.feedback_id = f"FB-{now.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"

        # Apply feedback based on action
        if feedback.action == FeedbackAction.ACCEPT:
            investigation["status"] = InvestigationStatus.CLOSED.value

        elif feedback.action == FeedbackAction.REJECT:
            investigation["status"] = InvestigationStatus.CLOSED.value
            if feedback.corrected_category is not None:
                investigation["failure_category"] = feedback.corrected_category.value
            if feedback.corrected_root_cause is not None:
                investigation["confirmed_root_cause"] = feedback.corrected_root_cause
            if feedback.corrected_severity is not None:
                investigation["severity"] = feedback.corrected_severity.value

        elif feedback.action == FeedbackAction.MODIFY:
            investigation["status"] = InvestigationStatus.CLOSED.value
            if feedback.corrected_category is not None:
                investigation["failure_category"] = feedback.corrected_category.value
            if feedback.corrected_severity is not None:
                investigation["severity"] = feedback.corrected_severity.value
            if feedback.corrected_root_cause is not None:
                investigation["confirmed_root_cause"] = feedback.corrected_root_cause

        elif feedback.action == FeedbackAction.ESCALATE:
            investigation["status"] = InvestigationStatus.ESCALATED.value

        # Add additional recommendations
        if feedback.additional_recommendations:
            existing = investigation.get("recommended_checks", [])
            investigation["recommended_checks"] = (
                existing + feedback.additional_recommendations
            )

        # Append feedback to the investigation's feedback history
        fb_dict = feedback.model_dump(mode="json")
        existing_feedback = investigation.get("operator_feedback", [])
        existing_feedback.append(fb_dict)
        investigation["operator_feedback"] = existing_feedback

        # Save the feedback record
        self._records.append(fb_dict)
        self._save()

        return investigation

    def get_feedback(self, investigation_id: str) -> list[dict]:
        """Get all feedback records for a given investigation."""
        return [
            r
            for r in self._records
            if r.get("investigation_id") == investigation_id
        ]

    def get_stats(self) -> dict:
        """Return aggregate feedback statistics."""
        total = len(self._records)
        if total == 0:
            return {
                "total_feedback": 0,
                "acceptance_rate": 0.0,
                "rejection_rate": 0.0,
                "modification_rate": 0.0,
                "escalation_rate": 0.0,
                "common_corrections": [],
            }

        action_counts = Counter(r.get("action", "") for r in self._records)

        # Track category corrections from REJECT feedback
        corrections: list[dict] = []
        for r in self._records:
            if r.get("action") == FeedbackAction.REJECT.value:
                if r.get("corrected_category"):
                    corrections.append(
                        {
                            "corrected_to": r["corrected_category"],
                            "investigation_id": r.get("investigation_id"),
                        }
                    )

        # Most common corrected-to categories
        correction_counts = Counter(c["corrected_to"] for c in corrections)
        common_corrections = [
            {"category": cat, "count": cnt}
            for cat, cnt in correction_counts.most_common(5)
        ]

        return {
            "total_feedback": total,
            "acceptance_rate": round(
                action_counts.get(FeedbackAction.ACCEPT.value, 0) / total, 3
            ),
            "rejection_rate": round(
                action_counts.get(FeedbackAction.REJECT.value, 0) / total, 3
            ),
            "modification_rate": round(
                action_counts.get(FeedbackAction.MODIFY.value, 0) / total, 3
            ),
            "escalation_rate": round(
                action_counts.get(FeedbackAction.ESCALATE.value, 0) / total, 3
            ),
            "common_corrections": common_corrections,
        }

    def count(self) -> int:
        return len(self._records)

    def clear(self) -> None:
        """Clear all feedback (for testing)."""
        self._records = []
        self._save()
