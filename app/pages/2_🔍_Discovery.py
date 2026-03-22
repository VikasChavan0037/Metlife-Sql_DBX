"""
Page 2: Discovery Dashboard
Analyze SQL complexity, extract metadata, and check mapping coverage.
"""
import streamlit as st
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.branding import inject_branding, branded_header, page_config, sidebar_branding, MAROON, ORANGE, CREAM, CREAM_BORDER, TEXT_DARK, SUCCESS, DANGER
from utils.state import init_state
from core.sql_parser import parse_sql, check_mapping_coverage
import pandas as pd

page_config("Discovery", "🔍")
init_state()
inject_branding()
sidebar_branding()

branded_header("Discovery Dashboard", "Analyze SQL complexity and mapping coverage before conversion")

# ─── File Selection ───────────────────────────────────────────────
uploaded = st.session_state.get("uploaded_sqls", {})
if not uploaded:
    st.warning("⚠️ No SQL files uploaded yet. Go to **📤 Upload & Configure** first.")
    st.stop()

selected_file = st.selectbox("Select SQL file to analyze", list(uploaded.keys()))
if selected_file:
    st.session_state["active_sql"] = selected_file

sql_text = uploaded.get(selected_file, "")

# ─── Run Discovery ────────────────────────────────────────────────
if st.button("🔍 Run Discovery Analysis", type="primary", use_container_width=True):
    with st.spinner("Parsing SQL and extracting metadata..."):
        discovery = parse_sql(sql_text)

        # Check mapping coverage if KB is loaded
        if st.session_state.get("kb_loaded"):
            coverage = check_mapping_coverage(discovery, st.session_state["kb"])
            discovery["coverage"] = coverage

        st.session_state["discovery_results"][selected_file] = discovery
        st.session_state["batch_status"][selected_file] = "🔍 Discovered"

# ─── Display Results ──────────────────────────────────────────────
discovery = st.session_state.get("discovery_results", {}).get(selected_file)
if not discovery:
    st.info("👆 Click **Run Discovery Analysis** to analyze this SQL file.")
    with st.expander("📄 Preview SQL"):
        st.code(sql_text[:3000], language="sql")
    st.stop()

# ─── Complexity Card ──────────────────────────────────────────────
complexity = discovery.get("complexity", {})
level = complexity.get("level", "UNKNOWN")
score = complexity.get("score", 0)
color = complexity.get("color", "#666")

st.markdown(f"""
<div style="background: {CREAM}; border: 2px solid {color}; border-radius: 12px; padding: 1.2rem; margin-bottom: 1.5rem;">
    <div style="display: flex; align-items: center; justify-content: space-between;">
        <div>
            <span style="font-size: 1.6rem; font-weight: 700; color: {color};">{level}</span>
            <span style="font-size: 0.9rem; color: {TEXT_DARK}; margin-left: 8px;">Complexity Score: {score}</span>
        </div>
        <div style="font-size: 0.9rem; color: {TEXT_DARK};">
            {discovery['line_count']} lines · {len(discovery.get('ctes', []))} CTEs · {len(discovery.get('joins', []))} joins · {len(discovery.get('case_blocks', []))} CASE blocks
        </div>
    </div>
</div>
""", unsafe_allow_html=True)

# ─── Metrics Row ──────────────────────────────────────────────────
c1, c2, c3, c4, c5 = st.columns(5)
with c1:
    st.metric("📊 Tables", len(discovery.get("tables", [])))
with c2:
    st.metric("📋 Columns", len(discovery.get("columns", [])))
with c3:
    st.metric("🔢 Enumerations", sum(f["count"] for f in discovery.get("db2_functions", []) if "CHAR" not in f["function"]))
with c4:
    st.metric("⚙️ DB2 Functions", len(discovery.get("db2_functions", [])))
with c5:
    st.metric("📎 Parameters", len(discovery.get("parameters", [])))

# ─── Mapping Coverage ────────────────────────────────────────────
coverage = discovery.get("coverage")
if coverage:
    st.markdown("---")
    st.markdown("### 📊 Mapping Coverage")

    pct = coverage["coverage_pct"]
    pct_color = SUCCESS if pct >= 80 else (ORANGE if pct >= 50 else DANGER)

    st.markdown(f"""
    <div style="background: {CREAM}; border: 1px solid {CREAM_BORDER}; border-radius: 12px; padding: 1.2rem; margin-bottom: 1rem;">
        <div style="display: flex; align-items: center; gap: 1rem;">
            <div style="font-size: 2.5rem; font-weight: 700; color: {pct_color};">{pct}%</div>
            <div>
                <div style="font-weight: 600; color: {TEXT_DARK};">{coverage['mapped']} of {coverage['total']} columns mapped</div>
                <div style="color: {TEXT_DARK}; font-size: 0.85rem;">{coverage['unmapped_count']} columns need mapping</div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.progress(pct / 100)

    col1, col2 = st.columns(2)
    with col1:
        with st.expander(f"✅ Mapped Columns ({coverage['mapped']})"):
            if coverage.get("mapped_columns"):
                df = pd.DataFrame(coverage["mapped_columns"])
                st.dataframe(df, use_container_width=True, hide_index=True)
    with col2:
        with st.expander(f"❌ Unmapped Columns ({coverage['unmapped_count']})"):
            for col in coverage.get("unmapped_columns", []):
                st.markdown(f"- `{col}`")

# ─── Detailed Analysis Tabs ──────────────────────────────────────
st.markdown("---")
st.markdown("### 🔎 Detailed Analysis")

tab1, tab2, tab3, tab4, tab5 = st.tabs(["Tables", "CTEs", "CASE Blocks", "DB2 Functions", "Parameters"])

with tab1:
    if discovery.get("tables"):
        for t in discovery["tables"]:
            mapped_to = st.session_state["kb"].get_table_mapping(t) or st.session_state["kb"].get_table_mapping(t.split(".")[-1]) if st.session_state.get("kb_loaded") else None
            status = f"→ `{mapped_to}`" if mapped_to else "❌ No mapping"
            st.markdown(f"- `{t}` {status}")

with tab2:
    if discovery.get("ctes"):
        for cte in discovery["ctes"]:
            deps = ", ".join(cte["dependencies"]) if cte["dependencies"] else "none"
            st.markdown(f"- **{cte['name']}** ({cte['line_count']} lines) — depends on: {deps}")
    else:
        st.info("No CTEs found in this SQL.")

with tab3:
    if discovery.get("case_blocks"):
        for block in discovery["case_blocks"]:
            with st.expander(f"CASE: {block['alias']} ({block['when_count']} WHENs)"):
                st.code(block["preview"], language="sql")
    else:
        st.info("No CASE blocks found.")

with tab4:
    if discovery.get("db2_functions"):
        df = pd.DataFrame(discovery["db2_functions"])
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info("No DB2-specific functions found.")

with tab5:
    if discovery.get("parameters"):
        for p in discovery["parameters"]:
            st.markdown(f"- `:{p}`")
    else:
        st.info("No parameter bindings found.")

# ─── Next Step ────────────────────────────────────────────────────
st.markdown("---")
if coverage and coverage["coverage_pct"] > 0:
    st.info("👉 **Next step:** Go to **🔄 Conversion** to translate this SQL to Databricks format.")
else:
    st.warning("⚠️ Low mapping coverage. Consider uploading additional mappings before converting.")
