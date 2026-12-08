"""Cached wrappers and cache-key helpers shared by every page."""

import io
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

import finance.compare as cmp_mod
import finance.forecast as fc
import finance.subscriptions as subs_mod
from finance.anomaly import detect, plot_anomaly_overview
from finance.exclusions import suspect_months
from finance.processor import (process, compute_net_worth_timeline,
                               compute_allocation_timeline, _detect_investment_fund)
from finance.storage import load_from_global, GLOBAL_FILE
from finance.valuation import latest_snapshot, value_timeline
# The Net Worth, Allocation-over-time and six spending panels are interactive
# Vega-Lite charts now, not matplotlib PNGs — see interactive.py. charts.py still
# holds the matplotlib versions of all of them (analysis.ipynb uses those, and
# they remain the right tool for a static export); the app just no longer does.
# Only the two investment donuts are still server-rendered images.
from finance.interactive import (
    net_worth_chart, allocation_chart, spending_specs, investment_donut_specs,
    value_vs_contributions_chart, fund_value_donut, asset_class_value_donut,
    ALL_PANELS,
)


# ── Cached wrappers ──────────────────────────────────────────────────────────
# Streamlit re-runs this whole script on every click (every "Confirm & next"
# while categorising, every widget change). Without caching, each of those
# clicks was silently re-reading the whole Excel file AND regenerating every
# chart on the Analysis/Anomaly tabs behind the scenes — even though those
# tabs aren't visible while you're on "Add New Month". These wrappers make a
# repeat call with the same inputs return instantly instead of redoing the
# work, so data entry stops paying for analysis it isn't looking at.

@st.cache_data(show_spinner=False)
def _load_all_data(mtime: float):
    return load_from_global()

def get_all_data():
    """load_from_global(), cached until gastos_global.xlsx actually changes on disk."""
    p = Path(GLOBAL_FILE)
    if not p.exists():
        return None
    return _load_all_data(p.stat().st_mtime)

# ── Cache keys: why the data itself never goes into one ──────────────────────
# Every st.cache_data lookup has to HASH its arguments to build the cache key
# before it can tell you "yes, I already have this". `filtered_data` is a list
# of 1,000+ (datetime, float, str, str, str) tuples, and hashing one costs
# ~21ms. That happened at ~13 call sites on every single rerun — because every
# tab's body runs on every rerun, visible or not. Profiled across all threads:
# roughly a SECOND per click spent hashing arguments, against ~7ms of actual
# work. The cache had become far more expensive than everything it avoided:
# process() takes 3.4ms but cost 21ms to look up, and detect() takes 0.1ms but
# cost 9.5ms to look up — a 95x net loss on that one.
#
# So two changes. First, anything that cheap isn't cached at all any more; it's
# just computed (see D_MAIN below — computed once per rerun and shared by the
# three tabs that used to each ask the cache for it). Only the chart PNGs, at
# 300-2000ms apiece, are actually worth caching.
#
# Second, those remaining caches never hash the data. Streamlit skips hashing
# any argument whose name starts with an underscore, so the rows go in as
# `_filtered_data` and a tiny `data_key` tuple carries their identity instead.
# `filtered_data` is fully determined by the contents of gastos_global.xlsx
# plus which accounts are ticked, so (file mtime, file size, row count,
# selected accounts) identifies it exactly — and hashes in microseconds rather
# than milliseconds, no matter how many years of transactions pile up. That's
# the same assumption _load_all_data() above already relies on for the file,
# made stricter here by also including size and row count.
def _file_stamp(path):
    """(mtime_ns, size) for a file — a cheap, exact 'has this changed?' token."""
    try:
        s = Path(path).stat()
        return (s.st_mtime_ns, s.st_size)
    except OSError:
        return None

