"""
Page 3: Conversion Workspace
Side-by-side SQL display, transformation log, accuracy reporting, and override management.
"""
import streamlit as st
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.branding import inject_branding, branded_header, page_config, sidebar_branding, MAROON, ORANGE, CREAM, CREAM_BORDER, TEXT_DARK, SUCCESS, WARNING, DANGER
from utils.state import init_state
from core.translation_engine import TranslationEngine
from core.validator import validate_syntax, validate_schema, generate_diff_report
import pandas as pd

page_config("Conversion", "🔄")
init_state()
inject_branding()
sidebar_branding()

branded_header("Conversion Workspace", "Multi-pass GPT-4o translation with accuracy reporting")

# ─── File Selection ───────────────────────────────────────────────
uploaded = st.session_state.get("uploaded_sqls", {})
discovery_results = st.session_state.get("discovery_results", {})

if not uploaded:
    st.warning("⚠️ No SQL files uploaded. Go to **📤 Upload & Configure** first.")
    st.stop()

discovered_files = [f for f in uploaded.keys() if f in discovery_results]
if not discovered_files:
    st.warning("⚠️ No files have been analyzed yet. Run **🔍 Discovery** first.")
    st.stop()

selected_file = st.selectbox("Select file to convert", discovered_files)
sql_text = uploaded[selected_file]
discovery = discovery_results[selected_file]

# ─── Override Section ─────────────────────────────────────────────
with st.expander("🔧 Developer Overrides (optional)"):
    st.markdown("Provide column mappings or logic confirmations that the tool should use during conversion.")
    override_text = st.text_area(
        "Overrides (one per line: DDM_COLUMN = USDH_COLUMN)",
        value="\n".join(f"{k} = {v}" for k, v in st.session_state.get("overrides", {}).get(selected_file, {}).items()),
        height=100,
        key="override_input"
    )
    if override_text.strip():
        overrides = {}
        for line in override_text.strip().splitlines():
            if "=" in line:
                parts = line.split("=", 1)
                overrides[parts[0].strip()] = parts[1].strip()
        if selected_file not in st.session_state["overrides"]:
            st.session_state["overrides"][selected_file] = {}
        st.session_state["overrides"][selected_file] = overrides

# ─── Run Conversion ───────────────────────────────────────────────
if st.button("🔄 Run Conversion", type="primary", use_container_width=True):
    if not st.session_state.get("kb_loaded"):
        st.error("❌ Knowledge base not loaded. Go to Upload & Configure first.")
        st.stop()

    with st.spinner("Running multi-pass GPT-4o translation... This may take 30-60 seconds."):
        engine = TranslationEngine(
            model=st.session_state.get("openai_model", "gpt-4o"),
            temperature=st.session_state.get("temperature", 0.1)
        )
        overrides = st.session_state.get("overrides", {}).get(selected_file, {})
        result = engine.translate(
            sql_text,
            st.session_state["kb"],
            overrides=overrides if overrides else None,
            discovery=discovery
        )

        # Run validation
        syntax_result = validate_syntax(result["converted_sql"])
        schema_result = validate_schema(result["converted_sql"], st.session_state["kb"])
        diff_report = generate_diff_report(sql_text, result["converted_sql"], st.session_state["kb"])

        result["syntax_validation"] = syntax_result
        result["schema_validation"] = schema_result
        result["diff_report"] = diff_report

        st.session_state["conversion_results"][selected_file] = result
        st.session_state["batch_status"][selected_file] = "🔄 Converted"

# ─── Display Results ──────────────────────────────────────────────
result = st.session_state.get("conversion_results", {}).get(selected_file)
if not result:
    st.info("👆 Click **Run Conversion** to translate this SQL.")
    st.stop()

# ─── Accuracy Report ──────────────────────────────────────────────
accuracy = result.get("accuracy_report", {})
overall = accuracy.get("overall", 0)
overall_color = SUCCESS if overall >= 90 else (ORANGE if overall >= 70 else DANGER)

