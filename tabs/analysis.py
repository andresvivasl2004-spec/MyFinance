"""
analysis.py — Where the money goes.
"""

import pandas as pd
import streamlit as st

import finance.compare as cmp_mod
import finance.subscriptions as subs_mod
from finance.exclusions import load_exclusions, save_exclusions
from finance.interactive import ALL_PANELS, comparison_chart, spending_specs
from finance.processor import process
from tabs.common import cached_subscriptions, cached_suspect_months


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
def _cached_excluded_process(_filtered_data, data_key, start_month, end_month, excl):
    return process(_filtered_data, start_month=start_month, end_month=end_month,
                   exclude_months=set(excl))


def _cat_table(d):
    """Per-category totals and monthly statistics."""
    cat_rows = [{"Category": cat, "Total (€)": total,
                 "Avg/month": d["cat_monthly_avg"].get(cat, 0),
                 "Std dev": d["cat_monthly_std"].get(cat, 0),
                 "95% CI (±)": d["cat_monthly_ci"].get(cat, 0)}
                for cat, total in sorted(d["cat_totals"].items(), key=lambda x: -x[1])]
    st.dataframe(
        pd.DataFrame(cat_rows).style.format(
            {"Total (€)": "€{:,.2f}", "Avg/month": "€{:,.2f}",
             "Std dev": "€{:,.2f}", "95% CI (±)": "€{:,.2f}"}),
        hide_index=True, width="stretch",
    )


# ── The whole spending-chart block, with its two controls ─────────────────────
# One fragment rather than one per control: the controls and the charts they
# affect have to live in the same fragment, or moving a control re-renders the
# control and leaves the charts showing the old state until something else
# triggers a full rerun.
@st.fragment
def _spending_charts(filtered_data, data_key, start_month, end_month, all_months):
    excluded = load_exclusions()

    # The "months look incomplete" offer is rendered BEFORE the multiselect, and
    # that ordering is load-bearing. Accepting it has to set the multiselect's
    # stored value as well as the file — a multiselect ignores its `default`
    # after the first run and would otherwise come back showing the old
    # selection and write it straight back over what we just saved. Streamlit
    # refuses to let session_state for a widget key be set once that widget
    # exists, so the button has to come first.
    # Seed the widget's state once, then never pass `default` again: mixing a
    # default with session-state writes makes Streamlit warn, and the state is
    # what actually survives a rerun anyway.
    if "excluded_months" not in st.session_state:
        st.session_state["excluded_months"] = sorted(excluded)
    # Read the widget's CURRENT value, not the file. The file is written after
    # the multiselect renders, so on the run where you deselect a month the
    # file still holds the old set — keying the banner off it would leave the
    # suggestion a run out of date.
    current = set(st.session_state.get("excluded_months", sorted(excluded)))
    sus = [x for x in cached_suspect_months(filtered_data, data_key)
           if x["month"] not in current]
    if sus:
        st.markdown(
            f'<div style="padding:9px 14px;margin:2px 0 8px 0;background:#161b22;'
            f'border:1px solid #21262d;border-left:3px solid #d29922;'
            f'border-radius:6px;color:#c9d1d9;font-size:0.88rem">'
            f'<b>{len(sus)} month{"" if len(sus) == 1 else "s"} look incomplete</b>'
            f'&nbsp;— ' + ' &nbsp;·&nbsp; '.join(
                f'<b>{x["month"]}</b> {x["reasons"][0]}' for x in sus[:3])
            + ('' if len(sus) <= 3 else f' &nbsp;·&nbsp; and {len(sus) - 3} more')
            + '</div>', unsafe_allow_html=True)
        # Offered, never applied automatically: an odd-looking month can be
        # perfectly real, and silently dropping data because it was unusual is
        # the failure this whole feature exists to make visible.
        if st.button(f"Leave {'it' if len(sus) == 1 else 'them'} out too",
                     key="excl_suspects"):
            new_excl = sorted(current | {x["month"] for x in sus})
            save_exclusions(new_excl)
            st.session_state["excluded_months"] = new_excl
            st.rerun()

    _c_win, _c_exc = st.columns([2, 3])
    with _c_win:
        choice = st.select_slider(
            "Months shown in the by-category chart",
            options=list(range(1, 13)) + ["Full history"],
            value="Full history", key="by_cat_window",
            format_func=lambda v: v if isinstance(v, str)
            else f"{v} month{'' if v == 1 else 's'}",
        )
    with _c_exc:
        picked = st.multiselect(
            "Months to leave out of the averages",
            options=list(reversed(all_months)), key="excluded_months",
            help="For months that aren't representative — someone else paid, or "
                 "you weren't using the card. They are dropped from these charts "
                 "and the window reaches further back to keep the same number of "
                 "months, so the averages don't quietly get weaker.",
        )

    # Persist the choice, but keep rendering from `picked` — the widget already
    # holds the new value, so no rerun is needed to pick it up. (An
    # st.rerun(scope="fragment") here is also illegal: the fragment runs inside
    # a full script run the first time round, and a fragment-scoped rerun is
    # only allowed during a fragment rerun.)
    if set(picked) != excluded:
        save_exclusions(picked)

    excl = tuple(sorted(set(picked)))
    months = None if choice == "Full history" else int(choice)

    spec = _cached_by_category_spec(filtered_data, data_key, start_month,
                                    end_month, months, excl)
    if spec:
        st.vega_lite_chart(spec=spec, theme=None, width="stretch")
    else:
        st.caption("Nothing to show for this period.")

    # The per-category table belongs to the same set of numbers as the charts,
    # so it is rendered here from exclusion-aware data rather than from the
    # tab-level D_MAIN — otherwise the table and the chart beside it would
    # disagree the moment a month was excluded.
    if excl:
        d_ex = _cached_excluded_process(filtered_data, data_key, start_month,
                                        end_month, excl)
        st.markdown('<div class="section-title">By category</div>',
                    unsafe_allow_html=True)
        st.caption("Excluding " + ", ".join(sorted(excl)) + ".")
        _cat_table(d_ex)

    _sp = _cached_spending_specs(filtered_data, data_key, start_month,
                                 end_month, excl)

    def _panel(key, container=st):
        s = _sp.get(key)
        if s:
            container.vega_lite_chart(spec=s, theme=None, width="stretch")
        else:
            container.caption("Nothing to show for this period.")

    # Same arrangement the single figure had: the wide overview on top, the four
    # detail panels paired in the middle, income vs spending across the bottom.
    _c1, _c2 = st.columns(2)
    _panel("grocery", _c1)
    _panel("dining", _c2)
    _c3, _c4 = st.columns(2)
    _panel("utilities", _c3)
    _panel("cat_totals", _c4)
    _panel("income_spend")


