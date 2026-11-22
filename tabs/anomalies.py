"""
anomalies.py — Unusual months and possible duplicates.
"""

import io

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st

from finance.anomaly import adjusted_process, detect, plot_anomaly_overview
from finance.duplicates import dismiss, load_dismissed, undismiss
from finance.processor import process
from finance.storage import find_duplicate_groups, group_key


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


# Same reasoning as the Calendar fragment above. Dragging the sensitivity
# slider, or dismissing a duplicate, used to re-run all seven tabs for a
# change that only affects this one section — so the slider felt like it was
# fighting you. Scoped to a fragment, a drag re-renders only the anomaly
# panel: 1280ms -> 222ms per step, measured in a real browser by waiting for
# the server-computed fence values to actually change on screen. (st.rerun()
# inside a fragment defaults to fragment scope, which is exactly right for the
# dismiss/re-flag buttons: nothing outside this section cares about them.)
@st.fragment
def _anomaly_section(filtered_data, D_MAIN, DATA_KEY, START_MONTH, END_MONTH):
    dismissed_keys = load_dismissed()
    dup_groups = find_duplicate_groups(filtered_data, dismissed=dismissed_keys)
    st.markdown('<div class="section-title">🔁 Possible duplicate transactions</div>', unsafe_allow_html=True)
    if not dup_groups:
        st.caption("None found — every transaction has a unique date + amount + description + account combination.")
    else:
        st.caption(
            f"{len(dup_groups)} group(s) with the exact same date, amount, description and account. "
            "Some may be genuine repeats (e.g. two identical bus fares the same day) — click "
            "**Not a duplicate** on the ones you recognise so they stop being flagged."
        )
        with st.expander(f"Show {len(dup_groups)} group(s)", expanded=False):
            for group in dup_groups:
                dt0, amount0, desc0, cat0, source0 = group[0]
                key = group_key(group[0])
                gc1, gc2 = st.columns([5, 1.3])
                with gc1:
                    st.markdown(
                        f"**{dt0.strftime('%Y-%m-%d')} · €{amount0:,.2f} · {source0}** — "
                        f"{desc0}  ·  appears **{len(group)}×**"
                    )
                with gc2:
                    if st.button("✓ Not a duplicate", key=f"dismiss_{key}", width="stretch"):
                        dismiss(key)
                        st.rerun()
                rows_g = [{"Category": c} for _, _, _, c, _ in group]
                st.dataframe(pd.DataFrame(rows_g), hide_index=True, width="stretch")

    if dismissed_keys:
        with st.expander(f"✓ {len(dismissed_keys)} group(s) marked as not duplicates", expanded=False):
            for key in sorted(dismissed_keys, key=lambda k: k[0], reverse=True):
                date_s, amount_s, desc_s, source_s = key
                dc1, dc2 = st.columns([5, 1.3])
                with dc1:
                    st.markdown(f"{date_s} · €{amount_s:,.2f} · {source_s} — {desc_s}")
                with dc2:
                    if st.button("↺ Re-flag", key=f"undismiss_{key}", width="stretch"):
                        undismiss(key)
                        st.rerun()

    st.markdown("")
    d_an = D_MAIN
    if not d_an["all_months_str"]:
        st.warning("No transactions in the selected period.")
    else:
        st.markdown('<div class="section-title">IQR anomaly detection</div>', unsafe_allow_html=True)
        with st.expander("ℹ️  How does this work?", expanded=False):
            st.markdown("""
**What is IQR?**
The interquartile range (IQR) is the distance between Q1 (25th percentile) and Q3 (75th percentile)
of your monthly spending. It measures typical spread without being skewed by outliers.

**How are anomalies detected?**
A month is flagged if its spending falls outside the fences:
- **Upper fence** = Q3 + k × IQR → unusually high spending
- **Lower fence** = Q1 − k × IQR → unusually low spending (e.g. incomplete data)

**Sensitivity slider:**
- **k = 1.5** (default) — flags moderately unusual months
- **k = 3.0** — only extreme outliers

**Why does it matter?**
Holiday trips, annual bills, and one-off repairs skew your monthly average upward.
Excluding them gives a cleaner picture of your real day-to-day budget.
            """)

        IQR_K = st.slider("Sensitivity (k)", 1.0, 3.0, 1.5, 0.1,
                          help="Lower = more months flagged. Higher = only extreme outliers.")

        anomalies = detect(d_an, iqr_multiplier=IQR_K)
        high, low = anomalies["high"], anomalies["low"]

        n_normal  = len(anomalies["normal_months"])
        total_exc = sum(e for _, _, e in high)
        redistrib = total_exc / n_normal if n_normal else 0
        avg_clean = float(np.mean([d_an["monthly_totals_all"].get(m, 0)
                                   for m in anomalies["normal_months"]])) if anomalies["normal_months"] else 0

        a1, a2, a3, a4 = st.columns(4)
        with a1:
            st.markdown(f'<div class="fin-card"><h4>Normal range</h4><div class="val neutral" style="font-size:1.1rem">€{anomalies["fence_low"]:,.0f} – €{anomalies["fence_high"]:,.0f}</div></div>', unsafe_allow_html=True)
        with a2:
            st.markdown(f'<div class="fin-card"><h4>High-spend months</h4><div class="val negative">{len(high)}</div></div>', unsafe_allow_html=True)
        with a3:
            st.markdown(f'<div class="fin-card"><h4>Low-spend months</h4><div class="val">{len(low)}</div></div>', unsafe_allow_html=True)
        with a4:
            st.markdown(f'<div class="fin-card"><h4>Adjusted avg/month</h4><div class="val positive">€{avg_clean + redistrib:,.0f}</div></div>', unsafe_allow_html=True)

        st.image(
            _cached_anomaly_png(filtered_data, DATA_KEY, START_MONTH, END_MONTH, IQR_K),
            width="stretch",
        )

        if high:
            st.markdown('<div class="section-title">High-spend months — detail</div>', unsafe_allow_html=True)
            for month, total, excess in high:
                with st.expander(f"📅 {month}  ·  €{total:,.2f}  (+€{excess:,.0f} above fence)"):
                    cats_m = d_an["monthly_by_cat"][month]
                    rows_m = [{"Category": c, "Amount (€)": v}
                              for c, v in sorted(cats_m.items(), key=lambda x: -x[1]) if v > 0]
                    st.dataframe(pd.DataFrame(rows_m).style.format({"Amount (€)": "€{:,.2f}"}),
                                 hide_index=True, width="stretch")

        if low:
            st.markdown('<div class="section-title">Low-spend months</div>', unsafe_allow_html=True)
            for month, total, deficit in low:
                st.markdown(f'<div class="fin-card"><h4>{month}</h4><div class="val">€{total:,.2f} <span style="color:#8b949e;font-size:.85rem">(€{deficit:,.0f} below fence)</span></div></div>', unsafe_allow_html=True)

        if not high and not low:
            st.success("✅ No anomalous months at this sensitivity level.")

        if high or low:
            st.markdown('<div class="section-title">Analysis excluding anomalous months</div>', unsafe_allow_html=True)
            d_clean = adjusted_process(filtered_data, anomalies,
                                       start_month=START_MONTH, end_month=END_MONTH)
            if d_clean["all_months_str"]:
                c1, c2, c3 = st.columns(3)
                with c1:
                    st.markdown(f'<div class="fin-card"><h4>Avg/month (raw)</h4><div class="val">€{d_an["total_monthly_avg"]:,.0f}</div></div>', unsafe_allow_html=True)
                with c2:
                    st.markdown(f'<div class="fin-card"><h4>Avg/month (clean)</h4><div class="val positive">€{d_clean["total_monthly_avg"]:,.0f}</div></div>', unsafe_allow_html=True)
                with c3:
                    st.markdown(f'<div class="fin-card"><h4>Avg/month (redistributed)</h4><div class="val positive">€{avg_clean + redistrib:,.0f}</div></div>', unsafe_allow_html=True)
                st.caption(f"Excluded: {', '.join(sorted(anomalies['anomalous_months']))}")
                with st.expander("Full clean category breakdown"):
                    clean_rows = [{"Category": cat, "Total (€)": total,
                                   "Avg/month (€)": d_clean["cat_monthly_avg"].get(cat, 0),
                                   "Std dev": d_clean["cat_monthly_std"].get(cat, 0)}
                                  for cat, total in sorted(d_clean["cat_totals"].items(), key=lambda x: -x[1])]
                    st.dataframe(pd.DataFrame(clean_rows).style.format(
                        {"Total (€)": "€{:,.2f}", "Avg/month (€)": "€{:,.2f}", "Std dev": "€{:,.2f}"}),
                        hide_index=True, width="stretch")


def render(ctx):
    if st.session_state["stage"] in ("preview", "categorizing"):
        # Same reasoning as tab_analysis — anomaly detection + its chart
        # would otherwise silently re-run behind the scenes on every click.
        st.info("Finish importing on **📥 Add New Month** to see anomalies here.")
    elif not ctx.rows:
        st.info("No data yet.")
    else:
        _anomaly_section(ctx.rows, ctx.d, ctx.data_key, ctx.start_month, ctx.end_month)
