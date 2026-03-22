"""
SQL-to-Databricks Migration App — Home Page
Powered by Factspan
"""
import streamlit as st
import sys
import os

# Add app directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
load_dotenv()

from utils.branding import inject_branding, branded_header, branded_card, page_config, sidebar_branding
from utils.state import init_state

page_config("Home", "🏠")
init_state()
inject_branding()
sidebar_branding()

# ─── Hero Section ─────────────────────────────────────────────────
branded_header(
    "SQL-to-Databricks Migration Engine",
    "AI-powered legacy DB2 SQL migration with discovery, validation, and mock testing"
)

# ─── Quick Stats ──────────────────────────────────────────────────
col1, col2, col3, col4 = st.columns(4)

uploaded = len(st.session_state.get("uploaded_sqls", {}))
discovered = len(st.session_state.get("discovery_results", {}))
converted = len(st.session_state.get("conversion_results", {}))
tested = len(st.session_state.get("test_results", {}))

with col1:
    st.metric("📤 Uploaded", uploaded)
with col2:
    st.metric("🔍 Discovered", discovered)
with col3:
    st.metric("🔄 Converted", converted)
with col4:
    st.metric("🧪 Tested", tested)

st.markdown("---")

# ─── Navigation Cards ────────────────────────────────────────────
st.markdown("### 🗺️ Getting Started")

col1, col2, col3 = st.columns(3)

with col1:
    branded_card(
        "Upload & Configure",
        "Upload legacy SQL files and configure the knowledge base with table mappings, enumerations, and patterns.",
        "📤"
    )

with col2:
    branded_card(
        "Discovery Analysis",
        "Analyze SQL complexity, extract tables, columns, CTEs, and check mapping coverage before conversion.",
        "🔍"
    )

with col3:
    branded_card(
        "Conversion Workspace",
        "Run multi-pass GPT-4o translation with side-by-side comparison and real-time accuracy reporting.",
        "🔄"
    )

col1, col2, col3 = st.columns(3)

with col1:
    branded_card(
        "Testing Console",
        "Execute mock tests with synthetic data, compare legacy and converted SQL outputs row-by-row.",
        "🧪"
    )

with col2:
    branded_card(
        "Batch Dashboard",
        "Track migration progress across all queries — identify top blockers and export results.",
        "📊"
    )

with col3:
    branded_card(
        "Admin & Settings",
        "Manage the knowledge base, developer overrides, LLM model configuration, and API keys.",
        "⚙️"
    )

# ─── Workflow ─────────────────────────────────────────────────────
st.markdown("---")
st.markdown("### 🔄 Migration Workflow")

st.markdown("""
<div style="display: flex; align-items: center; justify-content: center; gap: 8px; flex-wrap: wrap; padding: 1rem 0;">
    <div style="background: #B5485D; color: white; padding: 12px 20px; border-radius: 10px; font-weight: 600; text-align: center; min-width: 130px;">
        📤 Upload SQL
    </div>
    <div style="color: #666; font-size: 1.5rem;">→</div>
    <div style="background: #FFF8F0; border: 1px solid #E6D5C3; padding: 12px 20px; border-radius: 10px; font-weight: 600; text-align: center; min-width: 130px; color: #333;">
        🔍 Discover
    </div>
    <div style="color: #666; font-size: 1.5rem;">→</div>
    <div style="background: #FFF8F0; border: 1px solid #E6D5C3; padding: 12px 20px; border-radius: 10px; font-weight: 600; text-align: center; min-width: 130px; color: #333;">
        🔄 Convert
    </div>
    <div style="color: #666; font-size: 1.5rem;">→</div>
    <div style="background: #FFF8F0; border: 1px solid #E6D5C3; padding: 12px 20px; border-radius: 10px; font-weight: 600; text-align: center; min-width: 130px; color: #333;">
        🧪 Test
    </div>
    <div style="color: #666; font-size: 1.5rem;">→</div>
    <div style="background: #E8732A; color: white; padding: 12px 20px; border-radius: 10px; font-weight: 600; text-align: center; min-width: 130px;">
        ✅ Sign Off
    </div>
</div>
""", unsafe_allow_html=True)

# ─── Footer ───────────────────────────────────────────────────────
st.markdown("---")
st.markdown("""
<div style="text-align: center; opacity: 0.5; font-size: 0.85rem; padding: 1rem 0;">
    SQL-to-Databricks Migration Engine v1.0 · Powered by <strong>Factspan</strong> · GPT-4o
</div>
""", unsafe_allow_html=True)
