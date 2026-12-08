"""📈 Net Worth tab, including the cash forecast."""

from datetime import date

import pandas as pd
import streamlit as st

from finance.exclusions import load_exclusions
from finance.interactive import forecast_chart
from finance.processor import compute_net_worth_timeline
from ui.cache import _cached_forecast, _cached_networth_spec


# ── Cash forecast ─────────────────────────────────────────────────────────────
# A fragment because both controls (horizon, keep-investing) only affect this
# section, and because the whole point of the toggle is to flip between the two
# runways quickly enough to compare them.
@st.fragment
def _forecast_section(filtered_data, data_key, timeline):
    cash = float(timeline[-1]["cash"])
    _c1, _c2 = st.columns([3, 2])
    with _c1:
        horizon = st.slider("Months ahead", 3, 24, 12, key="fc_horizon")
    with _c2:
        keep = st.toggle("Keep investing", value=True, key="fc_investing",
                         help="Contributions leave your current account, so they "
                              "shorten the runway — but unlike rent you can pause "
                              "them. Turn this off to see the runway without them.")

    excl = tuple(sorted(load_exclusions()))
    f = _cached_forecast(filtered_data, data_key, horizon, keep, cash, excl)
    o, r, inc = f["outlook"], f["runway"], f["income"]
    if excl:
        st.caption("Leaving out " + ", ".join(excl) +
                   " — set on the Expense Analysis tab. Excluding an unusually "
                   "cheap month raises the burn rate and shortens the runway.")

    burn = o["living_mean"] + (o["investing_mean"] if keep else 0.0)
    m1, m2, m3 = st.columns(3)
    as_of = f["as_of"]
    days_old = (date.today() - as_of).days
    if days_old > 10:
        st.warning(f"Your data ends on {as_of:%d %b %Y}, {days_old} days ago. Everything here "
                   "counts from that day; import newer transactions to bring it up to date.")
    m1.metric(f"Cash on {as_of:%d %b %Y}", f"€{cash:,.0f}")
    m2.metric("Monthly outgoings", f"€{burn:,.0f}",
              help=f"Living costs €{o['living_mean']:,.0f} "
                   f"(fixed €{o['fixed_mean']:,.0f} + variable €{o['variable_mean']:,.0f})"
                   + (f" plus €{o['investing_mean']:,.0f} invested" if keep else "")
                   + f". Recurring income of €{inc['trickle_per_month']:,.0f}/mo is "
                     "netted off in the runway.")
    if r["months"] is None:
        m3.metric("Runway", "No end in sight",
                  help="Recurring income covers your outgoings.")
    else:
        m3.metric("Runway", f"{r['months']:.0f} months",
                  delta=f"empty ~{r['empty_on']}", delta_color="off",
                  help=f"Between {r['months_lo']:.1f} and {r['months_hi']:.1f} months "
                       "once the spread of your monthly spending is allowed for. "
                       "Assumes no further lump sums arrive.")

    hist = [{"month": t["month"], "cash": t["cash"]} for t in timeline[-6:]]
    spec = forecast_chart(hist, f["projection"])
    if spec is not None:
        st.vega_lite_chart(spec=spec.to_dict(), theme=None, width="stretch")
    st.caption(
        "Solid is what happened, dashed is where it goes if nothing arrives. "
        "The shaded fan is ±1σ of your monthly spending, widened over time."
    )

    # The lump-sum cadence: the single most decision-relevant thing here, and
    # deliberately presented as history to read rather than as a prediction.
    if inc.get("last_lump") and inc.get("next_due"):
        gap_m = inc["typical_gap_days"] / 30.44
        st.markdown(
            f'<div style="padding:10px 14px;background:#161b22;border:1px solid #21262d;'
            f'border-left:3px solid #58a6ff;border-radius:6px;color:#c9d1d9">'
            f'Your last large deposit was <b>€{inc["last_lump"]["amount"]:,.0f}</b> on '
            f'<b>{inc["last_lump"]["date"]:%d %b %Y}</b>. The recent gaps between them '
            f'run about <b>{gap_m:.1f} months</b>, which would put the next one around '
            f'<b>{inc["next_due"]:%b %Y}</b>'
            + (f' — comfortably before the cash runs out (~{r["empty_on"]}).'
               if r["months"] is not None and f'{inc["next_due"]:%Y-%m}' < r["empty_on"]
               else f' — worth watching against the runway above.')
            + '</div>', unsafe_allow_html=True)

    with st.expander("What this is built from"):
        st.caption(
            "Rates are measured over the last 12 complete months — a month in progress "
            "or only partly imported is excluded, since it would look like a cheap one."
        )
        st.dataframe(
            pd.DataFrame([
                {"Category": c["category"], "Per month (€)": c["mean"],
                 "σ (€)": c["sd"], "Months seen": f"{c['months_present']}/12",
                 "Pattern": c["kind"]}
                for c in o["by_category"]
            ]).style.format({"Per month (€)": "€{:,.2f}", "σ (€)": "€{:,.2f}"}),
            hide_index=True, width="stretch",
        )
        if inc["lumps"]:
            st.caption(f"Large deposits on record (≥ €{inc['threshold']:,.0f}):")
            st.dataframe(
                pd.DataFrame([
                    {"Date": l["date"], "Amount (€)": l["amount"],
                     "Description": l["description"][:48]}
                    for l in reversed(inc["lumps"][-10:])
                ]).style.format({"Amount (€)": "€{:,.2f}"}),
                hide_index=True, width="stretch",
            )

