"""
Page 1: Upload & Configure
Upload SQL files, view pre-loaded knowledge base, and configure settings.
"""
import streamlit as st
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.branding import inject_branding, branded_header, page_config, sidebar_branding, MAROON, ORANGE, CREAM, SUCCESS, WARNING, TEXT_DARK, CREAM_BORDER
from utils.state import init_state, DEFAULT_KB_PATH
from core.knowledge_base import KnowledgeBase

page_config("Upload & Configure", "📤")
init_state()
inject_branding()
sidebar_branding()

branded_header("Upload & Configure", "Upload SQL files and manage the knowledge base")

# ─── Knowledge Base Section ───────────────────────────────────────
st.markdown("### 📚 Knowledge Base")

kb_tab1, kb_tab2 = st.tabs(["Pre-Loaded Knowledge Base", "Upload New Mapping"])

with kb_tab1:
    st.markdown(f"""
    <div style="background: {CREAM}; border: 1px solid {CREAM_BORDER}; border-radius: 12px; padding: 1.2rem; margin-bottom: 1rem;">
        <div style="display: flex; align-items: center; gap: 0.5rem; margin-bottom: 0.8rem;">
            <span style="font-size: 1.3rem;">✅</span>
            <span style="font-weight: 700; color: {MAROON}; font-size: 1.1rem;">Default Knowledge Base Loaded</span>
        </div>
        <p style="color: {TEXT_DARK}; font-size: 0.9rem; margin: 0;">
            The DDM-USDH Mapping Excel has been pre-processed and loaded into the system.
        </p>
    </div>
    """, unsafe_allow_html=True)

    # Load or use cached KB
    if not st.session_state.get("kb_loaded"):
        if os.path.exists(DEFAULT_KB_PATH):
            with st.spinner("Loading knowledge base..."):
                kb = KnowledgeBase()
                kb.load_from_excel(DEFAULT_KB_PATH)
                st.session_state["kb"] = kb
                st.session_state["kb_loaded"] = True
                st.session_state["kb_stats"] = kb.get_stats()
        else:
            st.warning(f"Default knowledge base not found at: `{DEFAULT_KB_PATH}`")

    if st.session_state.get("kb_loaded"):
        stats = st.session_state["kb_stats"]
        c1, c2, c3 = st.columns(3)
        with c1:
            st.metric("Table Mappings", stats.get("table_mappings", 0))
            st.metric("Column Mappings", stats.get("column_mappings", 0))
        with c2:
            st.metric("Enumerations", stats.get("enumerations", 0))
            st.metric("Patterns", stats.get("patterns", 0))
        with c3:
            st.metric("Table Keys", stats.get("table_keys", 0))
            st.metric("Table Joins", stats.get("table_joins", 0))

        st.markdown(f"**Source:** `{os.path.basename(stats.get('source', ''))}`")
        st.markdown(f"**Sheets:** {', '.join(stats.get('sheets', []))}")

        # Show raw data in expanders
        kb = st.session_state["kb"]
        with st.expander("📋 View Column Mappings"):
            if kb.column_mappings:
                import pandas as pd
                mapping_rows = [{"DDM": f"{k[0]}.{k[1]}", "USDH": f"{v['usdh_table']}.{v['usdh_column']}", "Comments": v.get("comments", "")}
                               for k, v in kb.column_mappings.items()]
                st.dataframe(pd.DataFrame(mapping_rows), use_container_width=True, hide_index=True)

        with st.expander("🔢 View Enumerations"):
            if kb.enumerations:
                import pandas as pd
                enum_rows = [{"Column": k[0], "DDM Value": k[1], "USDH Value": v}
                            for (k, v) in kb.enumerations.items()]
                st.dataframe(pd.DataFrame(enum_rows), use_container_width=True, hide_index=True)

        with st.expander("🔑 View Table Keys"):
            if kb.table_keys:
                import pandas as pd
                key_rows = [{"Table": k, "Keys": ", ".join(v["keys"]), "Comments": v.get("comments", "")}
                           for k, v in kb.table_keys.items()]
                st.dataframe(pd.DataFrame(key_rows), use_container_width=True, hide_index=True)

with kb_tab2:
    uploaded_mapping = st.file_uploader(
        "Upload a new DDM-USDH Mapping Excel file",
        type=["xlsx"],
        key="mapping_upload"
    )
    if uploaded_mapping:
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False, suffix=".xlsx") as tmp:
            tmp.write(uploaded_mapping.read())
            tmp_path = tmp.name

        with st.spinner("Processing new mapping file..."):
            kb = KnowledgeBase()
            kb.load_from_excel(tmp_path)
            st.session_state["kb"] = kb
            st.session_state["kb_loaded"] = True
            st.session_state["kb_stats"] = kb.get_stats()
            st.success(f"✅ Knowledge base updated with {os.path.basename(uploaded_mapping.name)}")
            st.rerun()

# ─── SQL Upload Section ──────────────────────────────────────────
st.markdown("---")
st.markdown("### 📄 Upload SQL Files")

uploaded_files = st.file_uploader(
    "Upload legacy DB2 SQL files",
    type=["txt", "sql"],
    accept_multiple_files=True,
    key="sql_upload"
)

if uploaded_files:
    for f in uploaded_files:
        content = f.read().decode("utf-8", errors="replace")
        st.session_state["uploaded_sqls"][f.name] = content
        st.session_state["batch_status"][f.name] = "⏳ Pending"

    st.success(f"✅ {len(uploaded_files)} file(s) uploaded successfully!")

# Show pre-loaded sample files
sample_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Input Docs")
if os.path.exists(sample_dir):
    with st.expander("📂 Load from Input Docs folder"):
        sample_files = [f for f in os.listdir(sample_dir) if f.endswith(('.txt', '.sql'))]
        if sample_files:
            selected = st.multiselect("Select files to load", sample_files)
            if st.button("Load Selected Files", key="load_samples"):
                for fname in selected:
                    fpath = os.path.join(sample_dir, fname)
                    with open(fpath, "r", encoding="utf-8", errors="replace") as fh:
                        st.session_state["uploaded_sqls"][fname] = fh.read()
                        st.session_state["batch_status"][fname] = "⏳ Pending"
                st.success(f"✅ Loaded {len(selected)} file(s) from Input Docs")
                st.rerun()

# ─── Uploaded Files List ──────────────────────────────────────────
if st.session_state.get("uploaded_sqls"):
    st.markdown("---")
    st.markdown("### 📋 Uploaded Files")
    for fname, sql_text in st.session_state["uploaded_sqls"].items():
        status = st.session_state.get("batch_status", {}).get(fname, "⏳ Pending")
        line_count = len(sql_text.strip().splitlines())
        col1, col2, col3, col4 = st.columns([3, 1, 1, 2])
        with col1:
            st.markdown(f"**{fname}**")
        with col2:
            st.markdown(f"`{line_count} lines`")
        with col3:
            st.markdown(status)
        with col4:
            if st.button("Set Active", key=f"active_{fname}"):
                st.session_state["active_sql"] = fname
                st.success(f"Active: {fname}")

    st.markdown("---")
    st.info("👉 **Next step:** Go to the **🔍 Discovery** page to analyze your uploaded SQL files.")