# Charts: cache the RENDERED PNG BYTES, not the matplotlib Figure object.
# Caching the Figure (via cache_resource, the previous approach here) only
# skips re-drawing it — st.pyplot() still has to rasterise that Figure to an
# image on every single call to display it, and for the ~22x30in 6-panel
# spending chart that rasterisation alone measured ~5-6 SECONDS, on every
# rerun, regardless of whether the Figure came from cache. Since every tab's
# code runs on every Streamlit rerun (even ones you're not looking at — e.g.
# clicking "view" in Calendar), this was the single biggest source of the
# whole app feeling slow. Caching the finished PNG bytes with cache_data
# instead means that rasterisation happens once per unique data/period, and
# every subsequent rerun just displays the cached image — no Figure object,
# no re-draw. These are the only things left in the app worth caching, and
# they're keyed on the cheap DATA_KEY/CLASS_KEY tokens described above rather
# than on the data itself.
def _fig_to_png(fig) -> bytes:
    # No bbox_inches="tight" here on purpose: every chart function already sets
    # its own manual GridSpec margins and/or calls plt.tight_layout(), so the
    # "tight" bbox is a second, redundant full-figure layout pass — measured at
    # ~250ms extra per chart (e.g. 1512ms -> 1266ms on the 6-panel spending
    # chart alone), paid on every cache miss. Dropping it just adds a few
    # pixels of uniform dark-background margin around each figure (checked
    # side-by-side across every chart type: no cropped labels, no collisions),
    # which is invisible against the app's dark panels.
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=fig.get_facecolor())
    plt.close(fig)
    return buf.getvalue()


@st.cache_data(show_spinner=False)
def _cached_anomaly_png(_filtered_data, data_key, start_month, end_month, iqr_multiplier):
    d = process(_filtered_data, start_month=start_month, end_month=end_month)
    anomalies = detect(d, iqr_multiplier=iqr_multiplier)
    return _fig_to_png(plot_anomaly_overview(d, anomalies))


# The two "over time" charts are Vega-Lite specs rather than PNGs — see
# interactive.py. What gets cached is the finished spec dict: building one costs
# ~115ms (almost entirely Altair validating itself against the Vega-Lite schema),
# and these tabs re-render on every rerun, so rebuilding each time would hand
# back the cost we just removed elsewhere. Cached, a rerun costs nothing and the
# browser does the drawing.
#
# Still NOT keyed on start_month/end_month — see compute_net_worth_timeline()'s
# docstring. These always cover the full history for whichever accounts are
# selected, so the sidebar's Period filter doesn't apply to them.
# The six spending panels, as Vega-Lite specs. This replaces the single 22x30in
# matplotlib PNG that used to cost ~1.2s to draw and 221KB to ship; the six specs
# together are ~77KB of JSON and the browser draws them. Cached as one entry
# because they always change together.
# The five panels with no controls of their own.
_OTHER_PANELS = tuple(k for k in ALL_PANELS if k != "by_category")


@st.cache_data(show_spinner=False)
def _cached_spending_specs(_filtered_data, data_key, start_month, end_month, excl):
    # exclude_months goes into process() as well as into the chart builders.
    # process() drops those months from all_months_str, and every total and
    # per-category average is derived from that list — so one argument makes the
    # category totals, the income-vs-spending panel and the summary table agree
    # with the charts instead of quietly disagreeing with them.
    return spending_specs(process(_filtered_data, start_month=start_month,
                                  end_month=end_month, exclude_months=set(excl)),
                          keys=_OTHER_PANELS, exclude=excl)


# The by-category panel is cached on its own because it has a window control.
# Building all six specs costs ~420ms and five of them do not depend on the
# window, so sharing one cache entry would make every move of the slider pay
# for five charts that did not change; alone, this one is ~100ms and each
# window setting is cached after its first use.
@st.cache_data(show_spinner=False)
def _cached_by_category_spec(_filtered_data, data_key, start_month, end_month,
                             months, excl):
    d = process(_filtered_data, start_month=start_month, end_month=end_month,
                exclude_months=set(excl))
    return spending_specs(d, keys=("by_category",), by_category_months=months,
                          exclude=excl)["by_category"]


@st.cache_data(show_spinner=False)
def _cached_comparison(_filtered_data, data_key, n, excl):
    return cmp_mod.compare(_filtered_data, n=n, exclude=excl)


@st.cache_data(show_spinner=False)
def _cached_suspect_months(_filtered_data, data_key):
    return suspect_months(_filtered_data)


