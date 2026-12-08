"""
app.py — Streamlit personal finance dashboard.
Run with:  streamlit run app.py

This file only wires the app together: page setup, session state, the
sidebar and the tab bar. Each tab lives in its own module under ui/pages/,
the cached wrappers in ui/cache.py and the CSS in ui/styles.py.
"""

import sys
from pathlib import Path

import streamlit as st

st.set_page_config(page_title="Finance", page_icon="💰",
                   layout="wide", initial_sidebar_state="expanded")

sys.path.insert(0, str(Path(__file__).parent))

from finance.style import apply_dark_theme
from ui import sidebar, styles
from ui.pages import (analysis, anomalies, calendar_view, categories,
                      fix_categories, import_month, investments, networth)

apply_dark_theme()
styles.inject()


# ── Session state ──────────────────────────────────────────────────────────────
for k, v in {
    "stage": "upload",
    "raw_rows": [], "cat_index": 0,
    "categorized": [], "pending": [],
    "known_snapshot": {},
    "source": "",
    "parse_result": None,
    "override_date": None, "override_amount": None,
    "override_desc": None, "override_desc2": None,
    "auto_count": 0,
    "confirm_batches": [],
}.items():
    if k not in st.session_state:
        st.session_state[k] = v


# ── Sidebar ────────────────────────────────────────────────────────────────────
# Also works out everything the tabs share (filtered rows, period, cache keys,
# the processed stats) once per run — see ui/sidebar.py and ui/cache.py.
ctx = sidebar.render()


# ── Tabs ───────────────────────────────────────────────────────────────────────
(tab_new, tab_analysis, tab_investments, tab_networth, tab_calendar,
 tab_anomaly, tab_edit, tab_settings) = st.tabs([
    "📥  Add New Month", "📊  Expense Analysis", "💰  Investments", "📈  Net Worth",
    "📅  Calendar", "🔍  Anomalies", "✏️  Fix Categories", "⚙️  Categories",
])


# Streamlit runs every tab's code on every rerun, visible or not, so each
# page's render() keeps its own early-outs while an import is in progress.
with tab_new:
    import_month.render(ctx)
with tab_analysis:
    analysis.render(ctx)
with tab_investments:
    investments.render(ctx)
with tab_networth:
    networth.render(ctx)
with tab_calendar:
    calendar_view.render(ctx)
with tab_anomaly:
    anomalies.render(ctx)
with tab_edit:
    fix_categories.render(ctx)
with tab_settings:
    categories.render(ctx)
