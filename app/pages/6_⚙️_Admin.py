"""
Page 6: Admin & Settings
Knowledge base management, override manager, model config, and API key management.
"""
import streamlit as st
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.branding import inject_branding, branded_header, page_config, sidebar_branding, MAROON, ORANGE, CREAM, CREAM_BORDER, TEXT_DARK
from utils.state import init_state
import pandas as pd

page_config("Admin", "⚙️")
init_state()
inject_branding()
sidebar_branding()

branded_header("Admin & Settings", "Manage knowledge base, overrides, and model configuration")

# ─── API & Model Config ──────────────────────────────────────────
st.markdown("### 🤖 Model Configuration")

col1, col2 = st.columns(2)
with col1:
    model = st.selectbox(
        "OpenAI Model",
        ["gpt-4o", "gpt-4o-mini", "gpt-4-turbo", "gpt-3.5-turbo"],
        index=["gpt-4o", "gpt-4o-mini", "gpt-4-turbo", "gpt-3.5-turbo"].index(
            st.session_state.get("openai_model", "gpt-4o")
        )
    )
    st.session_state["openai_model"] = model

with col2:
    temp = st.slider(
        "Temperature",
        min_value=0.0,
        max_value=1.0,
        value=st.session_state.get("temperature", 0.1),
        step=0.05,
        help="Lower = more deterministic, Higher = more creative"
    )
    st.session_state["temperature"] = temp

# API Key
st.markdown("---")
st.markdown("### 🔑 API Key")
api_key = os.getenv("OPENAI_API_KEY", "")
if api_key:
    masked = api_key[:8] + "..." + api_key[-4:]
    st.success(f"✅ API Key loaded from environment: `{masked}`")
else:
    new_key = st.text_input("Enter OpenAI API Key", type="password")
    if new_key:
        os.environ["OPENAI_API_KEY"] = new_key
        st.session_state["api_key_set"] = True
        st.success("✅ API Key set for this session")

# ─── Model Recommendation ────────────────────────────────────────
st.markdown("---")
st.markdown("### 💡 Model Recommendations")

st.markdown(f"""
<div style="background: {CREAM}; border: 1px solid {CREAM_BORDER}; border-radius: 12px; padding: 1.2rem;">
    <table style="width: 100%; border-collapse: collapse;">
        <tr style="border-bottom: 1px solid {CREAM_BORDER};">
            <th style="text-align: left; padding: 8px; color: {MAROON};">Model</th>
            <th style="text-align: left; padding: 8px; color: {MAROON};">Best For</th>
            <th style="text-align: left; padding: 8px; color: {MAROON};">Context</th>
            <th style="text-align: left; padding: 8px; color: {MAROON};">Speed</th>
        </tr>
        <tr style="border-bottom: 1px solid {CREAM_BORDER};">
            <td style="padding: 8px; font-weight: 600;">GPT-4o ⭐</td>
            <td style="padding: 8px;">Complex SQL with 100+ lines, nested CTEs</td>
            <td style="padding: 8px;">128K tokens</td>
            <td style="padding: 8px;">~30-60s</td>
        </tr>
        <tr style="border-bottom: 1px solid {CREAM_BORDER};">
            <td style="padding: 8px; font-weight: 600;">GPT-4o-mini</td>
            <td style="padding: 8px;">Simple queries under 50 lines, batch runs</td>
            <td style="padding: 8px;">128K tokens</td>
            <td style="padding: 8px;">~10-20s</td>
        </tr>
        <tr style="border-bottom: 1px solid {CREAM_BORDER};">
            <td style="padding: 8px; font-weight: 600;">GPT-4-turbo</td>
            <td style="padding: 8px;">Alternative for complex queries</td>
            <td style="padding: 8px;">128K tokens</td>
            <td style="padding: 8px;">~40-90s</td>
        </tr>
        <tr>
            <td style="padding: 8px; font-weight: 600;">GPT-3.5-turbo</td>
            <td style="padding: 8px;">Quick syntax-only checks (not recommended for full migration)</td>
            <td style="padding: 8px;">16K tokens</td>
            <td style="padding: 8px;">~5-10s</td>
        </tr>
    </table>
</div>
""", unsafe_allow_html=True)

# ─── Knowledge Base Manager ───────────────────────────────────────
st.markdown("---")
st.markdown("### 📚 Knowledge Base Manager")

if st.session_state.get("kb_loaded"):
    kb = st.session_state["kb"]
    stats = st.session_state["kb_stats"]

    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("Table Mappings", stats.get("table_mappings", 0))
    with c2:
        st.metric("Column Mappings", stats.get("column_mappings", 0))
    with c3:
        st.metric("Enumerations", stats.get("enumerations", 0))

    tab1, tab2, tab3, tab4 = st.tabs(["Mappings", "Enumerations", "Patterns", "Joins"])

    with tab1:
        if kb.column_mappings:
            rows = [{"DDM": f"{k[0]}.{k[1]}", "USDH": f"{v['usdh_table']}.{v['usdh_column']}", "Comments": v.get("comments", "")}
                   for k, v in kb.column_mappings.items()]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    with tab2:
        if kb.enumerations:
            rows = [{"Column": k[0], "DDM Value": k[1], "USDH Value": v}
                   for k, v in kb.enumerations.items()]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    with tab3:
        if kb.patterns:
            st.dataframe(pd.DataFrame(kb.patterns), use_container_width=True, hide_index=True)

    with tab4:
        if kb.table_joins:
            st.dataframe(pd.DataFrame(kb.table_joins), use_container_width=True, hide_index=True)

else:
    st.warning("Knowledge base not loaded. Go to **Upload & Configure** to load it.")

# ─── Override Manager ─────────────────────────────────────────────
st.markdown("---")
st.markdown("### 🔧 Override Manager")

overrides = st.session_state.get("overrides", {})
if overrides:
    for fname, file_overrides in overrides.items():
        if file_overrides:
            with st.expander(f"📄 {fname} ({len(file_overrides)} overrides)"):
                rows = [{"DDM": k, "USDH Override": v} for k, v in file_overrides.items()]
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
else:
    st.info("No developer overrides set yet. Use the **Conversion Workspace** to add overrides.")

# ─── Reset ────────────────────────────────────────────────────────
st.markdown("---")
st.markdown("### ⚠️ System Reset")

if st.button("🗑️ Clear All Session Data", type="secondary"):
    for key in ["uploaded_sqls", "discovery_results", "conversion_results", "test_results", "batch_status", "overrides"]:
        st.session_state[key] = {}
    st.success("✅ All session data cleared.")
    st.rerun()
