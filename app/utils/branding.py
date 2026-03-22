"""
Factspan Branding Module
Provides consistent Factspan-branded styling across all Streamlit pages.
"""
import streamlit as st

# ─── Color Palette (from branding_guidelines.md) ───────────────────────────
MAROON = "#B5485D"
MAROON_DARK = "#9E3C50"
ORANGE = "#E8732A"
ORANGE_DARK = "#D4691F"
CREAM = "#FFF8F0"
CREAM_BORDER = "#E6D5C3"
PEACH_LIGHT = "#FCE4D4"
TEXT_DARK = "#333333"
ARROW_GRAY = "#666666"
ARROW_LIGHT = "#999999"
WHITE = "#FFFFFF"

# Status colors
SUCCESS = "#2d6a4f"
WARNING = "#e9c46a"
DANGER = "#e63946"
INFO = "#457b9d"


def inject_branding():
    """Inject Factspan branding CSS into the Streamlit page."""
    st.markdown(f"""
    <style>
        /* ─── Global ──────────────────────────────────────────── */
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');

        html, body, [class*="css"] {{
            font-family: 'Inter', sans-serif;
        }}

        /* ─── Sidebar ─────────────────────────────────────────── */
        [data-testid="stSidebar"] {{
            background: linear-gradient(180deg, {MAROON_DARK} 0%, {MAROON} 100%);
        }}
        [data-testid="stSidebar"] * {{
            color: {WHITE} !important;
        }}
        [data-testid="stSidebar"] .stSelectbox label,
        [data-testid="stSidebar"] .stRadio label {{
            color: {PEACH_LIGHT} !important;
        }}

        /* ─── Buttons ─────────────────────────────────────────── */
        .stButton > button {{
            background: linear-gradient(135deg, {MAROON} 0%, {MAROON_DARK} 100%);
            color: {WHITE};
            border: none;
            border-radius: 8px;
            padding: 0.5rem 1.5rem;
            font-weight: 600;
            transition: all 0.3s ease;
            box-shadow: 0 2px 8px rgba(181, 72, 93, 0.3);
        }}
        .stButton > button:hover {{
            background: linear-gradient(135deg, {ORANGE} 0%, {ORANGE_DARK} 100%);
            box-shadow: 0 4px 16px rgba(232, 115, 42, 0.4);
            transform: translateY(-1px);
        }}

        /* ─── Tabs ────────────────────────────────────────────── */
        .stTabs [data-baseweb="tab-list"] {{
            gap: 4px;
        }}
        .stTabs [data-baseweb="tab"] {{
            border-radius: 8px 8px 0 0;
            padding: 8px 20px;
            font-weight: 500;
        }}
        .stTabs [aria-selected="true"] {{
            background-color: {CREAM};
            border-bottom: 3px solid {ORANGE};
        }}

        /* ─── Metrics ─────────────────────────────────────────── */
        [data-testid="stMetricValue"] {{
            font-size: 2rem;
            font-weight: 700;
            color: {MAROON};
        }}
        [data-testid="stMetricLabel"] {{
            font-weight: 600;
            color: {TEXT_DARK};
        }}

        /* ─── Expanders ───────────────────────────────────────── */
        .streamlit-expanderHeader {{
            font-weight: 600;
            color: {MAROON};
        }}

        /* ─── Code blocks ─────────────────────────────────────── */
        .stCodeBlock {{
            border: 1px solid {CREAM_BORDER};
            border-radius: 8px;
        }}

        /* ─── Cards ───────────────────────────────────────────── */
        .factspan-card {{
            background: {CREAM};
            border: 1px solid {CREAM_BORDER};
            border-radius: 12px;
            padding: 1.2rem 1.5rem;
            margin-bottom: 1rem;
            box-shadow: 0 2px 8px rgba(0,0,0,0.04);
        }}
        .factspan-card h3 {{
            color: {MAROON};
            margin: 0 0 0.5rem 0;
            font-size: 1.1rem;
        }}
        .factspan-card p {{
            color: {TEXT_DARK};
            margin: 0;
            font-size: 0.95rem;
        }}

        /* ─── Status badges ───────────────────────────────────── */
        .badge {{
            display: inline-block;
            padding: 4px 12px;
            border-radius: 20px;
            font-size: 0.8rem;
            font-weight: 600;
        }}
        .badge-success {{ background: {SUCCESS}; color: white; }}
        .badge-warning {{ background: {WARNING}; color: {TEXT_DARK}; }}
        .badge-danger {{ background: {DANGER}; color: white; }}
        .badge-info {{ background: {INFO}; color: white; }}

        /* ─── Header bar ──────────────────────────────────────── */
        .factspan-header {{
            background: linear-gradient(135deg, {MAROON_DARK} 0%, {MAROON} 60%, {ORANGE} 100%);
            color: white;
            padding: 1.5rem 2rem;
            border-radius: 12px;
            margin-bottom: 1.5rem;
            box-shadow: 0 4px 16px rgba(158, 60, 80, 0.3);
        }}
        .factspan-header h1 {{
            margin: 0;
            font-size: 1.8rem;
            font-weight: 700;
        }}
        .factspan-header p {{
            margin: 0.3rem 0 0 0;
            opacity: 0.9;
            font-size: 1rem;
        }}

        /* ─── Progress bar ────────────────────────────────────── */
        .stProgress > div > div > div {{
            background: linear-gradient(90deg, {MAROON} 0%, {ORANGE} 100%);
        }}
    </style>
    """, unsafe_allow_html=True)


def branded_header(title, subtitle=None):
    """Render a branded header bar."""
    sub = f"<p>{subtitle}</p>" if subtitle else ""
    st.markdown(f"""
    <div class="factspan-header">
        <h1>🤖 {title}</h1>
        {sub}
    </div>
    """, unsafe_allow_html=True)


def branded_card(title, content, icon="📋"):
    """Render a Factspan-styled card."""
    st.markdown(f"""
    <div class="factspan-card">
        <h3>{icon} {title}</h3>
        <p>{content}</p>
    </div>
    """, unsafe_allow_html=True)


def status_badge(text, status="info"):
    """Render a status badge. status: success, warning, danger, info."""
    return f'<span class="badge badge-{status}">{text}</span>'


def branded_metric(label, value, delta=None, delta_color="normal"):
    """Wrapper for st.metric with consistent styling."""
    st.metric(label=label, value=value, delta=delta, delta_color=delta_color)


def page_config(title, icon="🤖"):
    """Set consistent page config across all pages."""
    st.set_page_config(
        page_title=f"SQL Migrator | {title}",
        page_icon=icon,
        layout="wide",
        initial_sidebar_state="expanded"
    )


def sidebar_branding():
    """Add branding to the sidebar."""
    with st.sidebar:
        st.markdown(f"""
        <div style="text-align: center; padding: 1rem 0 1.5rem 0;">
            <div style="font-size: 2rem;">🤖</div>
            <div style="font-size: 1.1rem; font-weight: 700; margin-top: 0.3rem;">
                SQL Migrator
            </div>
            <div style="font-size: 0.75rem; opacity: 0.7; margin-top: 0.2rem;">
                Powered by Factspan
            </div>
        </div>
        <hr style="border-color: rgba(255,255,255,0.2); margin: 0 0 1rem 0;">
        """, unsafe_allow_html=True)