# ── Period comparison ─────────────────────────────────────────────────────────
@st.fragment
def _comparison_section(filtered_data, data_key):
    n = st.select_slider("Compare the last N months against the N before",
                         options=[3, 6, 12], value=6, key="cmp_n",
                         format_func=lambda v: f"{v} months")
    excl = tuple(sorted(load_exclusions()))
    c = _cached_comparison(filtered_data, data_key, n, excl)
    if not c["recent"]:
        st.info("Not enough history yet to compare two periods.")
        return
    if not c["prior"]:
        st.info(f"Only {len(c['recent'])} usable months so far — "
                f"there's no earlier period to compare against yet.")
        return

    if len(c["prior"]) != len(c["recent"]):
        st.caption(
            f"The earlier window holds {len(c['prior'])} months, not {n} — "
            "that's all the history there is once the month in progress and any "
            "excluded months are set aside. The comparison is still fair because "
            "everything here is per month rather than a total."
        )
    spec = comparison_chart(c)
    if spec is None:
        st.caption("Nothing changed by more than a cent.")
        return
    st.vega_lite_chart(spec=spec.to_dict(), theme=None, width="stretch")

    ups = [x for x in c["categories"] if x["delta"] > 0][:3]
    if ups:
        st.caption(
            "Biggest increases: "
            + " · ".join(
                f"**{x['category']}** {x['delta']:+,.0f}/mo"
                + (" (new)" if x["is_new"] else
                   f" ({x['pct']:+.0%})" if x["pct"] is not None else "")
                for x in ups)
            + ". Investments are left out — moving cash into a fund isn't a cost."
        )

    with st.expander("Every category, side by side"):
        st.dataframe(
            pd.DataFrame([{
                "Category": x["category"],
                "Before (€/mo)": x["before"],
                "After (€/mo)": x["after"],
                "Change (€/mo)": x["delta"],
                "Change": ("new" if x["is_new"] else "stopped" if x["stopped"]
                           else f"{x['pct']:+.0%}" if x["pct"] is not None else "—"),
            } for x in c["categories"]]).style.format({
                "Before (€/mo)": "€{:,.2f}", "After (€/mo)": "€{:,.2f}",
                "Change (€/mo)": "{:+,.2f}"}),
            hide_index=True, width="stretch",
        )


