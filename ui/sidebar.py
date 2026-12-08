"""Sidebar (accounts and period pickers) and the shared per-run context it produces."""

from pathlib import Path

import streamlit as st

from finance.storage import GLOBAL_FILE
from finance.processor import process
from finance.investments import CLASSIFICATION_FILE
from finance.valuation import VALUES_FILE
from ui.cache import get_all_data, _file_stamp
from ui.context import AppContext


def render() -> AppContext:
    months_avail = []
    with st.sidebar:
        st.markdown("## 💰 Finance")
        st.markdown("---")

        try:
            all_data_raw = get_all_data()
        except Exception:
            all_data_raw = None

        SELECTED_SOURCES = None

        if all_data_raw:
            sources_avail = sorted({r[4] for r in all_data_raw})
            st.markdown('<div class="section-title">Accounts</div>', unsafe_allow_html=True)
            if len(sources_avail) > 1:
                sel = st.multiselect("Show accounts", options=sources_avail, default=sources_avail)
                SELECTED_SOURCES = sel if sel else sources_avail
            else:
                SELECTED_SOURCES = sources_avail
                st.caption(f"Account: {sources_avail[0]}")

            filtered_data = [r for r in all_data_raw if r[4] in SELECTED_SOURCES] if SELECTED_SOURCES else all_data_raw
            months_avail  = sorted({r[0].strftime("%Y-%m") for r in filtered_data})

            st.markdown('<div class="section-title">Period</div>', unsafe_allow_html=True)
            start_sel = st.selectbox("From", ["All"] + months_avail, index=0)
            end_sel   = st.selectbox("To",   ["All"] + months_avail, index=len(months_avail))
            START_MONTH = None if start_sel == "All" else start_sel
            END_MONTH   = None if end_sel   == "All" else end_sel
        else:
            START_MONTH = END_MONTH = None
            filtered_data = []
            st.caption("No data yet — import a file first.")

        st.markdown("---")
        if filtered_data:
            st.caption(f"Data up to {max(r[0] for r in filtered_data):%d %b %Y}")
        st.caption(f"Data saved in `{Path(GLOBAL_FILE).name}`")


    # The cheap stand-ins for the real data in every cache key below — see the
    # "Cache keys" note at the top. DATA_KEY identifies `filtered_data` exactly
    # (same file + same accounts ticked = same rows) without touching the rows
    # themselves; CLASS_KEY identifies the fund classification overrides, so the
    # two charts that depend on them refresh the moment you save a change.
    DATA_KEY   = (_file_stamp(GLOBAL_FILE), tuple(SELECTED_SOURCES or ()), len(filtered_data))
    CLASS_KEY  = _file_stamp(CLASSIFICATION_FILE)
    VALUES_KEY = _file_stamp(VALUES_FILE)

    # process() is ~3.4ms, and the Expense Analysis, Investments and Anomalies
    # tabs all used to ask the cache for the exact same result on every rerun —
    # at ~21ms per lookup. Computing it once here and sharing it is both simpler
    # and about six times faster than caching it was.
    D_MAIN = (process(filtered_data, start_month=START_MONTH, end_month=END_MONTH)
              if filtered_data else None)

    return AppContext(
        all_data_raw=all_data_raw, filtered_data=filtered_data,
        months_avail=months_avail, selected_sources=SELECTED_SOURCES,
        start_month=START_MONTH, end_month=END_MONTH,
        data_key=DATA_KEY, class_key=CLASS_KEY, values_key=VALUES_KEY,
        d_main=D_MAIN,
    )
