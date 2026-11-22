"""
app.py — Streamlit personal finance dashboard.
Run with:  streamlit run app.py

This file sets up the page, the sidebar and the tabs. Each tab lives in its own
file in tabs/ and is drawn by its render(ctx).
"""

import sys
from pathlib import Path

import streamlit as st

st.set_page_config(page_title="Finance", page_icon="💰",
                   layout="wide", initial_sidebar_state="expanded")

sys.path.insert(0, str(Path(__file__).parent))

from finance import demo, paths
from finance.investments import CLASSIFICATION_FILE
from finance.processor import process
from finance.storage import GLOBAL_FILE
from finance.style import apply_dark_theme
from finance.valuation import VALUES_FILE
from tabs import (add_month, analysis, anomalies, calendar, categories, fix_categories,
                  home, investments, net_worth, theme)
from tabs.common import Context, file_stamp, get_all_data

TABS = [
    ("🏠  Home", home),
    ("📥  Add New Month", add_month),
    ("📊  Expense Analysis", analysis),
    ("💰  Investments", investments),
    ("📈  Net Worth", net_worth),
    ("📅  Calendar", calendar),
    ("🔍  Anomalies", anomalies),
    ("✏️  Fix Categories", fix_categories),
    ("⚙️  Categories", categories),
]

apply_dark_theme()
theme.apply()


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


def sidebar() -> Context:
    """Draw the sidebar and return what it selects."""
    with st.sidebar:
        st.markdown("## 💰 Finance")
        if paths.IS_DEMO:
            st.info("**Demo.** Everything here is made up, and is gone when you stop the app.")
            st.download_button("Get a sample bank file", demo.sample_export(),
                               file_name=demo.SAMPLE_NAME, mime="text/csv", width="stretch",
                               help="Save it, then add it in Add New Month to try the import.")
        st.markdown("---")

        try:
            all_rows = get_all_data() or []
        except Exception:
            all_rows = []

        sources = sorted({r[4] for r in all_rows})
        selected, rows, months, start, end = [], [], [], None, None

        if all_rows:
            st.markdown('<div class="section-title">Accounts</div>', unsafe_allow_html=True)
            if len(sources) > 1:
                selected = st.multiselect("Show accounts", options=sources,
                                          default=sources) or sources
            else:
                selected = sources
                st.caption(f"Account: {sources[0]}")

            rows = [r for r in all_rows if r[4] in selected]
            months = sorted({r[0].strftime("%Y-%m") for r in rows})

            st.markdown('<div class="section-title">Period</div>', unsafe_allow_html=True)
            start = st.selectbox("From", ["All"] + months, index=0)
            end = st.selectbox("To", ["All"] + months, index=len(months))
            start = None if start == "All" else start
            end = None if end == "All" else end
        else:
            st.caption("No data yet — import a file first.")

        st.markdown("---")
        if rows:
            st.caption(f"Data up to {max(r[0] for r in rows):%d %b %Y}")
        st.caption(f"Data saved in `{Path(GLOBAL_FILE).name}`")

    # The cheap stand-ins for the real data in every cache key — see the "Cache
    # keys" note in tabs/common.py. data_key identifies `rows` exactly (same file
    # + same accounts ticked = same rows) without touching the rows themselves;
    # class_key and values_key identify the fund classifications and valuations,
    # so the charts that depend on them refresh the moment you save a change.
    return Context(
        all_rows=all_rows, rows=rows, sources=sources, months=months,
        start_month=start, end_month=end,
        data_key=(file_stamp(GLOBAL_FILE), tuple(selected), len(rows)),
        class_key=file_stamp(CLASSIFICATION_FILE), values_key=file_stamp(VALUES_FILE),
        # process() is ~3.4ms, so it is computed once here and shared by the tabs
        # that need it: looking it up in the cache would take longer.
        d=process(rows, start_month=start, end_month=end) if rows else None,
    )


ctx = sidebar()
for tab, (_, module) in zip(st.tabs([label for label, _ in TABS]), TABS):
    with tab:
        module.render(ctx)
