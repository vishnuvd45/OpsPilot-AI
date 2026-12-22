"""Streamlit frontend for OpsPilot AI — Phase 3 Enhanced Dashboard."""

import json
import sys
from pathlib import Path

import streamlit as st

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import asyncio
from app.services.investigator import InvestigationService
from app.services.history import HistoryStore
from app.services.feedback import FeedbackStore
from app.services.correlation import CorrelationEngine
from app.services.alerting import AlertManager
from app.services.runbook import RunbookService

st.set_page_config(
    page_title="OpsPilot AI",
    page_icon="🔍",
    layout="wide",
)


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


def run_investigation(text: str):
    investigator = get_investigator()
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(investigator.investigate(text))
    finally:
        loop.close()


# ---- Sidebar navigation ----

with st.sidebar:
    st.title("OpsPilot AI")
    st.caption("Evidence-Grounded Incident Investigation")
    st.divider()

    page = st.radio(
        "Navigation",
        ["🔍 Investigate", "📊 Dashboard", "📜 History", "🔔 Alerts", "🔗 Correlations", "📖 Runbooks"],
        label_visibility="collapsed",
    )

# ---- Page: Investigate ----

if page == "🔍 Investigate":
    st.header("Investigate Report")

    col_upload, col_sample = st.columns(2)

    with col_upload:
        st.subheader("Upload Report")
        uploaded_file = st.file_uploader(
            "Upload a job execution report",
            type=["txt", "log"],
            help="Supported formats: .txt, .log",
        )

    with col_sample:
        st.subheader("Sample Reports")
        sample_dir = Path(__file__).parent.parent / "data" / "synthetic"
        sample_files = sorted(sample_dir.glob("report_*.txt")) if sample_dir.exists() else []
        selected_sample = st.selectbox(
            "Select a sample report:",
            options=["(none)"] + [f.name for f in sample_files],
        )

    # Determine report text
    report_text = None
    if uploaded_file is not None:
        report_text = uploaded_file.read().decode("utf-8", errors="replace")
    elif selected_sample != "(none)":
        sample_path = sample_dir / selected_sample
        report_text = sample_path.read_text()

    if report_text:
        with st.expander("View raw report", expanded=False):
            st.code(report_text[:5000], language="text")

        if st.button("Investigate", type="primary", use_container_width=True):
            with st.spinner("Running investigation..."):
                try:
                    result = run_investigation(report_text)
                except Exception as e:
                    st.error(f"Investigation failed: {e}")
                    st.stop()

            st.success("Investigation complete")

            # Metrics row
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Job", result.job_name or "Unknown")
            c2.metric("Category", result.failure_category.value)
            c3.metric("Confidence", result.confidence.classification.value)
            c4.metric("Mode", result.analysis_mode.value)

            # Severity if available
            if hasattr(result, "severity") and result.severity:
                st.info(f"Severity: **{result.severity.value}**")

            # Tabs
            tab_summary, tab_evidence, tab_hypotheses, tab_runbook, tab_json = st.tabs(
                ["Summary", "Evidence", "Root Cause", "Runbook", "JSON"]
            )

            with tab_summary:
                st.text(result.report_summary)

            with tab_evidence:
                st.subheader("Collected Evidence")
                for ev in result.evidence:
                    line_ref = f" (line {ev.line_number})" if ev.line_number else ""
                    st.markdown(f"**{ev.id}**{line_ref}: {ev.observation}")

                if result.missing_evidence:
                    st.subheader("Missing Evidence")
                    for m in result.missing_evidence:
                        st.markdown(f"- ⚠️ {m}")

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
                        st.info(f"LLM Analysis: {h.explanation}")
                    if h.supporting_evidence:
                        st.caption(f"Supporting: {', '.join(h.supporting_evidence)}")

                st.subheader("Recommended Next Steps")
                for i, check in enumerate(result.recommended_checks, 1):
                    st.markdown(f"{i}. {check}")

                st.subheader("Recovery Status")
                st.warning(f"Recovery Readiness: {result.recovery_readiness.value}")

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

            with tab_json:
                st.json(result.model_dump(mode="json"))
    else:
        st.info("Upload a job report or select a sample to begin investigation.")


# ---- Page: Dashboard ----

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
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total Investigations", len(all_investigations))
    m2.metric("Open Alerts", alert_stats.get("open", 0))
    m3.metric("Feedback Submissions", feedback_stats.get("total", 0))
    acceptance_rate = feedback_stats.get("acceptance_rate", 0)
    m4.metric("Acceptance Rate", f"{acceptance_rate:.0%}" if isinstance(acceptance_rate, float) else "N/A")

    st.divider()

    # Category breakdown
    if all_investigations:
        st.subheader("Failure Categories")
        category_counts: dict[str, int] = {}
        severity_counts: dict[str, int] = {}
        for inv in all_investigations:
            cat = inv.get("failure_category", "UNKNOWN")
            category_counts[cat] = category_counts.get(cat, 0) + 1
            sev = inv.get("severity", "UNASSESSED")
            severity_counts[sev] = severity_counts.get(sev, 0) + 1

        cat_col, sev_col = st.columns(2)
        with cat_col:
            st.markdown("**By Category**")
            for cat, count in sorted(category_counts.items(), key=lambda x: -x[1]):
                st.markdown(f"- {cat}: **{count}**")

        with sev_col:
            st.markdown("**By Severity**")
            for sev, count in sorted(severity_counts.items(), key=lambda x: -x[1]):
                st.markdown(f"- {sev}: **{count}**")
    else:
        st.info("No investigations recorded yet. Run an investigation to populate the dashboard.")

    # Alert summary
    if all_alerts:
        st.subheader("Recent Alerts")
        for alert in all_alerts[:10]:
            status_icon = {"OPEN": "🔴", "ACKNOWLEDGED": "🟡", "RESOLVED": "🟢"}.get(
                alert.get("status", ""), "⚪"
            )
            st.markdown(
                f"{status_icon} **{alert.get('title', 'Untitled')}** — "
                f"{alert.get('severity', 'UNKNOWN')} | {alert.get('status', 'UNKNOWN')}"
            )


