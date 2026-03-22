"""
Session State Management
Centralized state initialization and accessors for the SQL Migrator app.
"""
import streamlit as st
import os

DEFAULT_KB_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "Input Docs",
    "DDM-USDH Mapping - Dental Pricing automation.xlsx"
)

def init_state():
    """Initialize all session state keys with defaults."""
    defaults = {
        # Knowledge Base
        "kb": None,
        "kb_loaded": False,
        "kb_path": DEFAULT_KB_PATH,
        "kb_stats": {},

        # Uploaded SQL files
        "uploaded_sqls": {},          # {filename: sql_text}
        "active_sql": None,           # Currently selected SQL filename

        # Discovery
        "discovery_results": {},      # {filename: discovery_report}

        # Conversion
        "conversion_results": {},     # {filename: {original, converted, report, accuracy}}
        "overrides": {},              # {filename: overrides_dict}

        # Testing
        "test_results": {},           # {filename: test_report}

        # Batch tracking
        "batch_status": {},           # {filename: status_string}

        # Settings
        "openai_model": os.getenv("OPENAI_MODEL", "gpt-4o"),
        "temperature": 0.1,
        "api_key_set": bool(os.getenv("OPENAI_API_KEY")),
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def get_state(key, default=None):
    """Get a session state value."""
    return st.session_state.get(key, default)


def set_state(key, value):
    """Set a session state value."""
    st.session_state[key] = value


def get_uploaded_filenames():
    """Get list of uploaded SQL filenames."""
    return list(st.session_state.get("uploaded_sqls", {}).keys())


def get_active_sql_text():
    """Get the SQL text for the currently active file."""
    active = st.session_state.get("active_sql")
    if active:
        return st.session_state.get("uploaded_sqls", {}).get(active)
    return None


def update_batch_status(filename, status):
    """Update the batch status for a specific file."""
    if "batch_status" not in st.session_state:
        st.session_state["batch_status"] = {}
    st.session_state["batch_status"][filename] = status
