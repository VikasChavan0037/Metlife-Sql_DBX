"""
Page 4: Testing Console
Mock data testing with synthetic data generation, execution, and comparison.
"""
import streamlit as st
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.branding import inject_branding, branded_header, page_config, sidebar_branding, MAROON, ORANGE, CREAM, CREAM_BORDER, TEXT_DARK, SUCCESS, DANGER
from utils.state import init_state
from core.mock_tester import generate_mock_data, execute_sql_on_mock, compare_results
import pandas as pd

page_config("Testing", "🧪")
init_state()
inject_branding()
sidebar_branding()

branded_header("Testing Console", "Mock data testing with synthetic data and automated comparison")

# ─── File Selection ───────────────────────────────────────────────
conversion_results = st.session_state.get("conversion_results", {})
if not conversion_results:
    st.warning("⚠️ No conversions done yet. Run a **🔄 Conversion** first.")
    st.stop()

selected_file = st.selectbox("Select converted file to test", list(conversion_results.keys()))
result = conversion_results[selected_file]
discovery = st.session_state.get("discovery_results", {}).get(selected_file, {})
sql_original = st.session_state.get("uploaded_sqls", {}).get(selected_file, "")

# ─── Test Pipeline ────────────────────────────────────────────────
st.markdown("### 🧪 Test Pipeline")

# Show the 4-layer pipeline status
test_result = st.session_state.get("test_results", {}).get(selected_file)

layers = [
    ("Layer 1: Syntax", result.get("syntax_validation", {}).get("valid", None)),
    ("Layer 2: Schema", result.get("schema_validation", {}).get("valid", None)),
    ("Layer 3: Logic", None),
    ("Layer 4: Data", None if not test_result else test_result.get("comparison", {}).get("match", None)),
]

cols = st.columns(4)
for i, (name, status) in enumerate(layers):
    with cols[i]:
        if status is True:
            st.markdown(f"""
            <div style="background: {SUCCESS}; color: white; padding: 1rem; border-radius: 10px; text-align: center;">
                <div style="font-size: 1.5rem;">✅</div>
                <div style="font-weight: 600; font-size: 0.85rem;">{name}</div>
                <div style="font-size: 0.75rem;">PASSED</div>
            </div>
            """, unsafe_allow_html=True)
        elif status is False:
            st.markdown(f"""
            <div style="background: {DANGER}; color: white; padding: 1rem; border-radius: 10px; text-align: center;">
                <div style="font-size: 1.5rem;">❌</div>
                <div style="font-weight: 600; font-size: 0.85rem;">{name}</div>
                <div style="font-size: 0.75rem;">FAILED</div>
            </div>
            """, unsafe_allow_html=True)
        else:
            st.markdown(f"""
            <div style="background: {CREAM}; border: 1px solid {CREAM_BORDER}; padding: 1rem; border-radius: 10px; text-align: center;">
                <div style="font-size: 1.5rem;">⏳</div>
                <div style="font-weight: 600; font-size: 0.85rem; color: {TEXT_DARK};">{name}</div>
                <div style="font-size: 0.75rem; color: {TEXT_DARK};">Pending</div>
            </div>
            """, unsafe_allow_html=True)

# ─── Run Mock Tests ───────────────────────────────────────────────
st.markdown("---")
if st.button("🧪 Run Mock Tests", type="primary", use_container_width=True):
    if not st.session_state.get("kb_loaded"):
        st.error("❌ Knowledge base not loaded.")
        st.stop()

    with st.spinner("Generating mock data..."):
        mock_data = generate_mock_data(discovery, st.session_state["kb"])

    with st.spinner("Executing legacy SQL on mock DDM data..."):
        legacy_result = execute_sql_on_mock(sql_original, mock_data["ddm_tables"], dialect="ddm")

    with st.spinner("Executing converted SQL on mock USDH data..."):
        converted_result = execute_sql_on_mock(result["converted_sql"], mock_data["usdh_tables"], dialect="usdh")

    with st.spinner("Comparing results..."):
        comparison = compare_results(legacy_result, converted_result)

    test_data = {
        "mock_data": mock_data,
        "legacy_result": legacy_result,
        "converted_result": converted_result,
        "comparison": comparison
    }
    st.session_state["test_results"][selected_file] = test_data
    st.session_state["batch_status"][selected_file] = "🧪 Tested" if comparison["match"] else "⚠️ Test Failed"
    st.rerun()

# ─── Display Test Results ─────────────────────────────────────────
if test_result:
    comparison = test_result["comparison"]
    legacy_res = test_result["legacy_result"]
    converted_res = test_result["converted_result"]

    st.markdown("### 📊 Test Results")

    # Checks table
    if comparison.get("checks"):
        check_data = []
        for check in comparison["checks"]:
            check_data.append({
                "Check": check["name"],
                "Legacy": check["legacy"],
                "Converted": check["converted"],
                "Result": "✅ PASS" if check["pass"] else "❌ FAIL"
            })
        st.dataframe(pd.DataFrame(check_data), use_container_width=True, hide_index=True)

    # Overall verdict
    if comparison["match"]:
        st.success("### ✅ ALL TESTS PASSED")
    else:
        st.error("### ❌ SOME TESTS FAILED — Review the results above")

    # Mock data preview
    with st.expander("📋 Mock Data Preview"):
        tab1, tab2 = st.tabs(["DDM Tables", "USDH Tables"])
        with tab1:
            for name, df in test_result["mock_data"]["ddm_tables"].items():
                st.markdown(f"**{name}** ({len(df)} rows)")
                st.dataframe(df.head(10), use_container_width=True, hide_index=True)
        with tab2:
            for name, df in test_result["mock_data"]["usdh_tables"].items():
                st.markdown(f"**{name}** ({len(df)} rows)")
                st.dataframe(df.head(10), use_container_width=True, hide_index=True)

    # Query output preview
    with st.expander("📄 Query Outputs"):
        col1, col2 = st.columns(2)
        with col1:
            st.markdown("**Legacy SQL Output**")
            if legacy_res["success"]:
                st.dataframe(legacy_res["result_df"].head(20), use_container_width=True, hide_index=True)
            else:
                st.error(f"Execution failed: {legacy_res['error']}")
        with col2:
            st.markdown("**Converted SQL Output**")
            if converted_res["success"]:
                st.dataframe(converted_res["result_df"].head(20), use_container_width=True, hide_index=True)
            else:
                st.error(f"Execution failed: {converted_res['error']}")

    st.markdown("---")
    st.info("👉 **Next step:** Go to **📊 Batch Dashboard** to track overall migration progress.")
