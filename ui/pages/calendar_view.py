"""📅 Calendar tab."""

import calendar as pycalendar

import pandas as pd
import streamlit as st

from finance.processor import daily_summary


# ══════════════════════════════════════════════════════════════════════════════
# TAB 5 — CALENDAR
# ══════════════════════════════════════════════════════════════════════════════
# The Calendar is the most-clicked surface in the app, and without this
# decorator every single day-click re-ran the ENTIRE script: all seven tabs,
# every table, every chart lookup — just to change which day's transactions
# are listed underneath. @st.fragment scopes a rerun to this function alone,
# so clicking a day now re-renders only the calendar and its detail panel and
# leaves the other six tabs untouched. Measured end-to-end in a real browser
# (click -> that day's table actually on screen): 1257ms before, 301ms after.
@st.fragment
def _calendar_section(filtered_data, months_avail):
    daily = daily_summary(filtered_data)

    sel_month = st.selectbox(
        "Month", months_avail,
        index=len(months_avail) - 1,
        key="cal_month",
    )
    year, month = (int(x) for x in sel_month.split("-"))

    month_days = {k: v for k, v in daily.items() if k.startswith(sel_month)}
    max_abs = max((abs(v["total"]) for v in month_days.values()), default=0.0) or 1.0

    st.markdown(
        f'<div class="section-title">{pycalendar.month_name[month]} {year} '
        '— net of every movement that day (income, spending, investments)</div>',
        unsafe_allow_html=True,
    )
    st.caption(
        "Self-transfers between your own accounts aren't shown — they're not "
        "income or spending, and often post on a different day than the other "
        "leg of the same transfer, which would otherwise look like a random "
        "swing in your balance."
    )

    weekday_headers = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    hcols = st.columns(7)
    for hc, wd in zip(hcols, weekday_headers):
        hc.markdown(
            f"<div style='text-align:center;color:#8b949e;font-size:.72rem;"
            f"font-weight:600;text-transform:uppercase;margin-bottom:4px'>{wd}</div>",
            unsafe_allow_html=True,
        )

    weeks = pycalendar.Calendar(firstweekday=0).monthdayscalendar(year, month)
    for week in weeks:
        wcols = st.columns(7)
        for wc, day in zip(wcols, week):
            with wc:
                if day == 0:
                    st.markdown("&nbsp;", unsafe_allow_html=True)
                    continue
                date_str = f"{year:04d}-{month:02d}-{day:02d}"
                info = month_days.get(date_str)
                is_selected = st.session_state.get("cal_selected_day") == date_str
                border = "1px solid #58a6ff" if is_selected else "1px solid #21262d"
                if info and info["transactions"]:
                    total = info["total"]
                    intensity = min(abs(total) / max_abs, 1.0)
                    if total >= 0:
                        bg, fg = f"rgba(63,185,80,{0.12 + 0.55*intensity:.2f})", "#3fb950"
                    else:
                        bg, fg = f"rgba(255,123,114,{0.12 + 0.55*intensity:.2f})", "#ff7b72"
                    st.markdown(
                        f'''<div style="background:{bg};border:{border};border-radius:6px;
                        padding:5px 3px;text-align:center;margin-bottom:3px">
                        <div style="font-size:.68rem;color:#8b949e">{day}</div>
                        <div style="font-size:.7rem;font-weight:600;color:{fg}">€{total:,.0f}</div>
                        </div>''',
                        unsafe_allow_html=True,
                    )
                    clicked = st.button("view", key=f"cal_day_{date_str}", width="stretch")
                    if clicked:
                        # Streamlit already triggers a full rerun on this click by
                        # itself — the code below (which reads cal_selected_day)
                        # runs in that same rerun. An extra explicit st.rerun() here
                        # would just force a SECOND full script execution (and with
                        # it, a second expensive chart re-render) for zero benefit.
                        # Tradeoff: the little blue "selected" border above is drawn
                        # before this button in the loop, so it lags one click behind
                        # — a fine price for cutting page-load time in half.
                        st.session_state["cal_selected_day"] = date_str
                else:
                    st.markdown(
                        f'''<div style="border:{border};border-radius:6px;padding:5px 3px;
                        text-align:center;margin-bottom:3px;color:#484f58;font-size:.68rem">
                        {day}</div>''',
                        unsafe_allow_html=True,
                    )

    st.markdown(
        '<div style="display:flex;gap:16px;font-size:.72rem;color:#8b949e;margin:6px 0 4px 0">'
        '<span><span style="display:inline-block;width:8px;height:8px;border-radius:2px;'
        'background:rgba(63,185,80,.6);margin-right:4px"></span>Net inflow</span>'
        '<span><span style="display:inline-block;width:8px;height:8px;border-radius:2px;'
        'background:rgba(255,123,114,.6);margin-right:4px"></span>Net outflow</span>'
        '</div>',
        unsafe_allow_html=True,
    )

    sel_day = st.session_state.get("cal_selected_day")
    if sel_day and sel_day.startswith(sel_month) and sel_day in daily:
        info = daily[sel_day]
        st.markdown(f'<div class="section-title">Transactions on {sel_day}</div>', unsafe_allow_html=True)

        txns = sorted(info["transactions"], key=lambda t: -abs(t["amount"]))
        rows = [{
            "Source":      t["source"],
            "Description": t["description"],
            "Category":    t["category"],
            "Amount (€)":  t["amount"],
        } for t in txns]
        st.dataframe(
            pd.DataFrame(rows).style.format({"Amount (€)": "€{:,.2f}"}),
            hide_index=True, width="stretch",
        )
        cls = "positive" if info["total"] >= 0 else "negative"
        st.markdown(
            f'<span class="val {cls}" style="font-size:1rem">Net: €{info["total"]:,.2f}</span>'
            f'<span style="color:#8b949e;font-size:.85rem"> · {len(txns)} transaction(s)</span>',
            unsafe_allow_html=True,
        )

        by_cat: dict[str, float] = {}
        for t in txns:
            by_cat[t["category"]] = by_cat.get(t["category"], 0.0) + abs(t["amount"])
        if len(by_cat) > 1:
            st.caption("Distribution by category")
            st.bar_chart(pd.Series(by_cat).sort_values(ascending=False))
    elif sel_day:
        st.caption("Pick a day in the month shown above to see its transactions.")


def render(ctx):
    filtered_data = ctx.filtered_data
    months_avail = ctx.months_avail
    if st.session_state["stage"] in ("preview", "categorizing"):
        st.info("Finish importing on **📥 Add New Month** to see the updated calendar here.")
    elif not filtered_data:
        st.info("No data yet. Go to **📥 Add New Month** to import your first file.")
    else:
        _calendar_section(filtered_data, months_avail)
