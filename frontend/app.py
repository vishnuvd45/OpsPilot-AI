"""Streamlit frontend for OpsPilot AI — Phase 1 MVP."""

import json
import sys
from pathlib import Path

import streamlit as st

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import asyncio
from app.services.investigator import InvestigationService

st.set_page_config(
    page_title="OpsPilot AI",
    page_icon="🔍",
    layout="wide",
)

st.title("OpsPilot AI")
st.caption("Evidence-Grounded Production Incident Investigation")


@st.cache_resource
def get_investigator():
    return InvestigationService()


def run_investigation(text: str):
    investigator = get_investigator()
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(investigator.investigate(text))
    finally:
        loop.close()


# Sidebar
with st.sidebar:
    st.header("Upload Report")
    uploaded_file = st.file_uploader(
        "Upload a job execution report",
        type=["txt", "log"],
        help="Supported formats: .txt, .log",
    )

    st.divider()
    st.header("Sample Reports")
    sample_dir = Path(__file__).parent.parent / "data" / "synthetic"
    sample_files = sorted(sample_dir.glob("report_*.txt")) if sample_dir.exists() else []
    selected_sample = st.selectbox(
        "Or select a sample report:",
        options=["(none)"] + [f.name for f in sample_files],
    )

# Main content
report_text = None

if uploaded_file is not None:
    report_text = uploaded_file.read().decode("utf-8", errors="replace")
elif selected_sample != "(none)":
    sample_path = sample_dir / selected_sample
    report_text = sample_path.read_text()

if report_text:
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("Report Preview")
        with st.expander("View raw report", expanded=False):
            st.code(report_text[:5000], language="text")

    if st.button("Investigate", type="primary", use_container_width=True):
        with st.spinner("Running investigation..."):
            try:
                result = run_investigation(report_text)
            except Exception as e:
                st.error(f"Investigation failed: {e}")
                st.stop()

        # Results
        st.success("Investigation complete")

        # Summary header
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Job", result.job_name or "Unknown")
        c2.metric("Category", result.failure_category.value)
        c3.metric("Classification Confidence", result.confidence.classification.value)
        c4.metric("Analysis Mode", result.analysis_mode.value)

        # Tabs
        tab_summary, tab_evidence, tab_hypotheses, tab_json = st.tabs(
            ["Summary", "Evidence", "Root Cause", "JSON"]
        )

        with tab_summary:
            st.text(result.report_summary)

        with tab_evidence:
            st.subheader("Collected Evidence")
            for ev in result.evidence:
                severity_color = "red" if "ERROR" in ev.observation.upper() else "blue"
                line_ref = f" (line {ev.line_number})" if ev.line_number else ""
                st.markdown(
                    f"**{ev.id}**{line_ref}: {ev.observation}"
                )

            if result.missing_evidence:
                st.subheader("Missing Evidence")
                for m in result.missing_evidence:
                    st.markdown(f"- ⚠️ {m}")

        with tab_hypotheses:
            st.subheader("Root Cause Hypotheses")
            for h in result.hypotheses:
                assessment_emoji = {
                    "CONFIRMED": "✅",
                    "PROBABLE": "🟡",
                    "POSSIBLE": "🟠",
                    "CONTRADICTED": "❌",
                    "INSUFFICIENT_EVIDENCE": "❓",
                }.get(h.assessment.value, "")
                st.markdown(f"{assessment_emoji} **{h.assessment.value}**: {h.cause}")
                if h.explanation:
                    st.info(f"LLM Analysis: {h.explanation}")
                if h.supporting_evidence:
                    st.caption(f"Supporting: {', '.join(h.supporting_evidence)}")

            st.subheader("Recommended Next Steps")
            for i, check in enumerate(result.recommended_checks, 1):
                st.markdown(f"{i}. {check}")

            st.subheader("Recovery Status")
            st.warning(f"Recovery Readiness: {result.recovery_readiness.value}")

        with tab_json:
            st.json(result.model_dump(mode="json"))

else:
    st.info("Upload a job report or select a sample to begin investigation.")
