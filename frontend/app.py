"""Streamlit frontend for OpsPilot AI — Phase 5 Enterprise Dashboard."""

import json
import sys
from pathlib import Path

import streamlit as st

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import asyncio
from datetime import datetime
from app.services.investigator import InvestigationService
from app.services.history import HistoryStore
from app.services.feedback import FeedbackStore
from app.services.correlation import CorrelationEngine
from app.services.alerting import AlertManager
from app.services.runbook import RunbookService
from app.monitoring import get_metrics
from app.models.schemas import (
    FailureCategory,
    FeedbackAction,
    OperatorFeedback,
    Severity,
)

st.set_page_config(
    page_title="OpsPilot AI",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---- Custom CSS ----

st.markdown("""
<style>
    /* Tighter metric cards */
    [data-testid="stMetric"] {
        background: rgba(28, 131, 225, 0.05);
        border: 1px solid rgba(28, 131, 225, 0.15);
        border-radius: 8px;
        padding: 12px 16px;
    }
    [data-testid="stMetric"] label {
        font-size: 0.85rem;
        color: #666;
    }
    /* Severity badges */
    .severity-critical { color: #d32f2f; font-weight: 700; }
    .severity-high { color: #e65100; font-weight: 700; }
    .severity-medium { color: #f9a825; font-weight: 600; }
    .severity-low { color: #2e7d32; }
    .severity-unassessed { color: #757575; }
    /* Status badges */
    .status-open { color: #d32f2f; }
    .status-acknowledged { color: #f57c00; }
    .status-resolved { color: #2e7d32; }
    .status-closed { color: #757575; }
    /* Nav styling */
    section[data-testid="stSidebar"] > div:first-child {
        padding-top: 1rem;
    }
</style>
""", unsafe_allow_html=True)


# ---- Cached services ----

@st.cache_resource
def get_investigator():
    return InvestigationService()

@st.cache_resource
def get_history():
    return HistoryStore()

@st.cache_resource
def get_feedback():
    return FeedbackStore()

@st.cache_resource
def get_correlation():
    return CorrelationEngine()

@st.cache_resource
def get_alerting():
    return AlertManager()

@st.cache_resource
def get_runbook():
    return RunbookService()

@st.cache_resource
def get_app_metrics():
    return get_metrics()


def run_investigation(text: str):
    investigator = get_investigator()
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(investigator.investigate(text))
    finally:
        loop.close()


def severity_badge(severity: str) -> str:
    css_class = f"severity-{severity.lower()}"
    return f'<span class="{css_class}">{severity}</span>'


def status_badge(status: str) -> str:
    css_class = f"status-{status.lower()}"
    icon = {"OPEN": "🔴", "ACKNOWLEDGED": "🟡", "RESOLVED": "🟢", "CLOSED": "⚪"}.get(status, "⚪")
    return f'{icon} <span class="{css_class}">{status}</span>'


# ---- Sidebar ----

with st.sidebar:
    st.title("🛡️ OpsPilot AI")
    st.caption("Evidence-Grounded Incident Investigation")
    st.divider()

    page = st.radio(
        "Navigation",
        [
            "🔍 Investigate",
            "📊 Dashboard",
            "📜 History",
            "🔔 Alerts",
            "🔗 Correlations",
            "📖 Runbooks",
            "💬 Feedback",
            "📈 Metrics",
            "⚙️ Settings",
        ],
        label_visibility="collapsed",
    )

    st.divider()

    # Quick stats in sidebar
    alerting = get_alerting()
    alert_stats = alerting.get_stats()
    open_alerts = alert_stats.get("open", 0)
    if open_alerts > 0:
        st.warning(f"⚠️ {open_alerts} open alert{'s' if open_alerts != 1 else ''}")

    history = get_history()
    total_inv = len(history.list_all())
    st.caption(f"📊 {total_inv} total investigations")


# ============================================================
# PAGE: INVESTIGATE
# ============================================================

if page == "🔍 Investigate":
    st.header("Investigate Report")

    tab_upload, tab_text, tab_sample = st.tabs(["📁 Upload File", "📝 Paste Text", "📋 Sample Reports"])

    with tab_upload:
        uploaded_file = st.file_uploader(
            "Upload a job execution report",
            type=["txt", "log", "json"],
            help="Supported formats: .txt, .log, .json (max 10 MB)",
        )
        if uploaded_file is not None:
            report_text = uploaded_file.read().decode("utf-8", errors="replace")
            st.session_state["report_text"] = report_text
            st.session_state["report_source"] = f"Upload: {uploaded_file.name}"

    with tab_text:
        pasted_text = st.text_area(
            "Paste report text here",
            height=300,
            placeholder="Paste your Automic/UC4 job execution report here...",
        )
        if pasted_text.strip():
            st.session_state["report_text"] = pasted_text
            st.session_state["report_source"] = "Pasted text"

    with tab_sample:
        sample_dir = Path(__file__).parent.parent / "data" / "synthetic"
        sample_files = sorted(sample_dir.glob("report_*.txt")) if sample_dir.exists() else []
        if sample_files:
            selected_sample = st.selectbox(
                "Select a sample report:",
                options=["(none)"] + [f.name for f in sample_files],
            )
            if selected_sample != "(none)":
                sample_path = sample_dir / selected_sample
                st.session_state["report_text"] = sample_path.read_text()
                st.session_state["report_source"] = f"Sample: {selected_sample}"
        else:
            st.info("No sample reports found in data/synthetic/")

    report_text = st.session_state.get("report_text", "")
    report_source = st.session_state.get("report_source", "")

    if report_text:
        st.caption(f"Source: {report_source}")
        with st.expander("View raw report", expanded=False):
            st.code(report_text[:5000], language="text")

        if st.button("🔍 Run Investigation", type="primary", use_container_width=True):
            with st.spinner("Running investigation..."):
                try:
                    result = run_investigation(report_text)
                    st.session_state["last_result"] = result
                except Exception as e:
                    st.error(f"Investigation failed: {e}")
                    st.stop()

            st.success("Investigation complete")

            # Metrics row
            c1, c2, c3, c4, c5 = st.columns(5)
            c1.metric("Job", result.job_name or "Unknown")
            c2.metric("Category", result.failure_category.value)
            c3.metric("Severity", result.severity.value if result.severity else "N/A")
            c4.metric("Confidence", result.confidence.classification.value)
            c5.metric("Mode", result.analysis_mode.value)

            # Tabs
            tab_summary, tab_evidence, tab_hypotheses, tab_runbook, tab_feedback, tab_json = st.tabs(
                ["Summary", "Evidence", "Root Cause", "Runbook", "Feedback", "JSON"]
            )

            with tab_summary:
                st.text(result.report_summary)

                st.subheader("Recovery Status")
                readiness = result.recovery_readiness.value
                if readiness == "READY":
                    st.success(f"✅ Recovery Readiness: {readiness}")
                elif readiness == "NOT_ESTABLISHED":
                    st.warning(f"⚠️ Recovery Readiness: {readiness}")
                else:
                    st.error(f"🛑 Recovery Readiness: {readiness}")

                # --- Actionable Remediation (diagnose + fix) ---
                diag_checks = [c for c in result.recommended_checks if c.startswith("[DIAGNOSE]")]
                fix_checks = [c for c in result.recommended_checks if c.startswith("[FIX]")]

                if diag_checks or fix_checks:
                    st.subheader("🔍 Diagnose — Run These Commands")
                    for c in diag_checks:
                        text = c.replace("[DIAGNOSE] ", "")
                        # Split on " — " to separate command from explanation
                        if " — " in text:
                            cmd_part, desc_part = text.split(" — ", 1)
                            st.code(cmd_part, language="bash")
                            st.caption(desc_part)
                        else:
                            st.markdown(f"- {text}")

                    st.subheader("🔧 Fix — Apply These Remediation Steps")
                    for c in fix_checks:
                        text = c.replace("[FIX] ", "")
                        st.markdown(f"- {text}")
                else:
                    # Fallback: show checks as before
                    if result.recommended_checks:
                        st.subheader("Recommended Checks")
                        for i, check in enumerate(result.recommended_checks, 1):
                            st.markdown(f"{i}. {check}")

                # --- Show matching runbook commands inline ---
                try:
                    from app.services.runbook import RunbookService
                    rb_svc = RunbookService()
                    rb_suggestion = rb_svc.suggest_for_investigation(result)
                    if rb_suggestion and rb_suggestion.relevance_score > 0.3:
                        st.subheader(f"📖 Runbook: {rb_suggestion.runbook.title}")
                        for step in rb_suggestion.runbook.steps:
                            with st.expander(f"Step {step.step_number}: {step.title}", expanded=False):
                                st.markdown(step.description)
                                if step.command:
                                    st.code(step.command, language="bash")
                except Exception:
                    pass  # Runbook display is optional

            with tab_evidence:
                st.subheader("Collected Evidence")
                for ev in result.evidence:
                    line_ref = f" (line {ev.line_number})" if ev.line_number else ""
                    st.markdown(f"**{ev.id}** [{ev.source.value}]{line_ref}: {ev.observation}")

                if result.missing_evidence:
                    st.subheader("⚠️ Missing Evidence")
                    for m in result.missing_evidence:
                        st.markdown(f"- {m}")

            with tab_hypotheses:
                st.subheader("Root Cause Hypotheses")
                for h in result.hypotheses:
                    emoji = {
                        "CONFIRMED": "✅",
                        "PROBABLE": "🟡",
                        "POSSIBLE": "🟠",
                        "CONTRADICTED": "❌",
                        "INSUFFICIENT_EVIDENCE": "❓",
                    }.get(h.assessment.value, "")
                    st.markdown(f"{emoji} **{h.assessment.value}**: {h.cause}")
                    if h.explanation:
                        st.info(f"Analysis: {h.explanation}")
                    if h.supporting_evidence:
                        st.caption(f"Supporting: {', '.join(h.supporting_evidence)}")

            with tab_runbook:
                runbook_svc = get_runbook()
                suggestion = runbook_svc.suggest_for_investigation(result)

                st.subheader(f"📖 {suggestion.runbook.title}")
                st.caption(suggestion.runbook.description)

                rb_c1, rb_c2, rb_c3 = st.columns(3)
                rb_c1.metric("Relevance", f"{suggestion.relevance_score:.0%}")
                rb_c2.metric("Est. Time", f"{suggestion.runbook.estimated_time_minutes} min")
                rb_c3.metric("Escalation", "Yes" if suggestion.runbook.requires_escalation else "No")

                if suggestion.context_notes:
                    st.info("**Context:** " + " | ".join(suggestion.context_notes))

                st.subheader("Steps")
                for step in suggestion.runbook.steps:
                    opt_tag = " *(optional)*" if step.is_optional else ""
                    st.markdown(f"**Step {step.step_number}: {step.title}**{opt_tag}")
                    st.markdown(step.description)
                    if step.command:
                        st.code(step.command, language="bash")
                    if step.expected_output:
                        st.caption(f"Expected: {step.expected_output}")
                    if step.escalation_note:
                        st.warning(step.escalation_note)
                    st.divider()

            with tab_feedback:
                st.subheader("Operator Feedback")
                st.caption("Provide feedback on this investigation to improve future accuracy.")

                feedback_action = st.selectbox(
                    "Action",
                    [a.value for a in FeedbackAction],
                    help="ACCEPT=correct, REJECT=wrong classification, MODIFY=refine details, ESCALATE=flag for review",
                )

                operator_id = st.text_input("Operator ID (optional)", "")

                corrected_category = None
                corrected_severity = None
                corrected_root_cause = None

                if feedback_action in ("REJECT", "MODIFY"):
                    corrected_category_str = st.selectbox(
                        "Corrected Category (optional)",
                        ["(none)"] + [c.value for c in FailureCategory],
                    )
                    if corrected_category_str != "(none)":
                        corrected_category = FailureCategory(corrected_category_str)

                    corrected_severity_str = st.selectbox(
                        "Corrected Severity (optional)",
                        ["(none)"] + [s.value for s in Severity],
                    )
                    if corrected_severity_str != "(none)":
                        corrected_severity = Severity(corrected_severity_str)

                    corrected_root_cause = st.text_input("Corrected Root Cause (optional)", "")

                notes = st.text_area("Notes (optional)", "")

                if st.button("Submit Feedback", type="primary"):
                    feedback_store = get_feedback()
                    fb = OperatorFeedback(
                        feedback_id="",
                        investigation_id=result.investigation_id,
                        action=FeedbackAction(feedback_action),
                        operator_id=operator_id or None,
                        corrected_category=corrected_category,
                        corrected_severity=corrected_severity,
                        corrected_root_cause=corrected_root_cause or None,
                        notes=notes or None,
                    )
                    inv_dict = result.model_dump(mode="json")
                    feedback_store.submit(fb, inv_dict)
                    st.success("Feedback submitted successfully!")

            with tab_json:
                st.json(result.model_dump(mode="json"))
    else:
        st.info("Upload a job report, paste text, or select a sample to begin investigation.")


# ============================================================
# PAGE: DASHBOARD
# ============================================================

elif page == "📊 Dashboard":
    st.header("Operations Dashboard")

    history = get_history()
    feedback = get_feedback()
    alerting = get_alerting()

    all_investigations = history.list_all()
    all_alerts = alerting.list_alerts()
    feedback_stats = feedback.get_stats()
    alert_stats = alerting.get_stats()

    # Top metrics
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Total Investigations", len(all_investigations))
    m2.metric("Open Alerts", alert_stats.get("open", 0))
    m3.metric("Acknowledged", alert_stats.get("acknowledged", 0))
    m4.metric("Feedback Submissions", feedback_stats.get("total", 0))
    acceptance_rate = feedback_stats.get("acceptance_rate", 0)
    m5.metric("Acceptance Rate", f"{acceptance_rate:.0%}" if isinstance(acceptance_rate, float) else "N/A")

    st.divider()

    if all_investigations:
        col_cat, col_sev, col_env = st.columns(3)

        # Category breakdown
        category_counts: dict[str, int] = {}
        severity_counts: dict[str, int] = {}
        env_counts: dict[str, int] = {}
        for inv in all_investigations:
            cat = inv.get("failure_category", "UNKNOWN")
            category_counts[cat] = category_counts.get(cat, 0) + 1
            sev = inv.get("severity", "UNASSESSED")
            severity_counts[sev] = severity_counts.get(sev, 0) + 1
            env = inv.get("environment", "unknown")
            env_counts[env] = env_counts.get(env, 0) + 1

        with col_cat:
            st.subheader("By Category")
            for cat, count in sorted(category_counts.items(), key=lambda x: -x[1]):
                pct = count / len(all_investigations) * 100
                st.markdown(f"- **{cat}**: {count} ({pct:.0f}%)")

        with col_sev:
            st.subheader("By Severity")
            for sev, count in sorted(severity_counts.items(), key=lambda x: -x[1]):
                st.markdown(f"- {severity_badge(sev)}: {count}", unsafe_allow_html=True)

        with col_env:
            st.subheader("By Environment")
            for env, count in sorted(env_counts.items(), key=lambda x: -x[1]):
                st.markdown(f"- **{env}**: {count}")

        st.divider()

        # Recent investigations table
        st.subheader("Recent Investigations")
        recent = sorted(all_investigations, key=lambda x: x.get("created_at", ""), reverse=True)[:20]
        for inv in recent:
            inv_id = inv.get("investigation_id", "?")[:12]
            job = inv.get("job_name", "Unknown")
            cat = inv.get("failure_category", "UNKNOWN")
            sev = inv.get("severity", "UNASSESSED")
            created = inv.get("created_at", "")[:19]
            status = inv.get("status", "UNKNOWN")

            col_j, col_c, col_s, col_st, col_t = st.columns([3, 2, 1, 2, 2])
            col_j.text(job or "Unknown")
            col_c.text(cat)
            col_s.markdown(severity_badge(sev), unsafe_allow_html=True)
            col_st.text(status)
            col_t.text(created)
    else:
        st.info("No investigations recorded yet. Run an investigation to populate the dashboard.")

    # Alert summary
    if all_alerts:
        st.divider()
        st.subheader("Recent Alerts")
        for alert in all_alerts[:10]:
            st.markdown(
                f"{status_badge(alert.get('status', 'UNKNOWN'))} "
                f"**{alert.get('title', 'Untitled')}** — "
                f"{alert.get('severity', 'UNKNOWN')}",
                unsafe_allow_html=True,
            )


# ============================================================
# PAGE: HISTORY
# ============================================================

elif page == "📜 History":
    st.header("Investigation History")

    history = get_history()
    all_inv = history.list_all()

    if not all_inv:
        st.info("No investigations recorded yet.")
    else:
        st.caption(f"{len(all_inv)} investigations on record")

        # Filters
        fc1, fc2, fc3 = st.columns(3)
        with fc1:
            filter_category = st.selectbox(
                "Category",
                ["All"] + sorted(set(inv.get("failure_category", "") for inv in all_inv)),
            )
        with fc2:
            filter_severity = st.selectbox(
                "Severity",
                ["All"] + sorted(set(inv.get("severity", "") for inv in all_inv if inv.get("severity"))),
            )
        with fc3:
            filter_job = st.text_input("Job name contains", "")

        # Apply filters
        filtered = all_inv
        if filter_category != "All":
            filtered = [i for i in filtered if i.get("failure_category") == filter_category]
        if filter_severity != "All":
            filtered = [i for i in filtered if i.get("severity") == filter_severity]
        if filter_job:
            filtered = [i for i in filtered if filter_job.lower() in (i.get("job_name") or "").lower()]

        st.caption(f"Showing {len(filtered)} of {len(all_inv)} investigations")

        for inv in reversed(filtered):  # newest first
            cat = inv.get("failure_category", "UNKNOWN")
            job = inv.get("job_name", "")
            inv_id = inv.get("investigation_id", "?")
            created = inv.get("created_at", "")[:19]
            sev = inv.get("severity", "UNASSESSED")
            status = inv.get("status", "UNKNOWN")

            with st.expander(f"[{inv_id[:12]}] {job or 'Unknown'} — {cat} ({sev}) — {created}"):
                tab_detail, tab_raw = st.tabs(["Details", "Raw JSON"])

                with tab_detail:
                    d1, d2, d3, d4 = st.columns(4)
                    d1.metric("Category", cat)
                    d2.metric("Severity", sev)
                    d3.metric("Status", status)
                    d4.metric("Mode", inv.get("analysis_mode", "UNKNOWN"))

                    if inv.get("evidence"):
                        st.subheader("Evidence")
                        for ev in inv["evidence"][:5]:
                            st.markdown(f"- **{ev.get('id', '?')}**: {ev.get('observation', '')[:200]}")

                    if inv.get("recommended_checks"):
                        st.subheader("Recommended Checks")
                        for i, check in enumerate(inv["recommended_checks"], 1):
                            st.markdown(f"{i}. {check}")

                with tab_raw:
                    st.json(inv)


# ============================================================
# PAGE: ALERTS
# ============================================================

elif page == "🔔 Alerts":
    st.header("Alerts")

    alerting = get_alerting()
    alerts = alerting.list_alerts()
    stats = alerting.get_stats()

    # Stats row
    s1, s2, s3, s4 = st.columns(4)
    s1.metric("Total", stats.get("total", 0))
    s2.metric("Open", stats.get("open", 0))
    s3.metric("Acknowledged", stats.get("acknowledged", 0))
    s4.metric("Resolved", stats.get("resolved", 0))

    st.divider()

    if not alerts:
        st.info("No alerts generated yet. Alerts are created when investigations detect critical or recurring failures.")
    else:
        # Filters
        f1, f2 = st.columns(2)
        with f1:
            status_filter = st.selectbox("Status", ["All", "OPEN", "ACKNOWLEDGED", "RESOLVED"])
        with f2:
            severity_filter = st.selectbox("Severity", ["All", "CRITICAL", "HIGH", "MEDIUM", "LOW"])

        for alert in alerts:
            if status_filter != "All" and alert.get("status") != status_filter:
                continue
            if severity_filter != "All" and alert.get("severity") != severity_filter:
                continue

            status = alert.get("status", "UNKNOWN")
            severity = alert.get("severity", "UNKNOWN")
            title = alert.get("title", "Untitled")
            alert_id = alert.get("alert_id", "?")
            created = alert.get("created_at", "")[:19] if alert.get("created_at") else ""

            with st.expander(f"{status_badge(status)} [{severity}] {title} — {created}"):
                st.markdown(f"**Alert ID:** `{alert_id}`")
                st.markdown(f"**Type:** {alert.get('alert_type', 'UNKNOWN')}")
                st.markdown(f"**Severity:** {severity_badge(severity)}", unsafe_allow_html=True)
                if alert.get("description"):
                    st.markdown(f"**Description:** {alert['description']}")
                if alert.get("investigation_ids"):
                    st.markdown(f"**Investigations:** {', '.join(alert['investigation_ids'])}")

                col_a, col_r, col_space = st.columns([1, 1, 2])
                if status == "OPEN":
                    if col_a.button("✅ Acknowledge", key=f"ack_{alert_id}"):
                        alerting.acknowledge(alert_id, "dashboard_user")
                        st.rerun()
                if status in ("OPEN", "ACKNOWLEDGED"):
                    if col_r.button("🟢 Resolve", key=f"res_{alert_id}"):
                        alerting.resolve(alert_id)
                        st.rerun()


# ============================================================
# PAGE: CORRELATIONS
# ============================================================

elif page == "🔗 Correlations":
    st.header("Incident Correlations")

    correlation = get_correlation()
    clusters = correlation.get_clusters()

    if not clusters:
        st.info("No correlation clusters found. Run multiple investigations to detect correlations.")
    else:
        st.caption(f"{len(clusters)} correlation clusters")

        for cluster in clusters:
            cid = cluster.get("cluster_id", "?")
            inv_ids = cluster.get("investigation_ids", [])
            summary = cluster.get("summary", "No summary")
            max_sev = cluster.get("max_severity", "UNASSESSED")
            envs = cluster.get("environments", [])
            cats = cluster.get("failure_categories", [])

            with st.expander(f"Cluster {cid} — {len(inv_ids)} investigations ({max_sev})"):
                cl1, cl2 = st.columns(2)
                with cl1:
                    st.markdown(f"**Summary:** {summary}")
                    if cats:
                        st.markdown(f"**Categories:** {', '.join(cats)}")
                with cl2:
                    if envs:
                        st.markdown(f"**Environments:** {', '.join(envs)}")
                    st.markdown(f"**Investigation Count:** {len(inv_ids)}")

                st.markdown(f"**Investigations:** `{'`, `'.join(inv_ids)}`")

                if cluster.get("links"):
                    st.subheader("Correlation Links")
                    for link in cluster["links"]:
                        st.markdown(
                            f"- `{link.get('source_id')}` ↔ `{link.get('target_id')}` "
                            f"(score: {link.get('score', 0):.2f}) — "
                            f"{', '.join(link.get('reasons', []))}"
                        )


# ============================================================
# PAGE: RUNBOOKS
# ============================================================

elif page == "📖 Runbooks":
    st.header("Runbook Library")

    runbook_svc = get_runbook()
    runbooks = runbook_svc.list_runbooks()

    st.caption(f"{len(runbooks)} runbooks available")

    # Category filter
    all_cats = sorted(set(rb.failure_category.value for rb in runbooks))
    filter_cat = st.selectbox("Filter by category", ["All"] + all_cats)

    for rb in runbooks:
        if filter_cat != "All" and rb.failure_category.value != filter_cat:
            continue

        with st.expander(f"[{rb.runbook_id}] {rb.title} — {rb.failure_category.value}"):
            st.markdown(rb.description)

            rc1, rc2, rc3, rc4 = st.columns(4)
            rc1.metric("Est. Time", f"{rb.estimated_time_minutes} min")
            rc2.metric("Escalation", "Yes" if rb.requires_escalation else "No")
            rc3.metric("Steps", len(rb.steps))
            rc4.metric("Category", rb.failure_category.value)

            if rb.tags:
                st.caption(f"Tags: {', '.join(rb.tags)}")

            st.subheader("Steps")
            for step in rb.steps:
                opt = " *(optional)*" if step.is_optional else ""
                st.markdown(f"**{step.step_number}. {step.title}**{opt}")
                st.markdown(step.description)
                if step.command:
                    st.code(step.command, language="bash")
                if step.expected_output:
                    st.caption(f"Expected: {step.expected_output}")
                if step.escalation_note:
                    st.warning(step.escalation_note)
                st.divider()


# ============================================================
# PAGE: FEEDBACK
# ============================================================

elif page == "💬 Feedback":
    st.header("Operator Feedback")

    feedback_store = get_feedback()
    stats = feedback_store.get_stats()

    # Stats row
    f1, f2, f3, f4, f5 = st.columns(5)
    f1.metric("Total Feedback", stats.get("total", 0))
    f2.metric("Accepted", stats.get("accepted", 0))
    f3.metric("Rejected", stats.get("rejected", 0))
    f4.metric("Modified", stats.get("modified", 0))
    f5.metric("Escalated", stats.get("escalated", 0))

    st.divider()

    acceptance_rate = stats.get("acceptance_rate", 0)
    if isinstance(acceptance_rate, float) and stats.get("total", 0) > 0:
        st.subheader("Accuracy Metrics")
        col_rate, col_detail = st.columns(2)
        with col_rate:
            st.metric("Classification Acceptance Rate", f"{acceptance_rate:.1%}")
        with col_detail:
            common_corrections = stats.get("common_corrections", {})
            if common_corrections:
                st.markdown("**Most common corrections:**")
                for correction, count in sorted(common_corrections.items(), key=lambda x: -x[1])[:5]:
                    st.markdown(f"- {correction}: {count}")
    else:
        st.info("No feedback submitted yet. Submit feedback from the Investigate page after running an investigation.")


# ============================================================
# PAGE: METRICS
# ============================================================

elif page == "📈 Metrics":
    st.header("Application Metrics")

    app_metrics = get_app_metrics()
    stats = app_metrics.get_stats()

    # Uptime
    uptime_seconds = stats.get("uptime_seconds", 0)
    hours = int(uptime_seconds // 3600)
    minutes = int((uptime_seconds % 3600) // 60)

    u1, u2, u3 = st.columns(3)
    u1.metric("Uptime", f"{hours}h {minutes}m")
    u2.metric("Total Investigations", stats.get("counters", {}).get("investigations_total", 0))
    u3.metric("API Requests", stats.get("counters", {}).get("api_requests", 0))

    st.divider()

    # Counters
    counters = stats.get("counters", {})
    if counters:
        st.subheader("Counters")
        col_a, col_b = st.columns(2)
        items = sorted(counters.items())
        mid = len(items) // 2
        with col_a:
            for k, v in items[:mid]:
                st.markdown(f"- **{k}**: {v}")
        with col_b:
            for k, v in items[mid:]:
                st.markdown(f"- **{k}**: {v}")

    # Investigation metrics
    inv_metrics = stats.get("investigations", [])
    if inv_metrics:
        st.subheader("Recent Investigation Timing")
        for m in inv_metrics[-10:]:
            duration = m.get("duration_ms", 0)
            category = m.get("category", "UNKNOWN")
            success = "✅" if m.get("success") else "❌"
            st.markdown(f"- {success} {category} — {duration:.0f}ms")

    st.divider()
    st.subheader("Raw Metrics")
    st.json(stats)


# ============================================================
# PAGE: SETTINGS
# ============================================================

elif page == "⚙️ Settings":
    st.header("Settings")

    st.subheader("Configuration")
    st.markdown("""
    OpsPilot AI is configured via environment variables.
    See `docs/DEPLOYMENT.md` for the full configuration reference.
    """)

    from app.config import get_config
    config = get_config()

    with st.expander("Current Configuration", expanded=True):
        tab_storage, tab_llm, tab_api, tab_corr, tab_alert = st.tabs(
            ["Storage", "LLM", "API", "Correlation", "Alerts"]
        )

        with tab_storage:
            st.markdown(f"- **Data Directory**: `{config.storage.data_dir}`")
            st.markdown(f"- **History File**: `{config.storage.history_file}`")
            st.markdown(f"- **Feedback File**: `{config.storage.feedback_file}`")
            st.markdown(f"- **Correlation File**: `{config.storage.correlation_file}`")
            st.markdown(f"- **Alert File**: `{config.storage.alert_file}`")

        with tab_llm:
            st.markdown(f"- **Provider**: `{config.llm.provider}`")
            st.markdown(f"- **Model**: `{config.llm.model}`")
            st.markdown(f"- **URL**: `{config.llm.url}`")
            st.markdown(f"- **Timeout**: {config.llm.timeout}s")
            st.markdown(f"- **Retries**: {config.llm.retries}")

        with tab_api:
            st.markdown(f"- **Host**: `{config.api.host}`")
            st.markdown(f"- **Port**: {config.api.port}")
            st.markdown(f"- **Debug**: {config.api.debug}")
            st.markdown(f"- **Log Level**: `{config.api.log_level}`")
            st.markdown(f"- **Version**: `{config.version}`")

        with tab_corr:
            st.markdown(f"- **Time Window**: {config.correlation.time_window_minutes} minutes")
            st.markdown(f"- **Similarity Threshold**: {config.correlation.similarity_threshold}")
            st.markdown(f"- **Cluster Threshold**: {config.correlation.cluster_threshold}")

        with tab_alert:
            st.markdown(f"- **Suppress Window**: {config.alert.suppress_window_minutes} minutes")
            st.markdown(f"- **Flap Window**: {config.alert.flap_window_minutes} minutes")

    st.divider()

    st.subheader("About")
    st.markdown(f"""
    **OpsPilot AI** v{config.version}
    - Evidence-Grounded AI for Production Incident Investigation
    - Deterministic parsing + optional LLM enhancement
    - Rules-only fallback: works without any LLM
    - Schema version: 1.0
    """)
