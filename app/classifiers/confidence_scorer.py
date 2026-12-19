"""Refined confidence scoring with multi-factor assessment.

Goes beyond the simple match-count approach in Phase 1 by considering:
- Evidence quality and completeness
- Pattern match diversity and density
- Report completeness (metadata, timestamps)
- Corroboration between different evidence sources
"""

from __future__ import annotations

from app.classifiers.failure_classifier import ClassificationResult
from app.models.schemas import ConfidenceLevel
from app.parsers.report_parser import ParsedReport


class ConfidenceScore:
    """Detailed confidence breakdown."""

    def __init__(
        self,
        classification: ConfidenceLevel,
        root_cause: ConfidenceLevel,
        overall_score: float,
        factors: dict[str, float],
    ):
        self.classification = classification
        self.root_cause = root_cause
        self.overall_score = overall_score  # 0.0 to 1.0
        self.factors = factors  # factor_name -> contribution (0.0 to 1.0)


class ConfidenceScorer:
    """Multi-factor confidence assessment."""

    def score(
        self,
        report: ParsedReport,
        classification: ClassificationResult,
    ) -> ConfidenceScore:
        """Compute refined confidence scores."""
        factors: dict[str, float] = {}

        # Factor 1: Pattern match strength (0-1)
        match_count = len(classification.matched_lines)
        if match_count >= 5:
            factors["pattern_density"] = 1.0
        elif match_count >= 3:
            factors["pattern_density"] = 0.8
        elif match_count >= 2:
            factors["pattern_density"] = 0.6
        elif match_count >= 1:
            factors["pattern_density"] = 0.4
        else:
            factors["pattern_density"] = 0.1

        # Factor 2: Pattern specificity (unique patterns matched)
        unique_patterns = len(set(classification.matched_patterns))
        if unique_patterns >= 3:
            factors["pattern_specificity"] = 0.5  # Too many patterns = ambiguity
        elif unique_patterns == 1:
            factors["pattern_specificity"] = 1.0  # Single clear pattern
        elif unique_patterns == 2:
            factors["pattern_specificity"] = 0.7
        else:
            factors["pattern_specificity"] = 0.2

        # Factor 3: Metadata completeness (0-1)
        metadata_fields = [
            report.job_name,
            report.workflow_name,
            report.environment,
            report.execution_id,
            report.execution_status,
            report.return_code,
            report.start_time,
            report.end_time,
        ]
        present = sum(1 for f in metadata_fields if f is not None)
        factors["metadata_completeness"] = present / len(metadata_fields)

        # Factor 4: Report quality (0-1)
        quality = 1.0
        if report.is_truncated:
            quality -= 0.3
        if report.is_empty:
            quality = 0.0
        if report.total_lines < 3:
            quality -= 0.2
        factors["report_quality"] = max(0.0, quality)

        # Factor 5: Error-to-warning ratio — pure errors = clearer signal
        total_issues = len(report.errors) + len(report.warnings)
        if total_issues > 0:
            error_ratio = len(report.errors) / total_issues
            factors["error_clarity"] = error_ratio
        else:
            factors["error_clarity"] = 0.5  # Neutral

        # Factor 6: Corroboration — multiple types of evidence support the classification
        corroboration = 0.0
        if report.file_references:
            corroboration += 0.2
        if report.source_references:
            corroboration += 0.2
        if report.peoplesoft_process_ids:
            corroboration += 0.2
        if report.return_code:
            corroboration += 0.2
        if report.errors:
            corroboration += 0.2
        factors["corroboration"] = min(1.0, corroboration)

        # Weighted overall score
        weights = {
            "pattern_density": 0.25,
            "pattern_specificity": 0.20,
            "metadata_completeness": 0.15,
            "report_quality": 0.15,
            "error_clarity": 0.10,
            "corroboration": 0.15,
        }

        overall = sum(factors[k] * weights[k] for k in weights)

        # Map overall score to classification confidence
        if overall >= 0.75:
            classification_confidence = ConfidenceLevel.HIGH
        elif overall >= 0.50:
            classification_confidence = ConfidenceLevel.MEDIUM
        elif overall >= 0.25:
            classification_confidence = ConfidenceLevel.LOW
        else:
            classification_confidence = ConfidenceLevel.INSUFFICIENT_EVIDENCE

        # Root cause confidence is always lower than classification
        # (we can classify but can't confirm root cause without diagnostics)
        root_cause_map = {
            ConfidenceLevel.HIGH: ConfidenceLevel.MEDIUM,
            ConfidenceLevel.MEDIUM: ConfidenceLevel.LOW,
            ConfidenceLevel.LOW: ConfidenceLevel.INSUFFICIENT_EVIDENCE,
            ConfidenceLevel.INSUFFICIENT_EVIDENCE: ConfidenceLevel.INSUFFICIENT_EVIDENCE,
        }
        root_cause_confidence = root_cause_map[classification_confidence]

        return ConfidenceScore(
            classification=classification_confidence,
            root_cause=root_cause_confidence,
            overall_score=round(overall, 3),
            factors=factors,
        )