# ── Recurring charges & price creep ───────────────────────────────────────────
def _subscriptions_section(filtered_data, data_key):
    subs = cached_subscriptions(filtered_data, data_key)
    if not subs:
        st.caption("No recurring charges detected yet — this needs at least four "
                   "charges from the same place on a regular cadence.")
        return
    summary = subs_mod.creep_summary(subs)
    live = [s for s in subs if not s["lapsed"]]
    stopped = [s for s in subs if s["lapsed"]]

    m1, m2, m3 = st.columns(3)
    m1.metric("Recurring commitments", f"{summary['n_active']}")
    m2.metric("Costing you", f"€{summary['annual_now']:,.0f}/yr",
              help="Current prices, annualised, for everything still being charged.")
    if summary["annual_extra"] > 0:
        m3.metric("Price rises since", f"+€{summary['annual_extra']:,.0f}/yr",
                  delta=f"{summary['n_risen']} went up", delta_color="inverse",
                  help="What the increases add up to over a year, measured against "
                       "what each of these cost you two years ago.")
    else:
        m3.metric("Price rises", "None")

    def _table(items):
        return pd.DataFrame([
            {"What": s["merchant"][:34],
             "Category": s["category"],
             "Now": s["current"],
             "Was": s["baseline"],
             "Change": s["change_pct"],
             "Per year": s["annual_now"],
             "Last charged": s["last_seen"]}
            for s in items
        ])

    if live:
        st.dataframe(
            _table(live).style.format({
                "Now": "€{:,.2f}", "Was": "€{:,.2f}", "Per year": "€{:,.0f}",
                "Change": lambda v: "—" if v is None else f"{v:+.0%}",
            }),
            hide_index=True, width="stretch",
        )

    risen = [s for s in live if s["change_pct"] and s["change_pct"] > 0.01]
    if risen:
        st.markdown('<div class="section-title">What changed</div>',
                    unsafe_allow_html=True)
        for s in sorted(risen, key=lambda x: -x["change_pct"]):
            steps = " → ".join(
                [f"€{s['steps'][0]['from']:,.2f}"] +
                [f"€{st_['to']:,.2f} ({st_['when']:%b %Y})" for st_ in s["steps"]]
            ) if s["steps"] else f"€{s['baseline']:,.2f} → €{s['current']:,.2f}"
            st.markdown(
                f'<div style="padding:9px 14px;margin-bottom:6px;background:#161b22;'
                f'border:1px solid #21262d;border-left:3px solid #f78166;'
                f'border-radius:6px;color:#c9d1d9">'
                f'<b>{s["merchant"][:40]}</b> &nbsp;{steps}&nbsp; '
                f'<span style="color:#f78166">'
                f'{s["change_pct"]:+.0%} · €{s["annual_delta"]:+,.0f}/yr</span></div>',
                unsafe_allow_html=True)

    if stopped:
        with st.expander(f"No longer being charged ({len(stopped)})"):
            st.caption(
                "Nothing has come out for these in well over a billing cycle. "
                "Either you cancelled them, or a charge hasn't been imported yet — "
                "worth a glance, since a subscription you think you still pay "
                "distorts every forward estimate."
            )
            st.dataframe(
                _table(stopped).style.format({
                    "Now": "€{:,.2f}", "Was": "€{:,.2f}", "Per year": "€{:,.0f}",
                    "Change": lambda v: "—" if v is None else f"{v:+.0%}",
                }),
                hide_index=True, width="stretch",
            )