# ---- Page: History ----

elif page == "📜 History":
    st.header("Investigation History")

    history = get_history()
    all_inv = history.list_all()

    if not all_inv:
        st.info("No investigations recorded yet.")
    else:
        st.caption(f"{len(all_inv)} investigations on record")

        # Filters
        fc1, fc2 = st.columns(2)
        with fc1:
            filter_category = st.selectbox(
                "Filter by category",
                ["All"] + sorted(set(inv.get("failure_category", "") for inv in all_inv)),
            )
        with fc2:
            filter_job = st.text_input("Filter by job name", "")

        for inv in reversed(all_inv):  # newest first
            cat = inv.get("failure_category", "UNKNOWN")
            job = inv.get("job_name", "")

            if filter_category != "All" and cat != filter_category:
                continue
            if filter_job and filter_job.lower() not in (job or "").lower():
                continue

            inv_id = inv.get("investigation_id", "?")
            created = inv.get("created_at", "")[:19]
            sev = inv.get("severity", "UNASSESSED")

            with st.expander(f"[{inv_id}] {job or 'Unknown'} — {cat} ({sev}) — {created}"):
                st.json(inv)


# ---- Page: Alerts ----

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
        st.info("No alerts generated yet.")
    else:
        # Filter
        status_filter = st.selectbox("Status filter", ["All", "OPEN", "ACKNOWLEDGED", "RESOLVED"])

        for alert in alerts:
            if status_filter != "All" and alert.get("status") != status_filter:
                continue

            status = alert.get("status", "UNKNOWN")
            icon = {"OPEN": "🔴", "ACKNOWLEDGED": "🟡", "RESOLVED": "🟢"}.get(status, "⚪")
            severity = alert.get("severity", "UNKNOWN")
            title = alert.get("title", "Untitled")
            alert_id = alert.get("alert_id", "?")
            created = alert.get("created_at", "")[:19] if alert.get("created_at") else ""

            with st.expander(f"{icon} [{severity}] {title} — {created}"):
                st.markdown(f"**Alert ID:** {alert_id}")
                st.markdown(f"**Type:** {alert.get('alert_type', 'UNKNOWN')}")
                st.markdown(f"**Status:** {status}")
                if alert.get("description"):
                    st.markdown(f"**Description:** {alert['description']}")
                if alert.get("investigation_ids"):
                    st.markdown(f"**Investigations:** {', '.join(alert['investigation_ids'])}")

                col_a, col_r = st.columns(2)
                if status == "OPEN":
                    if col_a.button("Acknowledge", key=f"ack_{alert_id}"):
                        alerting.acknowledge(alert_id, "dashboard_user")
                        st.rerun()
                if status in ("OPEN", "ACKNOWLEDGED"):
                    if col_r.button("Resolve", key=f"res_{alert_id}"):
                        alerting.resolve(alert_id)
                        st.rerun()


# ---- Page: Correlations ----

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
                st.markdown(f"**Summary:** {summary}")
                if cats:
                    st.markdown(f"**Categories:** {', '.join(cats)}")
                if envs:
                    st.markdown(f"**Environments:** {', '.join(envs)}")
                st.markdown(f"**Investigations:** {', '.join(inv_ids)}")

                if cluster.get("links"):
                    st.subheader("Correlation Links")
                    for link in cluster["links"]:
                        st.markdown(
                            f"- {link.get('source_id')} ↔ {link.get('target_id')} "
                            f"(score: {link.get('score', 0):.2f}) — "
                            f"{', '.join(link.get('reasons', []))}"
                        )


# ---- Page: Runbooks ----

elif page == "📖 Runbooks":
    st.header("Runbook Library")

    runbook_svc = get_runbook()
    runbooks = runbook_svc.list_runbooks()

    st.caption(f"{len(runbooks)} runbooks available")

    for rb in runbooks:
        with st.expander(f"[{rb.runbook_id}] {rb.title} — {rb.failure_category.value}"):
            st.markdown(rb.description)

            rc1, rc2, rc3 = st.columns(3)
            rc1.metric("Est. Time", f"{rb.estimated_time_minutes} min")
            rc2.metric("Escalation", "Yes" if rb.requires_escalation else "No")
            rc3.metric("Steps", len(rb.steps))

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