# ══════════════════════════════════════════════════════════════════════════════
# TAB 4 — NET WORTH
# ══════════════════════════════════════════════════════════════════════════════
def render(ctx):
    filtered_data = ctx.filtered_data
    DATA_KEY = ctx.data_key
    if st.session_state["stage"] in ("preview", "categorizing"):
        st.info("Finish importing on **📥 Add New Month** to see your net worth history here.")
    elif not filtered_data:
        st.info("No data yet. Go to **📥 Add New Month** to import your first file.")
    else:
        timeline = compute_net_worth_timeline(filtered_data)
        if not timeline:
            st.info("No transactions found for the selected accounts.")
        else:
            first, last = timeline[0], timeline[-1]
            period = f"{first['month']} → {last['month']}"
            st.markdown('<div class="section-title">Summary · ' + period + '</div>', unsafe_allow_html=True)
            st.caption(
                "This tab always shows your **complete** history, for whichever accounts "
                "are selected above — unlike the other tabs, it isn't affected by the "
                "Period filter in the sidebar. A growth-over-time chart wouldn't mean much "
                "if it could be cut off partway through."
            )

            n1, n2, n3, n4 = st.columns(4)
            with n1:
                cls = "positive" if last["net_worth"] >= 0 else "negative"
                st.markdown(f'''<div class="fin-card"><h4>Net worth now</h4><div class="val {cls}">€{last["net_worth"]:,.0f}</div></div>''', unsafe_allow_html=True)
            with n2:
                st.markdown(f'''<div class="fin-card"><h4>💵 Cash</h4><div class="val neutral">€{last["cash"]:,.0f}</div></div>''', unsafe_allow_html=True)
            with n3:
                st.markdown(f'''<div class="fin-card"><h4>📈 Invested</h4><div class="val neutral">€{last["invested"]:,.0f}</div></div>''', unsafe_allow_html=True)
            with n4:
                change = last["net_worth"] - first["net_worth"]
                cls2 = "positive" if change >= 0 else "negative"
                sign = "+" if change >= 0 else ""
                st.markdown(f'''<div class="fin-card"><h4>Since {first["month"]}</h4><div class="val {cls2}">{sign}€{change:,.0f}</div></div>''', unsafe_allow_html=True)

            if len(timeline) > 12:
                ref = timeline[-13]
                chg12 = last["net_worth"] - ref["net_worth"]
                sign3 = "+" if chg12 >= 0 else ""
                arrow = "📈" if chg12 >= 0 else "📉"
                st.caption(f"{arrow} {sign3}€{chg12:,.0f} over the last 12 months (since {ref['month']}).")

            st.markdown('<div class="section-title">Chart</div>', unsafe_allow_html=True)
            st.caption(
                "Hover any month for its exact figures · click a legend entry to "
                "isolate that band · drag sideways to zoom, double-click to reset."
            )
            _nw_spec = _cached_networth_spec(filtered_data, DATA_KEY)
            if _nw_spec:
                st.vega_lite_chart(spec=_nw_spec, theme=None, width="stretch")

            with st.expander("📋  Month-by-month detail"):
                table_rows = [
                    {
                        "Month":         t["month"],
                        "Cash (€)":      t["cash"],
                        "Invested (€)":  t["invested"],
                        "Net worth (€)": t["net_worth"],
                    }
                    for t in reversed(timeline)
                ]
                st.dataframe(
                    pd.DataFrame(table_rows).style.format({
                        "Cash (€)":      "€{:,.2f}",
                        "Invested (€)":  "€{:,.2f}",
                        "Net worth (€)": "€{:,.2f}",
                    }),
                    hide_index=True, width="stretch",
                )

            st.markdown('<div class="section-title">Cash forecast</div>',
                        unsafe_allow_html=True)
            st.caption(
                "Your income arrives in occasional lump sums rather than monthly, "
                "so an \"average month\" would describe a month that has never "
                "happened. This projects the predictable side — your spending — and "
                "leaves future deposits at zero, to answer how long the cash lasts."
            )
            _forecast_section(filtered_data, DATA_KEY, timeline)
