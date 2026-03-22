"""
Page 5: Batch Dashboard
Track migration progress across all uploaded SQL queries.
"""
import streamlit as st
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.branding import inject_branding, branded_header, page_config, sidebar_branding, MAROON, ORANGE, CREAM, CREAM_BORDER, TEXT_DARK, SUCCESS, WARNING, DANGER
from utils.state import init_state
import pandas as pd

page_config("Batch Dashboard", "📊")
init_state()
inject_branding()
sidebar_branding()

branded_header("Batch Dashboard", "Track migration progress across all queries")

# ─── Gather Data ──────────────────────────────────────────────────
batch_status = st.session_state.get("batch_status", {})
uploaded = st.session_state.get("uploaded_sqls", {})
discovery_results = st.session_state.get("discovery_results", {})
conversion_results = st.session_state.get("conversion_results", {})
test_results = st.session_state.get("test_results", {})

if not uploaded:
    st.info("📤 No files uploaded yet. Start by uploading SQL files on the **Upload & Configure** page.")
    st.stop()

# ─── Summary Metrics ─────────────────────────────────────────────
total = len(uploaded)
discovered = len(discovery_results)
converted = len(conversion_results)
tested = len(test_results)
passed = sum(1 for t in test_results.values() if t.get("comparison", {}).get("match", False))

c1, c2, c3, c4, c5 = st.columns(5)
with c1:
    st.metric("Total", total)
with c2:
    st.metric("Discovered", discovered)
with c3:
    st.metric("Converted", converted)
with c4:
    st.metric("Tested", tested)
with c5:
    st.metric("Passed ✅", passed)

# ─── Progress Bar ─────────────────────────────────────────────────
progress = converted / total if total > 0 else 0
st.progress(progress)
st.markdown(f"**Overall Progress: {progress*100:.0f}%** ({converted} of {total} queries converted)")

# ─── Status Breakdown ────────────────────────────────────────────
st.markdown("---")
st.markdown("### 📋 Status Breakdown")

# Categorize
status_counts = {}
for fname, status in batch_status.items():
    status_counts[status] = status_counts.get(status, 0) + 1

if status_counts:
    status_df = pd.DataFrame([
        {"Status": k, "Count": v, "% of Total": f"{v/total*100:.1f}%"}
        for k, v in status_counts.items()
    ])
    st.dataframe(status_df, use_container_width=True, hide_index=True)

# ─── Query Table ──────────────────────────────────────────────────
st.markdown("---")
st.markdown("### 📄 All Queries")

rows = []
for fname in uploaded.keys():
    sql = uploaded[fname]
    status = batch_status.get(fname, "⏳ Pending")
    lines = len(sql.strip().splitlines())
    disc = discovery_results.get(fname, {})
    conv = conversion_results.get(fname, {})
    test = test_results.get(fname, {})

    accuracy = conv.get("accuracy_report", {}).get("overall", "—")
    complexity = disc.get("complexity", {}).get("level", "—")
    test_status = "—"
    if test:
        test_status = "✅ Pass" if test.get("comparison", {}).get("match", False) else "❌ Fail"

    rows.append({
        "File": fname,
        "Lines": lines,
        "Complexity": complexity,
        "Status": status,
        "Accuracy": f"{accuracy}%" if isinstance(accuracy, (int, float)) else accuracy,
        "Tests": test_status
    })

df = pd.DataFrame(rows)
st.dataframe(df, use_container_width=True, hide_index=True)

# ─── Top Blockers ────────────────────────────────────────────────
st.markdown("---")
st.markdown("### 🚧 Top Blockers")

unmapped_tracker = {}
for fname, disc in discovery_results.items():
    coverage = disc.get("coverage", {})
    for col in coverage.get("unmapped_columns", []):
        if col not in unmapped_tracker:
            unmapped_tracker[col] = []
        unmapped_tracker[col].append(fname)

if unmapped_tracker:
    sorted_blockers = sorted(unmapped_tracker.items(), key=lambda x: -len(x[1]))[:10]
    blocker_rows = [
        {"Unmapped Column": col, "Affects Queries": len(files), "Files": ", ".join(files[:3]) + ("..." if len(files) > 3 else "")}
        for col, files in sorted_blockers
    ]
    st.dataframe(pd.DataFrame(blocker_rows), use_container_width=True, hide_index=True)
    st.caption("💡 Fixing the top blocker will improve accuracy across the most queries.")
else:
    st.success("No blockers found — all discovered columns are mapped!")

# ─── Export ───────────────────────────────────────────────────────
st.markdown("---")
if conversion_results:
    export_text = ""
    for fname, conv in conversion_results.items():
        export_text += f"-- ═══════════════════════════════════════\n"
        export_text += f"-- File: {fname}\n"
        export_text += f"-- Accuracy: {conv.get('accuracy_report', {}).get('overall', '?')}%\n"
        export_text += f"-- ═══════════════════════════════════════\n\n"
        export_text += conv.get("converted_sql", "") + "\n\n"

    st.download_button(
        "📥 Export All Converted SQLs",
        export_text,
        file_name="all_converted_sqls.sql",
        mime="text/plain",
        use_container_width=True
    )