st.markdown(f"""
<div style="background: {CREAM}; border: 2px solid {overall_color}; border-radius: 12px; padding: 1.2rem; margin-bottom: 1rem;">
    <div style="display: flex; align-items: center; gap: 1rem;">
        <div style="font-size: 2.5rem; font-weight: 700; color: {overall_color};">{overall}%</div>
        <div>
            <div style="font-weight: 600; color: {TEXT_DARK};">Overall Conversion Accuracy</div>
            <div style="color: {TEXT_DARK}; font-size: 0.85rem;">Model: {result.get('model_used', 'gpt-4o')}</div>
        </div>
    </div>
</div>
""", unsafe_allow_html=True)

# Per-category breakdown
categories = accuracy.get("categories", {})
if categories:
    cols = st.columns(len(categories))
    for i, (cat, vals) in enumerate(categories.items()):
        with cols[i]:
            total = vals["total"]
            converted = vals["converted"]
            pct = (converted / total * 100) if total > 0 else 100
            color = SUCCESS if pct >= 90 else (ORANGE if pct >= 70 else DANGER)
            st.markdown(f"""
            <div style="text-align: center; padding: 0.5rem;">
                <div style="font-size: 1.3rem; font-weight: 700; color: {color};">{converted}/{total}</div>
                <div style="font-size: 0.8rem; color: {TEXT_DARK};">{cat}</div>
            </div>
            """, unsafe_allow_html=True)

# ─── Side-by-Side SQL ────────────────────────────────────────────
st.markdown("---")
st.markdown("### 📝 Side-by-Side Comparison")

col1, col2 = st.columns(2)
with col1:
    st.markdown(f"**Original DB2 SQL** ({discovery['line_count']} lines)")
    st.code(sql_text, language="sql")
with col2:
    converted_lines = len(result["converted_sql"].strip().splitlines())
    st.markdown(f"**Converted Databricks SQL** ({converted_lines} lines)")
    st.code(result["converted_sql"], language="sql")

# ─── Validation Results ──────────────────────────────────────────
st.markdown("---")
st.markdown("### ✅ Validation Results")

val_col1, val_col2 = st.columns(2)
with val_col1:
    syntax = result.get("syntax_validation", {})
    if syntax.get("valid"):
        st.success("✅ Syntax validation passed")
    else:
        st.error("❌ Syntax validation failed")
        for err in syntax.get("errors", []):
            st.markdown(f"- {err}")
    for warn in syntax.get("warnings", []):
        st.warning(f"⚠️ {warn}")

with val_col2:
    schema = result.get("schema_validation", {})
    if schema.get("valid"):
        st.success("✅ Schema validation passed")
    else:
        st.error("❌ Schema validation issues found")
        for item in schema.get("not_found", []):
            st.markdown(f"- {item}")
    for warn in schema.get("warnings", []):
        st.warning(f"⚠️ {warn}")

# ─── Transformation Log ──────────────────────────────────────────
with st.expander("📋 Transformation Log"):
    log = result.get("transformation_log", [])
    if log:
        df = pd.DataFrame(log)
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info("No detailed transformation log available.")

# ─── Diff Report ──────────────────────────────────────────────────
with st.expander("📊 Diff Report"):
    diff = result.get("diff_report", {})
    if diff.get("table_swaps"):
        st.markdown("**Table Swaps:**")
        for swap in diff["table_swaps"]:
            st.markdown(f"- `{swap['original']}` → `{swap['converted']}`")
    if diff.get("enum_swaps"):
        st.markdown("**Enumeration Swaps:**")
        for swap in diff["enum_swaps"]:
            st.markdown(f"- `{swap['column']}`: `'{swap['original_value']}'` → `'{swap['converted_value']}'`")
    if diff.get("syntax_changes"):
        st.markdown("**Syntax Changes:**")
        for change in diff["syntax_changes"]:
            st.markdown(f"- {change['description']}: `{change['original']}` → `{change['converted']}`")
    if diff.get("annotations"):
        st.markdown("**Performance Annotations:**")
        for ann in diff["annotations"]:
            st.markdown(f"- [{ann['type']}] {ann['text']}")

# ─── Download ─────────────────────────────────────────────────────
st.markdown("---")
st.download_button(
    "💾 Download Converted SQL",
    result["converted_sql"],
    file_name=f"converted_{selected_file}",
    mime="text/plain"
)

st.info("👉 **Next step:** Go to **🧪 Testing** to validate the conversion with mock data.")