def render(ctx):
    if st.session_state["stage"] in ("preview", "categorizing"):
        # Streamlit runs every tab's code on every rerun, even hidden ones.
        # Skip the whole analysis (stats + 2 matplotlib charts) while you're
        # mid-import — nothing here can change until you save, and this was
        # the main thing making each categorising click feel slow.
        st.info("Finish importing on **📥 Add New Month** to see the updated analysis here.")
    elif not ctx.rows:
        st.info("No data yet. Go to **📥 Add New Month** to import your first file.")
    else:
        d = ctx.d
        if not d["all_months_str"]:
            st.warning("No transactions in the selected period.")
        else:
            period = f"{d['all_months_str'][0]} → {d['all_months_str'][-1]}"

            st.markdown('<div class="section-title">Summary · ' + period + '</div>', unsafe_allow_html=True)
            k1, k2, k3, k4 = st.columns(4)
            with k1:
                st.markdown(f'''<div class="fin-card"><h4>Total income</h4><div class="val positive">€{d["total_income"]:,.0f}</div></div>''', unsafe_allow_html=True)
            with k2:
                st.markdown(f'''<div class="fin-card"><h4>Total spending</h4><div class="val negative">€{d["total_spending"]:,.0f}</div></div>''', unsafe_allow_html=True)
            with k3:
                cls = "positive" if d["net_worth"] >= 0 else "negative"
                st.markdown(f'''<div class="fin-card"><h4>Net</h4><div class="val {cls}">€{d["net_worth"]:,.0f}</div></div>''', unsafe_allow_html=True)
            with k4:
                st.markdown(f'''<div class="fin-card"><h4>Avg/month (last 12)</h4><div class="val neutral">€{d["avg_last12"]:,.0f}</div></div>''', unsafe_allow_html=True)

            st.markdown('<div class="section-title">Net worth composition</div>', unsafe_allow_html=True)
            b1, b2 = st.columns(2)
            with b1:
                st.markdown(f'''<div class="fin-card"><h4>💵 Cash</h4><div class="val neutral">€{d["cash_worth"]:,.0f}</div><div style="color:#8b949e;font-size:.8rem;margin-top:2px">{d["cash_pct"]:.1f}% of net worth</div></div>''', unsafe_allow_html=True)
            with b2:
                st.markdown(f'''<div class="fin-card"><h4>📈 Invested</h4><div class="val neutral">€{d["net_investments"]:,.0f}</div><div style="color:#8b949e;font-size:.8rem;margin-top:2px">{d["invested_pct"]:.1f}% of net worth</div></div>''', unsafe_allow_html=True)
            _cash_w = max(d["cash_pct"], 0.0)
            _inv_w  = max(d["invested_pct"], 0.0)
            st.markdown(f'''
<div style="display:flex;height:10px;border-radius:6px;overflow:hidden;margin:-6px 0 6px 0;background:#21262d">
  <div style="width:{_cash_w:.2f}%;background:#3fb950"></div>
  <div style="width:{_inv_w:.2f}%;background:#58a6ff"></div>
</div>
<div style="display:flex;gap:16px;font-size:.75rem;color:#8b949e;margin-bottom:16px">
  <span><span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:#3fb950;margin-right:4px"></span>Cash</span>
  <span><span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:#58a6ff;margin-right:4px"></span>Invested</span>
</div>''', unsafe_allow_html=True)

            cash_by_bank = d.get("cash_by_bank", {})
            invested_by_bank = d.get("account_totals", {})
            banks = sorted(set(cash_by_bank) | set(invested_by_bank))
            if banks:
                st.markdown("**By bank**")
                bank_rows = []
                for bank in banks:
                    cash_b = cash_by_bank.get(bank, 0.0)
                    inv_b  = invested_by_bank.get(bank, 0.0)
                    bank_rows.append({
                        "Bank":            bank,
                        "Cash (€)":        cash_b,
                        "Invested (€)":    inv_b,
                        "Total (€)":       cash_b + inv_b,
                        "% invested":      inv_b / (cash_b + inv_b) * 100 if (cash_b + inv_b) else 0,
                    })
                st.dataframe(
                    pd.DataFrame(bank_rows).style.format({
                        "Cash (€)":     "€{:,.2f}",
                        "Invested (€)": "€{:,.2f}",
                        "Total (€)":    "€{:,.2f}",
                        "% invested":   "{:.1f}%",
                    }),
                    hide_index=True, width="stretch",
                )
                st.caption(
                    "Cash per bank = money that ever flowed into that account (income, "
                    "interest, self-transfers, spending) minus what was spent there and "
                    "minus what left to become an investment. It reconstructs each "
                    "account's running balance from your transaction history, not a "
                    "live bank balance — so it can drift slightly if a recent transfer's "
                    "other leg hasn't been imported yet."
                )

            if not load_exclusions():
                st.markdown('<div class="section-title">By category</div>',
                            unsafe_allow_html=True)
                _cat_table(d)

            st.markdown('<div class="section-title">Charts</div>', unsafe_allow_html=True)
            st.caption(
                "Hover any bar for its exact figures · click a legend entry to "
                "isolate that series across the whole history."
            )
            _spending_charts(ctx.rows, ctx.data_key, ctx.start_month, ctx.end_month,
                             d["all_months_str"])

            st.markdown('<div class="section-title">What changed</div>',
                        unsafe_allow_html=True)
            st.caption(
                "Two stretches of time side by side, per month rather than as "
                "totals so that excluded months don't distort the comparison. "
                "Ranked by euros moved — the change you'd actually act on, not "
                "the biggest category or the biggest percentage."
            )
            _comparison_section(ctx.rows, ctx.data_key)

            st.markdown('<div class="section-title">Recurring charges</div>',
                        unsafe_allow_html=True)
            st.caption(
                "Charges that repeat on a regular cadence for a steady amount — and, "
                "more to the point, when one of them quietly went up. Measured over "
                "the last two years."
            )
            _subscriptions_section(ctx.rows, ctx.data_key)

            if d.get("total_invested", 0) > 0:
                st.caption("📈 See the **💰 Investments** tab for the full breakdown by fund, bank and asset class.")
