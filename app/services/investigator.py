"""Core investigation service — Phase 2 workflow.

Workflow: Upload → Parse → Classify → Assess Severity →
         Score Confidence → Collect Evidence → Match History →
         Generate Explanation → Validate → Produce Summary

New in Phase 2:
- Automatic severity assessment
- Refined multi-factor confidence scoring
- Historical pattern matching
- Batch investigation support
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.classifiers.confidence_scorer import ConfidenceScorer
from app.classifiers.failure_classifier import FailureClassifier
from app.classifiers.severity_assessor import SeverityAssessor
from app.evidence.collector import EvidenceCollector
from app.models.llm_provider import LLMProvider, OllamaProvider, RulesOnlyProvider
from app.models.schemas import (
    AnalysisMode,
    AssessmentLevel,
    ConfidenceAssessment,
    ConfidenceLevel,
    ConfirmedFact,
    FailureCategory,
    Hypothesis,
    InvestigationResult,
    InvestigationStatus,
    RecoveryReadiness,
    Severity,
)
from app.parsers.report_parser import ReportParser
from app.reporting.generator import ReportGenerator
from app.services.history import HistoryStore

logger = logging.getLogger(__name__)


# Rules-based explanations per failure category
_RULES_EXPLANATIONS: dict[FailureCategory, dict] = {
    FailureCategory.MISSING_INPUT_FILE: {
        "hypothesis": "Expected input file was unavailable at execution time.",
        "diagnose": [
            "RUN: ls -la <expected_file_path> — confirm the file is actually missing, not renamed.",
            "RUN in Automic: Activity Window → filter upstream producer job → verify last run = ENDED_OK.",
            "RUN: find /data/incoming -name '*<partial_filename>*' -mtime -1 — search nearby directories.",
        ],
        "fix": [
            "If upstream job failed → re-run the upstream job first, then re-trigger this job.",
            "If file exists elsewhere → update file path in Automic job definition OR create symlink: ln -s <actual_path> <expected_path>",
            "If file was late → adjust job dependency chain in Automic to add a file-wait condition.",
        ],
        "checks": [
            "[DIAGNOSE] ls -la <expected_file_path> — confirm file is missing (not renamed or in wrong directory).",
            "[DIAGNOSE] Check Automic Activity Window → filter upstream producer job → verify ENDED_OK. If it failed, the file was never created.",
            "[DIAGNOSE] find /data/incoming -name '*<partial_filename>*' -mtime -1 — search for the file nearby.",
            "[FIX] If upstream job failed → re-run upstream first, then re-trigger this job.",
            "[FIX] If file exists but wrong path → update Automic job definition OR ln -s <actual_path> <expected_path>",
        ],
        "missing": [
            "File metadata at failure time",
            "Upstream transfer job status",
            "Destination directory listing",
        ],
    },
    FailureCategory.SFTP_CONNECTION_FAILURE: {
        "hypothesis": "SFTP/SSH connection to the remote host failed.",
        "diagnose": [
            "RUN: sftp -o ConnectTimeout=10 <user>@<host> — test connection manually right now.",
            "RUN: ping -c 3 <host> && traceroute <host> — confirm host is reachable.",
            "RUN: ssh -vvv <user>@<host> 2>&1 | head -50 — get detailed failure reason.",
        ],
        "fix": [
            "If host unreachable → escalate to network team with traceroute output.",
            "If auth failed → regenerate SSH key: ssh-keygen -t rsa -b 4096 → deploy pubkey to remote host.",
            "If port blocked → request firewall rule (source IP, dest IP, port 22) from network team.",
        ],
        "checks": [
            "[DIAGNOSE] sftp -o ConnectTimeout=10 <user>@<host> — test if SFTP connects right now.",
            "[DIAGNOSE] ping -c 3 <host> && traceroute <host> — check network path for blocks/timeouts.",
            "[DIAGNOSE] ssh -vvv <user>@<host> 2>&1 | head -50 — get exact auth/connection failure reason.",
            "[FIX] Host unreachable → escalate to network team with traceroute output attached.",
            "[FIX] Auth failed → regenerate SSH key pair and deploy public key to remote host.",
            "[FIX] Port blocked → request firewall rule from network team (source, dest, port 22).",
        ],
        "missing": [
            "Network connectivity test results (ping, traceroute output)",
            "Remote host SFTP service status (is sshd running?)",
            "Recent firewall or network change tickets",
        ],
    },
    FailureCategory.DNS_RESOLUTION_FAILURE: {
        "hypothesis": "DNS resolution failed for the target hostname.",
        "diagnose": [
            "RUN: nslookup <hostname> — confirm it fails from the execution host.",
            "RUN: nslookup <hostname> 8.8.8.8 — test Google DNS to isolate local vs global issue.",
            "RUN: cat /etc/resolv.conf — check configured DNS servers.",
        ],
        "fix": [
            "If local DNS down → systemctl restart systemd-resolved OR add working DNS to /etc/resolv.conf.",
            "If DNS record deleted → contact domain admin to restore the A/CNAME record.",
            "Temporary workaround → add IP mapping to /etc/hosts: <ip_address> <hostname>",
        ],
        "checks": [
            "[DIAGNOSE] nslookup <hostname> — confirm DNS failure from the execution host.",
            "[DIAGNOSE] nslookup <hostname> 8.8.8.8 — test against Google DNS to isolate the issue.",
            "[DIAGNOSE] cat /etc/resolv.conf — verify DNS server configuration is correct.",
            "[FIX] Local DNS down → systemctl restart systemd-resolved OR add working server to /etc/resolv.conf.",
            "[FIX] Record deleted → contact domain admin to restore it. Temp workaround: add to /etc/hosts.",
        ],
        "missing": [
            "DNS server health status",
            "Whether the DNS record existed previously",
        ],
    },
    FailureCategory.PERMISSION_DENIED: {
        "hypothesis": "Execution account lacks required file or resource permissions.",
        "diagnose": [
            "RUN: whoami (on Automic agent) — confirm which user the job actually runs as.",
            "RUN: ls -la <denied_resource> — check current owner and permission bits.",
            "RUN: id <service_account> — verify group memberships.",
        ],
        "fix": [
            "Wrong permissions → chmod 750 <directory> or chmod 640 <file>",
            "Wrong owner → chown <correct_owner>:<group> <resource>",
            "Missing group → usermod -aG <required_group> <service_account> (requires re-login of agent).",
        ],
        "checks": [
            "[DIAGNOSE] whoami — confirm which user the Automic agent runs the job as.",
            "[DIAGNOSE] ls -la <denied_resource> — check owner, group, and permission bits.",
            "[DIAGNOSE] id <service_account> — verify required group memberships are present.",
            "[FIX] Wrong permissions → chmod 750 <dir> or chmod 640 <file>.",
            "[FIX] Wrong owner → chown <owner>:<group> <resource>.",
            "[FIX] Missing group → usermod -aG <group> <account> then restart the Automic agent.",
        ],
        "missing": [
            "Current file/directory permissions listing",
            "Service account group memberships",
            "Recent permission or ownership change history",
        ],
    },
    FailureCategory.JOB_TIMEOUT: {
        "hypothesis": "Job exceeded its configured maximum runtime.",
        "diagnose": [
            "RUN in Automic: Activity Window → job → Statistics tab → compare this run vs last 10 averages.",
            "RUN on host: top -bn1 | head -20 && iostat -x 1 3 && free -m — check CPU/IO/memory saturation.",
            "RUN: Check DB for locks — SELECT * FROM v$session WHERE blocking_session IS NOT NULL (Oracle) or sys.dm_exec_requests WHERE blocking_session_id <> 0 (SQL Server).",
        ],
        "fix": [
            "Resource contention → identify competing process (kill or reschedule to off-peak hours).",
            "Data volume spike → increase timeout in Automic (Runtime tab → Max Runtime) and investigate data growth.",
            "DB locks → identify locking session, coordinate with DBA to kill/resolve the blocker.",
        ],
        "checks": [
            "[DIAGNOSE] Automic Activity Window → Statistics tab → compare this run duration to last 10 runs.",
            "[DIAGNOSE] On execution host: top -bn1 | head -20 && iostat -x 1 3 && free -m — check for resource saturation.",
            "[DIAGNOSE] Check DB locks: SELECT blocking_session, sql_text FROM v$session WHERE blocking_session IS NOT NULL (Oracle).",
            "[FIX] Resource contention → kill competing process or reschedule job to off-peak window.",
            "[FIX] Data volume spike → increase Max Runtime in Automic job definition, investigate data growth.",
            "[FIX] DB locks → coordinate with DBA to kill blocking session, then re-run.",
        ],
        "missing": [
            "Historical runtime statistics (last 10 runs' durations)",
            "System resource utilization at failure time (CPU, memory, disk I/O)",
            "Database lock/wait information during the failure window",
        ],
    },
    FailureCategory.PEOPLESOFT_AE_FAILURE: {
        "hypothesis": "PeopleSoft Application Engine process failed during execution.",
        "diagnose": [
            "RUN: PeopleTools → Process Scheduler → Process Monitor → find Process Instance → Details → check exact failing step/SQL.",
            "RUN: Check AE trace at $PS_HOME/log/AE_<program>_<instance>.log — search for 'error' or 'failed'.",
            "RUN: psadmin -p status -d <database> — verify Process Scheduler is running.",
        ],
        "fix": [
            "SQL error → fix the data issue in the input table, then re-submit the AE process.",
            "Process Scheduler down → psadmin -p start -d <database_name>.",
            "AE abended mid-run → clear stale row from PS_AERUNCONTROL table, then re-submit.",
        ],
        "checks": [
            "[DIAGNOSE] Process Monitor → find Process Instance → Details → identify exact failing step and SQL.",
            "[DIAGNOSE] Check $PS_HOME/log/AE_<program>_<instance>.log — search for 'error' or 'failed'.",
            "[DIAGNOSE] psadmin -p status -d <database> — verify Process Scheduler is running.",
            "[FIX] SQL/data error → fix input table data, re-submit AE process.",
            "[FIX] Scheduler down → psadmin -p start -d <database>.",
            "[FIX] Stale run control → DELETE FROM PS_AERUNCONTROL WHERE ... then re-submit.",
        ],
        "missing": [
            "PeopleSoft Process Instance details and failing step/action",
            "Application Engine trace log contents",
            "Database error logs from the failure window",
        ],
    },
    FailureCategory.UNKNOWN: {
        "hypothesis": "Failure cause cannot be determined from available evidence.",
        "diagnose": [
            "RUN in Automic: Activity Window → job → Report tab → download full execution report. Search for ERROR, FAIL, ABORT.",
            "RUN: Check Automic agent status — Administration → Agents → verify agent shows 'Active'.",
            "RUN on host: journalctl --since '<start>' --until '<end>' — look for OOM kills, disk full, kernel panics.",
        ],
        "fix": [
            "If error pattern found → re-classify and follow the matching runbook above.",
            "If agent offline → restart agent: ucxjcitx -c START on the agent host.",
            "If truly unknown → escalate to L2/L3 with: job name, timestamp, full log, host name, correlated failures.",
        ],
        "checks": [
            "[DIAGNOSE] Automic Activity Window → Report tab → download full log. Search for ERROR, FAIL, ABORT.",
            "[DIAGNOSE] Administration → Agents → verify the execution agent shows 'Active'.",
            "[DIAGNOSE] On host: journalctl --since '<start>' --until '<end>' — check for OOM kills or disk full.",
            "[FIX] Error pattern found → re-classify and follow the specific failure category runbook.",
            "[FIX] Agent offline → restart: ucxjcitx -c START on the agent host.",
            "[FIX] Truly unknown → escalate to L2/L3 with job name, timestamp, full log, and correlated failures.",
        ],
        "missing": [
            "Complete execution log (report may be truncated)",
            "Automic agent status at failure time",
            "System logs from the execution host",
        ],
    },
}


class InvestigationService:
    """Runs the Phase 2 investigation workflow."""

    def __init__(
        self,
        llm_provider: Optional[LLMProvider] = None,
        history_path: Optional[Path] = None,
    ):
        self.parser = ReportParser()
        self.classifier = FailureClassifier()
        self.severity_assessor = SeverityAssessor()
        self.confidence_scorer = ConfidenceScorer()
        self.evidence_collector = EvidenceCollector()
        self.report_generator = ReportGenerator()
        self.history = HistoryStore(path=history_path)
        self._llm = llm_provider

    async def _get_llm(self) -> LLMProvider:
        if self._llm is None:
            ollama = OllamaProvider()
            if await ollama.is_available():
                self._llm = ollama
                logger.info("Using Ollama model: %s", ollama.model_name)
            else:
                self._llm = RulesOnlyProvider()
                logger.info("Ollama unavailable — using rules-only mode")
        return self._llm

    async def investigate(self, report_text: str) -> InvestigationResult:
        """Run a complete investigation on a report."""
        investigation_id = f"INV-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
        now = datetime.now(timezone.utc)

        # Step 1: Parse
        parsed = self.parser.parse(report_text)

        # Step 2: Classify
        classification = self.classifier.classify(parsed)

        # Step 3: Assess severity (Phase 2)
        severity, severity_reasons = self.severity_assessor.assess(parsed, classification)

        # Step 4: Refined confidence scoring (Phase 2)
        confidence_score = self.confidence_scorer.score(parsed, classification)

        # Step 5: Collect evidence
        evidence = self.evidence_collector.collect_from_report(parsed)

        # Step 6: Historical pattern matching (Phase 2)
        history_matches = self.history.find_matches(
            job_name=parsed.job_name,
            failure_category=classification.category,
            environment=parsed.environment,
        )

        # Step 7: Build confirmed facts
        confirmed_facts = []
        if parsed.errors:
            error_ids = [e.id for e in evidence if e.line_number is not None]
            confirmed_facts.append(
                ConfirmedFact(
                    claim=f"Report contains {len(parsed.errors)} error(s).",
                    evidence_ids=error_ids[:5],
                )
            )

        if classification.category != FailureCategory.SUCCESS:
            confirmed_facts.append(
                ConfirmedFact(
                    claim=(
                        f"Failure classified as {classification.category.value} "
                        f"(confidence: {confidence_score.classification.value})."
                    ),
                    evidence_ids=[evidence[0].id] if evidence else [],
                )
            )

        # Severity fact
        if severity != Severity.INFORMATIONAL:
            confirmed_facts.append(
                ConfirmedFact(
                    claim=f"Severity assessed as {severity.value}: {'; '.join(severity_reasons[:2])}.",
                    evidence_ids=[evidence[0].id] if evidence else [],
                )
            )

        # Historical pattern fact
        if history_matches.recurrence_note:
            confirmed_facts.append(
                ConfirmedFact(
                    claim=history_matches.recurrence_note,
                    evidence_ids=[],
                )
            )

        # Step 8: Generate hypotheses
        rules = _RULES_EXPLANATIONS.get(classification.category, _RULES_EXPLANATIONS[FailureCategory.UNKNOWN])
        hypotheses = [
            Hypothesis(
                cause=rules["hypothesis"],
                assessment=(
                    AssessmentLevel.PROBABLE
                    if confidence_score.classification in (ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM)
                    else AssessmentLevel.POSSIBLE
                ),
                supporting_evidence=[e.id for e in evidence if e.line_number is not None][:3],
                contradictory_evidence=[],
                explanation=None,
            )
        ]

        # Step 9: Try LLM enhancement
        llm = await self._get_llm()
        analysis_mode = AnalysisMode.RULES_ONLY
        llm_explanation = None

        if llm.model_name != "rules-only":
            analysis_mode = AnalysisMode.RULES_AND_LOCAL_LLM
            error_text = "\n".join(e.message for e in parsed.errors[:10])
            prompt = (
                f"You are a production support engineer investigating a batch job failure.\n\n"
                f"Job: {parsed.job_name or 'unknown'}\n"
                f"Status: {parsed.execution_status or 'unknown'}\n"
                f"Return Code: {parsed.return_code or 'unknown'}\n"
                f"Classification: {classification.category.value}\n\n"
                f"Error messages:\n{error_text}\n\n"
                f"Based on these errors, provide:\n"
                f"1. A one-sentence root cause explanation.\n"
                f"2. The most important next diagnostic step.\n"
                f"Keep your response under 100 words. Do not invent evidence."
            )
            llm_explanation = await llm.generate(prompt)
            if llm_explanation:
                hypotheses[0].explanation = llm_explanation

        # Step 10: Build result
        recommended_checks = rules["checks"]
        missing_evidence = rules["missing"]

        result = InvestigationResult(
            investigation_id=investigation_id,
            job_name=parsed.job_name,
            workflow_name=parsed.workflow_name,
            environment=parsed.environment,
            execution_id=parsed.execution_id,
            execution_status=parsed.execution_status or "UNKNOWN",
            failure_category=classification.category,
            severity=severity,
            analysis_mode=analysis_mode,
            confirmed_facts=confirmed_facts,
            evidence=evidence,
            hypotheses=hypotheses,
            missing_evidence=missing_evidence,
            confidence=ConfidenceAssessment(
                classification=confidence_score.classification,
                root_cause=confidence_score.root_cause,
            ),
            recommended_checks=recommended_checks,
            recovery_readiness=RecoveryReadiness.NOT_ESTABLISHED,
            approval_required=True,
            status=InvestigationStatus.AWAITING_OPERATOR_REVIEW,
            created_at=now,
        )

        # Step 11: Generate summary
        result.report_summary = self.report_generator.generate_summary(result)

        # Step 12: Validate output
        result.model_validate(result)

        # Step 13: Record in history (Phase 2)
        self.history.record(result)

        return result

    async def investigate_batch(
        self, reports: list[str]
    ) -> list[InvestigationResult]:
        """Process multiple reports and return results for each.

        Each report is investigated independently. Failures in one
        report do not block others.
        """
        results: list[InvestigationResult] = []
        for report_text in reports:
            try:
                result = await self.investigate(report_text)
                results.append(result)
            except Exception as exc:
                logger.error("Batch item failed: %s", exc)
                # Create a minimal error result so the caller knows something failed
                results.append(
                    InvestigationResult(
                        investigation_id=f"INV-ERROR-{uuid.uuid4().hex[:6]}",
                        execution_status="ERROR",
                        failure_category=FailureCategory.UNKNOWN,
                        severity=Severity.UNASSESSED,
                        confidence=ConfidenceAssessment(
                            classification=ConfidenceLevel.INSUFFICIENT_EVIDENCE,
                            root_cause=ConfidenceLevel.INSUFFICIENT_EVIDENCE,
                        ),
                        report_summary=f"Investigation failed: {exc}",
                        created_at=datetime.now(timezone.utc),
                    )
                )
        return results