@st.cache_data(show_spinner=False)
def _cached_excluded_process(_filtered_data, data_key, start_month, end_month, excl):
    return process(_filtered_data, start_month=start_month, end_month=end_month,
                   exclude_months=set(excl))


@st.cache_data(show_spinner=False)
def _cached_subscriptions(_filtered_data, data_key):
    return subs_mod.detect_all(_filtered_data)


@st.cache_data(show_spinner=False)
def _cached_forecast(_filtered_data, data_key, horizon, keep_investing, cash, excl):
    return fc.summarise(_filtered_data, cash, months=horizon,
                        keep_investing=keep_investing, exclude=excl)


# The three allocation donuts. class_key is in the key because the asset-class
# split is built from the per-fund overrides — without it, reclassifying a fund
# would leave that donut showing the old split (the exact bug the PNG version
# had before its key was fixed).
@st.cache_data(show_spinner=False)
def _cached_donut_specs(_filtered_data, data_key, class_key, start_month, end_month):
    return investment_donut_specs(process(_filtered_data,
                                          start_month=start_month, end_month=end_month))


# values_key is the mtime+size of fund_values.json, and it is recomputed INSIDE
# the fragment rather than at the top of the script: saving a snapshot triggers a
# fragment-scoped rerun, which never re-reads a module-level key, so a key taken
# at script level would leave this chart showing the state before your save.
@st.cache_data(show_spinner=False)
def _cached_asset_class_value_spec(_filtered_data, data_key, class_key, values_key,
                                   start_month, end_month):
    d = process(_filtered_data, start_month=start_month, end_month=end_month)
    fund_to_class = dict(zip(d["fund_names"], d["fund_asset_classes"]))
    chart = asset_class_value_donut(latest_snapshot()[1], fund_to_class,
                                    contributed=d["fund_totals"])
    return chart.to_dict() if chart is not None else None


# Takes the contributions alongside the valuation so each wedge can report how
# it has moved against what was paid into it.
@st.cache_data(show_spinner=False)
def _cached_value_donut_spec(_filtered_data, data_key, values_key,
                             start_month, end_month):
    d = process(_filtered_data, start_month=start_month, end_month=end_month)
    chart = fund_value_donut(latest_snapshot()[1], contributed=d["fund_totals"])
    return chart.to_dict() if chart is not None else None


@st.cache_data(show_spinner=False)
def _cached_value_timeline_spec(_filtered_data, data_key, values_key):
    chart = value_vs_contributions_chart(
        value_timeline(_filtered_data, _detect_investment_fund))
    return chart.to_dict() if chart is not None else None


@st.cache_data(show_spinner=False)
def _cached_networth_spec(_filtered_data, data_key):
    chart = net_worth_chart(compute_net_worth_timeline(_filtered_data))
    return chart.to_dict() if chart is not None else None


# Same reasoning as the net worth timeline above — an "over time" trend
# chart needs the complete history to mean anything, so this also ignores
# start_month/end_month and only respects which accounts are selected.
@st.cache_data(show_spinner=False)
def _cached_allocation_spec(_filtered_data, data_key, class_key, as_share):
    chart = allocation_chart(compute_allocation_timeline(_filtered_data), as_share=as_share)
    return chart.to_dict() if chart is not None else None


@st.cache_data(show_spinner=False)
def _cached_global_summary(_all_data, data_key):
    """Same output as storage.global_summary(), built from the data
    get_all_data() already loaded instead of re-reading gastos_global.xlsx
    from disk. The Categories tab renders on every single rerun regardless
    of which tab is visible, and global_summary() was a fresh, uncached
    pd.read_excel() + groupby every time — measured at ~80ms per call, paid
    on every click anywhere in the app, forever, for data already sitting in
    memory a few lines above."""
    if not _all_data:
        return pd.DataFrame()
    df = pd.DataFrame(_all_data, columns=["Date", "Amount", "Description", "Category", "Source"])
    df["Month"] = df["Date"].apply(lambda d: d.strftime("%Y-%m"))
    return (
        df.groupby(["Source", "Month"])
          .agg(Transactions=("Amount", "count"), Total=("Amount", "sum"))
          .reset_index()
    )
