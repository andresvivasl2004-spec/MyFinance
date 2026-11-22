"""
home.py — The first screen: where you stand, how the month is going, and what
is worth a look.
"""

import pandas as pd
import streamlit as st

import finance.overview as ov
from finance.duplicates import load_dismissed
from finance.exclusions import load_exclusions
from finance.processor import _detect_investment_fund, compute_net_worth_timeline
from finance.valuation import compute_returns
from tabs.common import cached_forecast


def _card(title, value, note, cls="neutral"):
    return (f'<div class="fin-card" style="margin:0"><h4>{title}</h4>'
            f'<div class="val {cls}" style="font-size:1.45rem;white-space:nowrap">{value}</div>'
            f'<div style="color:#8b949e;font-size:.8rem;margin-top:2px">{note}</div></div>')


def _standing(ctx, excl):
    last = compute_net_worth_timeline(ctx.rows)[-1]
    returns = compute_returns(ctx.rows, _detect_investment_fund)
    runway = cached_forecast(ctx.rows, ctx.data_key, 12, True, float(last["cash"]), excl)["runway"]

    valued = returns["month"] and all(f["valued"] for f in returns["funds"])
    cards = [
        _card("Net worth", f'€{last["net_worth"]:,.0f}', "funds at what you paid in",
              "positive" if last["net_worth"] >= 0 else "negative"),
        _card("💵 Cash", f'€{last["cash"]:,.0f}', "in all ticked accounts"),
        _card("📈 Invested", f'€{last["invested"]:,.0f}',
              f'worth €{returns["totals"]["value"]:,.0f} in {returns["month"]}' if valued
              else "what you paid in"),
        _card("Cash runway", "No end", "regular income covers it") if runway["months"] is None
        else _card("Cash runway", f'{runway["months"]:.0f} months',
                   f'to ~{runway["empty_on"]}, with no large deposits'),
    ]
    # One grid rather than four columns, so the cards share a height and wrap
    # on a narrow window.
    st.markdown('<div style="display:grid;gap:12px;margin-bottom:8px;grid-template-columns:'
                f'repeat(auto-fit,minmax(150px,1fr))">{"".join(cards)}</div>',
                unsafe_allow_html=True)


def _this_month(ctx, excl):
    m = ov.month_so_far(ctx.rows, excl)
    st.markdown(f'<div class="section-title">{m["as_of"]:%B %Y}, days 1 to '
                f'{m["as_of"].day}</div>', unsafe_allow_html=True)
    if m["usual"] is None:
        st.markdown(f'**€{m["now"]:,.0f}** spent.')
    else:
        diff = m["now"] - m["usual"]
        st.markdown(f'**€{m["now"]:,.0f}** spent. By this day you had usually spent '
                    f'€{m["usual"]:,.0f}, so that is **€{abs(diff):,.0f} '
                    f'{"more" if diff > 0 else "less"}** than usual.')
        st.caption(f'Usual is the average of your last {m["months_compared"]} complete months. '
                   "Investments are not counted as spending.")
    rows = [c for c in m["categories"] if c["now"] or c["usual"]][:6]
    if rows:
        table = pd.DataFrame([{"Category": c["category"], "Now (€)": c["now"],
                               "Usual (€)": c["usual"]} for c in rows])
        st.dataframe(table.style.format({"Now (€)": "{:,.0f}", "Usual (€)": "{:,.0f}"}),
                     hide_index=True, width="stretch")


def _attention(ctx, excl):
    st.markdown('<div class="section-title">Worth a look</div>', unsafe_allow_html=True)
    points = ov.attention(ctx.all_rows, exclude=excl, dismissed=load_dismissed(),
                          detect_fund=_detect_investment_fund)
    if not points:
        st.success("Nothing needs your attention.")
    for p in points:
        text = f'{p["text"].replace("$", chr(92) + "$")}  \n:gray[See **{p["tab"]}**]'
        (st.warning if p["level"] == "warning" else st.info)(text)


def render(ctx):
    if st.session_state["stage"] in ("preview", "categorizing"):
        st.info("Finish importing on **📥 Add New Month** to see your overview here.")
        return
    if not ctx.rows:
        st.markdown("### Welcome")
        st.markdown("Export your transactions from your bank as Excel, CSV or PDF, then add the "
                    "file in **📥 Add New Month**. Everything stays on this computer.")
        st.markdown("Prefer to look around first? Stop the app and start it with made-up data:")
        st.code("streamlit run demo.py", language="bash")
        return

    excl = tuple(sorted(load_exclusions()))
    _standing(ctx, excl)
    left, right = st.columns([3, 2], gap="large")
    with left:
        _this_month(ctx, excl)
    with right:
        _attention(ctx, excl)
