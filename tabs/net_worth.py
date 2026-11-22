"""
net_worth.py — Net worth over time, the bank balance check and the cash forecast.
"""

import itertools
from datetime import date

import pandas as pd
import streamlit as st

import finance.reconcile as rec
from finance.dates import data_as_of
from finance.exclusions import load_exclusions
from finance.interactive import forecast_chart, net_worth_chart
from finance.processor import compute_net_worth_timeline
from tabs.common import cached_forecast


@st.cache_data(show_spinner=False)
def _cached_networth_spec(_filtered_data, data_key):
    chart = net_worth_chart(compute_net_worth_timeline(_filtered_data))
    return chart.to_dict() if chart is not None else None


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
    f = cached_forecast(filtered_data, data_key, horizon, keep, cash, excl)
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


# ── Check against the bank ────────────────────────────────────────────────────
# Takes every account's rows, not the sidebar's selection: a transfer's other
# half may be in an account that isn't ticked.
@st.fragment
def _balance_check_section(all_rows):
    as_of = data_as_of(all_rows)
    accounts = sorted({r[4] for r in all_rows})

    day = st.date_input("Balance at the end of", value=as_of, max_value=as_of, key="rec_day",
                        help="Use a day you can see the balance for. It can't be later than "
                             "your last imported transaction.")
    saved = rec.load_balances()
    with st.form("rec_form", border=False):
        typed = {}
        for col, a in zip(itertools.cycle(st.columns(min(len(accounts), 3))), accounts):
            # The day is in the key so that another day starts from its own values.
            typed[a] = col.number_input(
                f"{a} (€)", value=saved.get(a, {}).get(day.isoformat()), step=0.01,
                format="%.2f", placeholder="Not checked", key=f"rec_{day}_{a}",
                help="Cash only, without your funds. Leave blank to skip this account.")
            col.caption(f"App says €{rec.balance_on(all_rows, a, day):,.2f}")
        if st.form_submit_button("💾 Save balances"):
            values = {a: v for a, v in typed.items() if v is not None}
            if values:
                rec.save_balances(day, values)
                saved = rec.load_balances()
                st.toast("Balances saved")
            else:
                st.warning("Type at least one balance first.")

    results = {a: checks for a, checks in rec.check_all(all_rows, saved).items() if a in accounts}
    if not results:
        st.info("No balances recorded yet. Type what your bank showed on that day, and "
                "the app will tell you whether it agrees.")
        return

    for account, checks in results.items():
        last = rec.latest(checks)
        if last is None:
            continue
        diff, step = abs(last["diff"]), abs(last["step"])
        when, since = f'{last["date"]:%d %b %Y}', last["since"] and f'{last["since"]:%d %b %Y}'
        off = (f"missing €{diff:,.2f}" if last["diff"] > 0
               else f"showing €{diff:,.2f} too much")
        if last["status"] == "match":
            st.success(f"**{account}** matches your bank on {when}.")
        elif last["status"] == "same":
            st.info(f"**{account}** is €{diff:,.2f} off on {when}, the same as on {since}. "
                    "Nothing new went wrong in between.")
        elif last["status"] == "first":
            st.warning(f"**{account}**: on {when} the app is {off}. If the account "
                       "already held money before your first imported transaction, that alone "
                       "can explain it. A second check will show whether the difference grows.")
        else:
            st.warning(f"**{account}**: €{step:,.2f} went wrong between {since} and {when}. "
                       f"In total the app is {off}.")
        ideas = rec.explain(all_rows, last)
        if ideas and last["status"] in ("new", "first"):
            st.caption("Transactions that would explain it exactly. Check them; the same "
                       "amount can be a coincidence.")
            st.dataframe(
                pd.DataFrame([{"Why": i["why"], "Date": i["date"], "Amount (€)": i["amount"],
                               "Description": i["description"], "Account": i["account"]}
                              for i in ideas[:8]]).style.format({"Amount (€)": "{:+,.2f}"}),
                hide_index=True, width="stretch")

    labels = {"match": "✓ matches", "new": "new difference", "same": "same as before",
              "first": "first check", "not_covered": "after your data ends"}
    history = [c for checks in results.values() for c in checks]
    with st.expander(f"All recorded balances ({len(history)})"):
        st.dataframe(
            pd.DataFrame([{"Account": c["account"], "Date": c["date"], "Bank (€)": c["bank"],
                           "App (€)": c["app"], "Difference (€)": c["diff"],
                           "Result": labels[c["status"]]}
                          for c in sorted(history, key=lambda c: c["date"], reverse=True)])
            .astype({"App (€)": "float64", "Difference (€)": "float64"})
            .style.format("{:,.2f}", subset=["Bank (€)", "App (€)", "Difference (€)"], na_rep="—"),
            hide_index=True, width="stretch")
        c_pick, c_del = st.columns([4, 1], vertical_alignment="bottom")
        pick = c_pick.selectbox(
            "Remove a recorded balance", history, key="rec_del_pick",
            format_func=lambda c: f'{c["account"]} · {c["date"]:%d %b %Y} · €{c["bank"]:,.2f}')
        c_del.button("🗑 Remove", key="rec_del", on_click=rec.delete_balance,
                     args=(pick["account"], pick["date"].isoformat()))


def render(ctx):
    if st.session_state["stage"] in ("preview", "categorizing"):
        st.info("Finish importing on **📥 Add New Month** to see your net worth history here.")
    elif not ctx.rows:
        st.info("No data yet. Go to **📥 Add New Month** to import your first file.")
    else:
        timeline = compute_net_worth_timeline(ctx.rows)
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
            _nw_spec = _cached_networth_spec(ctx.rows, ctx.data_key)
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

            st.markdown('<div class="section-title">Check against your bank</div>',
                        unsafe_allow_html=True)
            st.caption(
                "The cash above is added up from your transactions, so a missing or "
                "doubled one shifts it without looking wrong. Compare it with your real "
                "balances now and then: each check narrows any difference down to the "
                "days since the last one."
            )
            _balance_check_section(ctx.all_rows)

            st.markdown('<div class="section-title">Cash forecast</div>',
                        unsafe_allow_html=True)
            st.caption(
                "Your income arrives in occasional lump sums rather than monthly, "
                "so an \"average month\" would describe a month that has never "
                "happened. This projects the predictable side — your spending — and "
                "leaves future deposits at zero, to answer how long the cash lasts."
            )
            _forecast_section(ctx.rows, ctx.data_key, timeline)
