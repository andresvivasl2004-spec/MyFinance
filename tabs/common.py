"""
common.py — Loading, caching and the context every tab shares.
"""

from dataclasses import dataclass
from pathlib import Path

import streamlit as st

import finance.forecast as fc
import finance.subscriptions as subs_mod
from finance.exclusions import suspect_months
from finance.storage import GLOBAL_FILE, load_from_global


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
def file_stamp(path):
    """(mtime_ns, size) for a file — a cheap, exact 'has this changed?' token."""
    try:
        s = Path(path).stat()
        return (s.st_mtime_ns, s.st_size)
    except OSError:
        return None


@st.cache_data(show_spinner=False)
def cached_forecast(_filtered_data, data_key, horizon, keep_investing, cash, excl):
    return fc.summarise(_filtered_data, cash, months=horizon,
                        keep_investing=keep_investing, exclude=excl)


@st.cache_data(show_spinner=False)
def cached_subscriptions(_filtered_data, data_key):
    return subs_mod.detect_all(_filtered_data)


@st.cache_data(show_spinner=False)
def cached_suspect_months(_filtered_data, data_key):
    return suspect_months(_filtered_data)


@dataclass(frozen=True)
class Context:
    """What the sidebar has selected, handed to every tab's render()."""

    all_rows: list              # every account, whatever is ticked
    rows: list                  # the ticked accounts
    sources: list               # every account's name
    months: list                # months with data in the ticked accounts
    start_month: str | None
    end_month: str | None
    data_key: tuple             # stand-ins for the data in cache keys, see above
    class_key: tuple | None
    values_key: tuple | None
    d: dict | None              # process() over rows and period, None without data
