"""Incident report generator.

Produces human-readable summaries and structured exports.
Every claim references specific evidence.
"""

from __future__ import annotations

from app.models.schemas import InvestigationResult


class ReportGenerator:
    """Generates incident summaries from investigation results."""

    def generate_summary(self, result: InvestigationResult) -> str:
        """Generate a concise incident summary."""
        lines = []
        lines.append(f"=== INCIDENT INVESTIGATION SUMMARY ===")
        lines.append(f"Investigation ID: {result.investigation_id}")
        lines.append(f"Analysis Mode: {result.analysis_mode.value}")
        lines.append("")

        # Job info
        lines.append("--- Affected Job ---")
        lines.append(f"Job Name: {result.job_name or 'Unknown'}")
        if result.workflow_name:
            lines.append(f"Workflow: {result.workflow_name}")
        lines.append(f"Environment: {result.environment or 'Unknown'}")
        lines.append(f"Execution Status: {result.execution_status}")
        lines.append(f"Failure Category: {result.failure_category.value}")
        lines.append(f"Severity: {result.severity.value}")
        lines.append("")

        # Confirmed facts
        if result.confirmed_facts:
            lines.append("--- Confirmed Observations ---")
            for fact in result.confirmed_facts:
                refs = ", ".join(fact.evidence_ids) if fact.evidence_ids else "no evidence ref"
                lines.append(f"  - {fact.claim} [{refs}]")
            lines.append("")

        # Hypotheses
        if result.hypotheses:
            lines.append("--- Root Cause Analysis ---")
            for h in result.hypotheses:
                lines.append(f"  Hypothesis: {h.cause}")
                lines.append(f"  Assessment: {h.assessment.value}")
                if h.supporting_evidence:
                    lines.append(f"  Supporting: {', '.join(h.supporting_evidence)}")
                if h.contradictory_evidence:
                    lines.append(f"  Contradicts: {', '.join(h.contradictory_evidence)}")
                if h.explanation:
                    lines.append(f"  LLM Analysis: {h.explanation}")
                lines.append("")

        # Confidence
        lines.append("--- Confidence ---")
        lines.append(f"  Classification: {result.confidence.classification.value}")
        lines.append(f"  Root Cause: {result.confidence.root_cause.value}")
        lines.append("")

        # Missing evidence
        if result.missing_evidence:
            lines.append("--- Missing Evidence ---")
            for m in result.missing_evidence:
                lines.append(f"  - {m}")
            lines.append("")

        # Recommendations
        if result.recommended_checks:
            lines.append("--- Recommended Next Steps ---")
            for i, check in enumerate(result.recommended_checks, 1):
                lines.append(f"  {i}. {check}")
            lines.append("")

        lines.append(f"Recovery Readiness: {result.recovery_readiness.value}")
        lines.append(f"Status: {result.status.value}")
        lines.append(f"Approval Required: {'Yes' if result.approval_required else 'No'}")

        return "\n".join(lines)

    def generate_markdown(self, result: InvestigationResult) -> str:
        """Generate a Markdown incident report."""
        lines = []
        lines.append(f"# Incident Investigation: {result.job_name or 'Unknown Job'}")
        lines.append("")
        lines.append(f"**Investigation ID:** {result.investigation_id}  ")
        lines.append(f"**Analysis Mode:** {result.analysis_mode.value}  ")
        lines.append(f"**Failure Category:** {result.failure_category.value}  ")
        lines.append(f"**Severity:** {result.severity.value}  ")
        lines.append(f"**Environment:** {result.environment or 'Unknown'}  ")
        lines.append("")

        lines.append("## Confirmed Observations")
        for fact in result.confirmed_facts:
            refs = ", ".join(fact.evidence_ids)
            lines.append(f"- {fact.claim} *[{refs}]*")
        lines.append("")

        lines.append("## Root Cause Analysis")
        for h in result.hypotheses:
            lines.append(f"**{h.assessment.value}:** {h.cause}")
            if h.explanation:
                lines.append(f"> {h.explanation}")
        lines.append("")

        lines.append("## Missing Evidence")
        for m in result.missing_evidence:
            lines.append(f"- {m}")
        lines.append("")

        lines.append("## Recommended Next Steps")
        for i, check in enumerate(result.recommended_checks, 1):
            lines.append(f"{i}. {check}")

        return "\n".join(lines)
