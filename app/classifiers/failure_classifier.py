"""Deterministic failure classifier based on parsed report data.

Classifies failures using pattern matching against error messages.
No LLM required. This is the rules-only baseline.
"""

from __future__ import annotations

from app.models.schemas import ConfidenceLevel, FailureCategory
from app.parsers.report_parser import ERROR_PATTERNS, ParsedReport


class ClassificationResult:
    def __init__(
        self,
        category: FailureCategory,
        confidence: ConfidenceLevel,
        matched_patterns: list[str],
        matched_lines: list[int],
    ):
        self.category = category
        self.confidence = confidence
        self.matched_patterns = matched_patterns
        self.matched_lines = matched_lines


class FailureClassifier:
    """Rule-based failure classifier using error pattern matching."""

    def classify(self, report: ParsedReport) -> ClassificationResult:
        """Classify a parsed report into a failure category."""
        if report.is_empty:
            return ClassificationResult(
                category=FailureCategory.UNKNOWN,
                confidence=ConfidenceLevel.LOW,
                matched_patterns=["empty_report"],
                matched_lines=[],
            )

        # Check if the job succeeded
        if report.execution_status == "SUCCESS" and not report.errors:
            return ClassificationResult(
                category=FailureCategory.SUCCESS,
                confidence=ConfidenceLevel.HIGH,
                matched_patterns=["status_success"],
                matched_lines=[],
            )

        # Score each failure category
        scores: dict[FailureCategory, tuple[int, list[str], list[int]]] = {}

        category_map = {
            "missing_file": FailureCategory.MISSING_INPUT_FILE,
            "sftp_failure": FailureCategory.SFTP_CONNECTION_FAILURE,
            "dns_failure": FailureCategory.DNS_RESOLUTION_FAILURE,
            "permission_denied": FailureCategory.PERMISSION_DENIED,
            "timeout": FailureCategory.JOB_TIMEOUT,
            "peoplesoft_ae": FailureCategory.PEOPLESOFT_AE_FAILURE,
        }

        for error in report.errors:
            for pattern_name, pattern in ERROR_PATTERNS.items():
                if pattern.search(error.message):
                    cat = category_map[pattern_name]
                    if cat not in scores:
                        scores[cat] = (0, [], [])
                    count, patterns, lines = scores[cat]
                    scores[cat] = (
                        count + 1,
                        patterns + [pattern_name],
                        lines + [error.line_number],
                    )

        if not scores:
            # Errors exist but no known pattern matched
            if report.errors:
                return ClassificationResult(
                    category=FailureCategory.UNKNOWN,
                    confidence=ConfidenceLevel.LOW,
                    matched_patterns=["unrecognized_errors"],
                    matched_lines=[e.line_number for e in report.errors],
                )
            # No errors found but status isn't success
            if report.execution_status and report.execution_status != "SUCCESS":
                return ClassificationResult(
                    category=FailureCategory.UNKNOWN,
                    confidence=ConfidenceLevel.LOW,
                    matched_patterns=["non_success_status_no_errors"],
                    matched_lines=[],
                )
            return ClassificationResult(
                category=FailureCategory.SUCCESS,
                confidence=ConfidenceLevel.MEDIUM,
                matched_patterns=["no_errors_found"],
                matched_lines=[],
            )

        # Pick the category with the highest match count
        best_cat = max(scores, key=lambda c: scores[c][0])
        count, patterns, lines = scores[best_cat]

        # Determine confidence based on match strength
        if count >= 3:
            confidence = ConfidenceLevel.HIGH
        elif count >= 2:
            confidence = ConfidenceLevel.HIGH
        elif count == 1 and len(scores) == 1:
            confidence = ConfidenceLevel.MEDIUM
        else:
            confidence = ConfidenceLevel.LOW

        # If multiple categories scored equally, lower confidence
        top_score = scores[best_cat][0]
        ties = [c for c, (s, _, _) in scores.items() if s == top_score]
        if len(ties) > 1:
            confidence = ConfidenceLevel.LOW

        return ClassificationResult(
            category=best_cat,
            confidence=confidence,
            matched_patterns=list(set(patterns)),
            matched_lines=lines,
        )
