"""
investments.py — What you hold, what it cost and what it is worth.
"""

from datetime import date

import pandas as pd
import streamlit as st

from finance.interactive import (
    allocation_chart, asset_class_value_donut, fund_value_donut, investment_donut_specs,
    value_vs_contributions_chart,
)
from finance.broker_statement import match_funds, parse_statement
from finance.investments import (
    ASSET_CLASSES, INTEREST_TYPES, get_classification, set_classification,
)
from finance import private_data
from finance.processor import (
    FUND_ASSET_CLASS, FUND_ISINS, ISIN, INVESTMENT_FUNDS, _detect_investment_fund,
    compute_allocation_timeline, link_fund, process, remove_fund, save_fund, suggest_fund,
)
from finance.style import refresh_fund_colors
from finance.valuation import (
    VALUES_FILE, compute_returns, delete_snapshot, latest_snapshot, load_snapshots,
    save_snapshot, value_timeline,
)
from tabs.common import file_stamp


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
def _cached_fund_timeline_spec(_filtered_data, data_key, values_key, fund):
    chart = value_vs_contributions_chart(
        value_timeline(_filtered_data, _detect_investment_fund, fund), height=300, title=fund,
        zero=False)
    return chart.to_dict() if chart is not None else None


# Same reasoning as the net worth timeline above — an "over time" trend
# chart needs the complete history to mean anything, so this also ignores
# start_month/end_month and only respects which accounts are selected.
@st.cache_data(show_spinner=False)
def _cached_allocation_spec(_filtered_data, data_key, class_key, as_share):
    chart = allocation_chart(compute_allocation_timeline(_filtered_data), as_share=as_share)
    return chart.to_dict() if chart is not None else None


# Allocation over time, as an interactive Vega-Lite chart (see interactive.py).
# The € / share toggle is the thing a static image could never give you: the
# same data answers "how much do I hold?" and "is my mix drifting?", and a PNG
# has to pick one. It lives in a fragment so flipping between them re-renders
# only this section instead of the whole app.
@st.fragment
def _allocation_over_time(filtered_data, data_key, class_key):
    mode = st.segmented_control(
        "View", ["Amount (€)", "Share of portfolio"],
        default="Amount (€)", key="alloc_mode", label_visibility="collapsed",
    )
    as_share = mode == "Share of portfolio"
    spec = _cached_allocation_spec(filtered_data, data_key, class_key, as_share)
    if spec:
        st.vega_lite_chart(spec=spec, theme=None, width="stretch")
        st.caption(
            "Hover any month for the exact split · click a legend entry to "
            "isolate an asset class · drag sideways to zoom, double-click to reset."
        )
    else:
        st.caption("No investment data found.")


# ── Funds that changed name ───────────────────────────────────────────────────
# An investment whose label matches no fund's keywords lands in "Other
# Investment". When a provider renames a fund or share class, every later
# contribution would land there. Linking the new label to the fund once adds it
# as a keyword (or the row's ISIN, when it has one), so the next ones match.
KEEP_OTHER = "Keep as Other investment"
NEW_FUND = "➕ New fund…"


def _funds_changed():
    refresh_fund_colors()
    st.cache_data.clear()   # every cached chart grouped rows by the old matching


def _link_label(fund, label):
    isins = ISIN.findall(label.upper())
    link_fund(fund, keywords=[] if isins else [label], isins=isins[:1])
    _funds_changed()


def _save_fund(name, prefix, new, msg_key):
    """Form callback: save what's in the form's widgets (read here, at submit
    time, not when the button was drawn), or keep the reason it was refused for
    the next run. name is None for a new fund: it comes from the form."""
    ss = st.session_state
    if name is None:
        name = ss.get(f"{prefix}_name") or ""
    try:
        save_fund(name, (ss.get(f"{prefix}_kw") or "").splitlines(), ss.get(f"{prefix}_acc") or "",
                  ss.get(f"{prefix}_ac"), new)
    except (ValueError, OSError) as e:
        st.session_state[msg_key] = ("error", str(e))
        return
    for field in ("_name", "_kw", "_acc", "_ac"):   # show what was saved, not what was typed
        ss.pop(prefix + field, None)
    st.session_state[msg_key] = ("success", f"Saved {name.strip()}. A copy of the previous "
                                            "private_data.json is in data/backups/.")
    _funds_changed()


def _remove_fund(name, msg_key):
    try:
        remove_fund(name)
    except (ValueError, OSError) as e:
        st.session_state[msg_key] = ("error", str(e))
        return
    st.session_state[msg_key] = ("success", f"Removed {name}. Its transactions count as "
                                            "Other investment again.")
    _funds_changed()


def _show_message(msg_key):
    kind, text = st.session_state.pop(msg_key, (None, None))
    if kind == "error":
        st.error(text, icon=":material/error:")
    elif kind == "success":
        st.success(text, icon=":material/check_circle:")


def _accounts(*extra):
    return sorted({a for _k, a in INVESTMENT_FUNDS.values() if a} | {e for e in extra if e})


def _new_fund_form(i, label, source, msg_key):
    """Name, account and asset class for a fund made from one unmatched label."""
    prefix = f"new_{i}_{label}"
    with st.form(prefix):
        c1, c2, c3 = st.columns([2, 1.3, 1.3])
        c1.text_input("Fund name", key=f"{prefix}_name", placeholder="e.g. MyInvestor Deposit")
        accounts = _accounts(source)
        c2.selectbox("Account", accounts, key=f"{prefix}_acc",
                     index=accounts.index(source) if source in accounts else None,
                     accept_new_options=True, placeholder="Choose or type")
        c3.selectbox("Asset class", private_data.ASSET_CLASSES, key=f"{prefix}_ac",
                     index=None, placeholder="Choose")
        st.text_area("Keywords (one per line)", value=label.upper(), key=f"{prefix}_kw", height=68,
                     help="A transaction belongs to this fund when its description contains any "
                          "of these. Keep only the part that is always there.")
        st.form_submit_button("Create fund", type="primary", icon=":material/add:",
                              on_click=_save_fund, args=(None, prefix, True, msg_key))


def _unmatched_investments(rows):
    groups = {}
    for _dt, amount, desc, cat, source in rows:
        if cat != "Investments" or _detect_investment_fund(desc, source)[0] != "Other Investment":
            continue
        label = desc.strip().rstrip("@").strip()
        g = groups.setdefault((source, label), [0, 0.0])
        g[0] += 1
        g[1] -= amount
    msg_key = "unmatched_msg"
    if not groups:
        _show_message(msg_key)     # the fund just created matched the last one
        return
    with st.expander(f"Investments not matched to a fund ({len(groups)})", icon=":material/link:",
                     expanded=msg_key in st.session_state):
        st.caption("These are counted as Other investment. Link one to a fund you already hold "
                   "(e.g. under a new name), or make it a fund of its own. This one and every "
                   "future contribution with the same label will count toward that fund.")
        _show_message(msg_key)
        for i, ((source, label), (n, total)) in enumerate(sorted(groups.items())):
            funds = sorted(INVESTMENT_FUNDS, key=lambda f: INVESTMENT_FUNDS[f][1] != source)
            guess = suggest_fund(label, source)
            with st.container(horizontal=True, vertical_alignment="bottom"):
                st.markdown(f"**{label}**  \n{source} · {n} contribution{'s' * (n != 1)} · €{total:,.2f}")
                pick = st.selectbox("Belongs to", [KEEP_OTHER, NEW_FUND, *funds],
                                    key=f"link_{i}_{label}",
                                    index=funds.index(guess) + 2 if guess else 0,
                                    help="Suggested when most of the label's words match a fund "
                                         "on the same account.")
                if pick != NEW_FUND:
                    st.button("Link", key=f"link_btn_{i}_{label}", disabled=pick == KEEP_OTHER,
                              on_click=_link_label, args=(pick, label), icon=":material/link:")
            if pick == NEW_FUND:
                _new_fund_form(i, label, source, msg_key)


def _edit_funds():
    """Change a fund's keywords, account or asset class, or remove it."""
    msg_key = "edit_funds_msg"
    with st.expander(f"Your funds ({len(INVESTMENT_FUNDS)})", icon=":material/edit:",
                     expanded=msg_key in st.session_state):
        st.caption("How each fund is recognised. Every save is checked first, and the previous "
                   "private_data.json is copied to data/backups/.")
        _show_message(msg_key)
        if not INVESTMENT_FUNDS:
            st.info("No funds yet. Create one from an unmatched investment above.")
            return
        fund = st.selectbox("Fund", list(INVESTMENT_FUNDS), key="edit_fund")
        keywords, account = INVESTMENT_FUNDS[fund]
        ac = FUND_ASSET_CLASS.get(fund, "Unspecified")
        if get_classification(fund, default_asset_class=ac)[0] != ac:
            st.caption("A classification saved under **Classify a fund** below overrides the "
                       "asset class here.")
        # keys include the fund so switching fund shows that fund's values
        prefix = f"edit_{fund}"
        with st.form(prefix):
            c1, c2 = st.columns(2)
            accounts = _accounts(account)
            c1.selectbox("Account", accounts, index=accounts.index(account),
                         key=f"{prefix}_acc", accept_new_options=True)
            c2.selectbox("Asset class", private_data.ASSET_CLASSES,
                         index=private_data.ASSET_CLASSES.index(ac)
                         if ac in private_data.ASSET_CLASSES else 0, key=f"{prefix}_ac")
            st.text_area("Keywords (one per line)", value="\n".join(keywords), key=f"{prefix}_kw")
            st.form_submit_button("Save", type="primary", icon=":material/save:",
                                  on_click=_save_fund, args=(fund, prefix, False, msg_key))
        with st.container(horizontal=True, vertical_alignment="center"):
            sure = st.checkbox(f"Yes, remove {fund}", key=f"edit_sure_{fund}")
            st.button("Remove fund", key="edit_remove", icon=":material/delete:",
                      disabled=not sure, on_click=_remove_fund, args=(fund, msg_key))


# ── Value & returns ───────────────────────────────────────────────────────────
# Everything else on this tab is derived from transactions, which only ever say
# how much money went IN. This is the one place the app can learn what the money
# is now WORTH, and it has to ask: most banks report
# contributions without a unit quantity attached, so there is no
# honest way to derive the value automatically. See valuation.py.
#
def _read_statements():
    """Callback for the statement upload: parse each file, keep the values for
    review and move the month picker to the latest statement's month. Statements
    from several months fill each month in turn. Nothing is saved."""
    ups = st.session_state.get("val_pdf") or []
    st.session_state.pop("val_import", None)
    if not ups:
        return
    parsed, errors = [], []
    for up in ups:
        try:
            doc = parse_statement(up.getvalue())
        except ValueError as e:
            errors.append(f"{up.name}: {e}")
            continue
        values, unmatched, learn = match_funds(doc["positions"], _detect_investment_fund,
                                               FUND_ISINS, doc["broker"])
        parsed.append(dict(doc, values=values, unmatched=unmatched, learn=learn, file=up.name,
                           id=up.file_id))
    parsed.sort(key=lambda d: d["date"])
    st.session_state.val_import = {"errors": errors, "docs": parsed,
                                   "months": sorted({d["date"].strftime("%Y-%m") for d in parsed})}
    if parsed:
        st.session_state.val_month = parsed[-1]["date"].strftime("%Y-%m")


# A fragment because entering values is a fiddly, multi-keystroke interaction
# and it should not re-run the other six tabs on every edit.
@st.fragment
def _value_and_returns(filtered_data, fund_totals, data_key):
    snaps = load_snapshots()
    last_month, last_values = latest_snapshot(snaps)

    imp = st.session_state.get("val_import") or {}
    months_for_entry = sorted({*(snaps or {}), date.today().strftime("%Y-%m"),
                               *imp.get("months", [])}, reverse=True)
    c_sel, c_new = st.columns([2, 3])
    with c_sel:
        entry_month = st.selectbox(
            "Valuation month", months_for_entry,
            index=0, key="val_month",
            help="Record what each holding was worth at the end of this month.",
        )
    with c_new:
        st.markdown("<br>", unsafe_allow_html=True)
        st.caption(
            "Look the figures up in your bank or broker app and type them in. "
            "Pre-filled with your most recent snapshot, so usually you are only "
            "correcting the ones that moved."
        )
    st.file_uploader(
        "Fill from broker statements", type="pdf", key="val_pdf", on_change=_read_statements,
        accept_multiple_files=True,
        help="MyInvestor's \"Certificado de posiciones\" or account statement (\"Extracto\"), and "
             "Trade Republic's net worth statement. Their fund values fill the table for the "
             "statements' month; nothing is saved until you press Save. The files aren't kept.")
    for e in imp.get("errors", []):
        st.warning(e)
    if len(imp.get("months", [])) > 1:
        st.caption(f"The statements cover {', '.join(imp['months'])}. Pick each month above and save "
                   "it in turn.")

    existing = dict(snaps.get(entry_month, {}))
    seed = existing or last_values
    docs = [d for d in imp.get("docs", []) if d["date"].strftime("%Y-%m") == entry_month]
    from_pdf, stamps, learn = {}, {}, {}
    for doc in docs:
        # docs run oldest first: two statements of one fund in a month, the later wins
        for fund, value in doc["values"].items():
            from_pdf[fund] = value
            stamps[fund] = f"{doc['broker']} {doc['date']:%d %b}"
        for fund, l in doc["learn"].items():
            learn.setdefault(fund, {"isins": [], "keywords": []})
            for k in l:
                learn[fund][k] += l[k]
        # a position no fund claims: let the user say which fund it is, and
        # remember its ISIN and name for next time
        for p in doc["unmatched"]:
            pick = st.selectbox(
                f"{p['name']} ({p['isin']}, €{p['value']:,.2f}) from {doc['file']} matches none of "
                "your funds. Which fund is it?", ["Leave it out", *(f for f in fund_totals if f in INVESTMENT_FUNDS)],
                key=f"val_pick_{doc['file']}_{p['isin']}_{p['name']}")
            if pick in fund_totals:
                from_pdf[pick] = round(from_pdf.get(pick, 0.0) + p["value"], 2)
                stamps[pick] = f"{doc['broker']} {doc['date']:%d %b}"
                l = learn.setdefault(pick, {"isins": [], "keywords": []})
                l["isins"].append(p["isin"])
                l["keywords"].append(p["name"])
    older = "Saved for this month" if existing else (f"Previous snapshot ({last_month})" if last_month else "")
    rows = [{"Fund": name,
             "Contributed (€)": round(amount, 2),
             "Value (€)": round(float(from_pdf.get(name, seed.get(name, 0.0))), 2),
             "From": stamps[name] if name in from_pdf else (older if seed.get(name) else "")}
            for name, amount in fund_totals.items()]
    if not rows:
        st.caption("No investment transactions in range.")
        return

    if from_pdf:
        missing = [n for n in from_pdf if n not in fund_totals]
        st.info(
            f"Filled {len(from_pdf)} fund(s) from {', '.join(dict.fromkeys(d['file'] for d in docs))}. "
            "Holdings the statements don't cover keep their older value, so update those by "
            "hand before saving." + (f" Not in the table (no contributions in the selected range): "
                                    f"{', '.join(missing)}." if missing else ""))

    edited = st.data_editor(
        pd.DataFrame(rows),
        hide_index=True, width="stretch",
        # a new key per month and statement, so the table refills instead of
        # keeping edits made to a different month's values
        key=f"val_editor_{entry_month}_{hash(tuple(sorted(from_pdf.items())))}",
        column_config={
            "Fund": st.column_config.TextColumn(disabled=True),
            "From": st.column_config.TextColumn(
                disabled=True, help="Where the value comes from. Rows not from the statement "
                                    "still hold an older value."),
            "Contributed (€)": st.column_config.NumberColumn(
                disabled=True, format="€%.2f",
                help="What you paid in — from your transactions."),
            "Value (€)": st.column_config.NumberColumn(
                # step MUST be 0.01, not a "nice" increment: Streamlit validates
                # typed entries against the step, so step=10 silently refuses
                # anything that isn't a multiple of ten — you simply cannot type
                # the cents off a real balance.
                min_value=0.0, step=0.01, format="€%.2f",
                help="What it is worth now. Leave 0 to omit a holding."),
        },
    )

    b1, b2, _ = st.columns([1, 1, 3])
    with b1:
        if st.button("💾 Save valuation", width="stretch", key="val_save"):
            save_snapshot(entry_month,
                          {r["Fund"]: r["Value (€)"] for _, r in edited.iterrows()})
            st.session_state.pop("val_import", None)
            # what the statements taught: ISINs of funds matched by name, new
            # names of funds matched by ISIN, so renamed funds keep matching
            if any([link_fund(f, l["keywords"], l["isins"]) for f, l in learn.items()]):
                st.cache_data.clear()
                st.toast("Remembered new ISINs or fund names from the statements.")
            st.success(f"Saved valuation for {entry_month}.")
            # App-scoped on purpose: the current-value donut in the Allocation
            # section below reads VALUES_KEY, which is computed at script level
            # and would not be refreshed by a fragment-only rerun.
            st.rerun()
    with b2:
        if existing and st.button("🗑 Delete", width="stretch", key="val_del"):
            delete_snapshot(entry_month)
            st.rerun()

    res = compute_returns(filtered_data, _detect_investment_fund)
    if not res["month"]:
        st.info(
            "No valuation recorded yet. Fill in the **Value (€)** column above and "
            "save — returns, and the difference between what you put in and what "
            "it is worth, appear here once there is something to compare against."
        )
        return

    tot = res["totals"]
    st.markdown(
        f'<div class="section-title">Returns · valued {res["month"]}</div>',
        unsafe_allow_html=True)
    r1, r2, r3, r4 = st.columns(4)
    gain_cls = "positive" if tot["gain"] >= 0 else "negative"
    # Sign goes OUTSIDE the euro sign: formatting a negative straight into
    # f"€{gain:,.0f}" yields "€-18,466", which reads as a currency oddity rather
    # than as a loss.
    sign = "+" if tot["gain"] >= 0 else "−"
    with r1:
        st.markdown(f'<div class="fin-card"><h4>Contributed</h4>'
                    f'<div class="val neutral">€{tot["contributed"]:,.0f}</div></div>',
                    unsafe_allow_html=True)
    with r2:
        st.markdown(f'<div class="fin-card"><h4>Current value</h4>'
                    f'<div class="val neutral">€{tot["value"]:,.0f}</div></div>',
                    unsafe_allow_html=True)
    with r3:
        pct = f'{tot["simple_return"]*100:+.1f}%' if tot["simple_return"] is not None else "—"
        st.markdown(f'<div class="fin-card"><h4>Gain / loss</h4>'
                    f'<div class="val {gain_cls}">{sign}€{abs(tot["gain"]):,.0f}</div>'
                    f'<div style="color:#8b949e;font-size:.8rem">{pct} on money in</div></div>',
                    unsafe_allow_html=True)
    with r4:
        x = tot["xirr"]
        xs = f'{x*100:+.1f}%' if x is not None else "—"
        xcls = "positive" if (x or 0) >= 0 else "negative"
        st.markdown(f'<div class="fin-card"><h4>Annualised (XIRR)</h4>'
                    f'<div class="val {xcls}">{xs}</div>'
                    f'<div style="color:#8b949e;font-size:.8rem">money-weighted</div></div>',
                    unsafe_allow_html=True)

    st.caption(
        "**Gain / loss** divides the total gain by everything you have paid in, as "
        "though every euro had been invested for the same length of time — it "
        "hasn't. **XIRR** is the annual rate that makes your actual dated "
        "contributions balance against today's value, so money added recently is "
        "not credited with returns it was never there to earn. When the two "
        "disagree, XIRR is the one to trust."
    )

    detail = [{
        "Fund": f["fund"],
        "Contributed (€)": f["contributed"],
        "Value (€)": f["value"],
        "Gain (€)": f["gain"],
        "Return": (f"{f['simple_return']*100:+.1f}%"
                   if f["simple_return"] is not None else "—"),
        "Annualised": (f"{f['xirr']*100:+.1f}%" if f["xirr"] is not None else "—"),
    } for f in res["funds"] if f["contributed"] or f["value"]]
    st.dataframe(
        pd.DataFrame(detail), hide_index=True, width="stretch",
        column_config={
            "Contributed (€)": st.column_config.NumberColumn(format="€%.2f"),
            "Value (€)":       st.column_config.NumberColumn(format="€%.2f"),
            "Gain (€)":        st.column_config.NumberColumn(format="€%.2f"),
        },
    )

    spec = _cached_value_timeline_spec(filtered_data, data_key, file_stamp(VALUES_FILE))
    if spec:
        st.vega_lite_chart(spec=spec, theme=None, width="stretch")
        st.caption(
            "The filled area is what you have paid in, known for every month. The "
            "line is what it was worth, drawn only where you recorded a snapshot — "
            "gaps are months you didn't measure, not months nothing happened. The "
            "distance between the two is your gain."
        )

    # One fund at a time: the chart above needs every holding valued in a
    # month, so a statement that covers one fund (BBVA's quarterly ones) only
    # shows up here.
    snaps = load_snapshots()
    valued = sorted({f for v in snaps.values() for f in v},
                    key=lambda f: -sum(1 for v in snaps.values() if f in v))
    if valued:
        fund = st.selectbox("One fund over time", valued, key="val_fund",
                            format_func=lambda f: f"{f} · {sum(1 for v in snaps.values() if f in v)} "
                                                  "valuation(s)")
        spec = _cached_fund_timeline_spec(filtered_data, data_key, file_stamp(VALUES_FILE), fund)
        if spec:
            st.vega_lite_chart(spec=spec, theme=None, width="stretch")

    unvalued = [f["fund"] for f in res["funds"] if f["contributed"] > 0 and not f["valued"]]
    if unvalued:
        st.caption("⚠️ Not valued in this snapshot, so excluded from the totals above: "
                   + ", ".join(unvalued))


def render(ctx):
    if st.session_state["stage"] in ("preview", "categorizing"):
        st.info("Finish importing on **📥 Add New Month** to see the updated analysis here.")
    elif not ctx.rows:
        st.info("No data yet. Go to **📥 Add New Month** to import your first file.")
    else:
        d = ctx.d
        if d.get("total_invested", 0) <= 0:
            st.info("No investment transactions found in the selected period.")
        else:
            period = f"{d['all_months_str'][0]} → {d['all_months_str'][-1]}" if d["all_months_str"] else ""
            st.markdown('<div class="section-title">Summary · ' + period + '</div>', unsafe_allow_html=True)

            i1, i2, i3 = st.columns(3)
            with i1:
                st.markdown(f'''<div class="fin-card"><h4>Total invested</h4><div class="val neutral">€{d["total_invested"]:,.0f}</div></div>''', unsafe_allow_html=True)
            with i2:
                n_positions = len(d["fund_names"])
                st.markdown(f'''<div class="fin-card"><h4>Fund × bank positions</h4><div class="val neutral">{n_positions}</div></div>''', unsafe_allow_html=True)
            with i3:
                st.markdown(f'''<div class="fin-card"><h4>% of net worth</h4><div class="val neutral">{d["invested_pct"]:.1f}%</div></div>''', unsafe_allow_html=True)

            _unmatched_investments(ctx.rows)
            _edit_funds()

            st.markdown('<div class="section-title">Value &amp; returns</div>', unsafe_allow_html=True)
            _value_and_returns(ctx.rows, d["fund_totals"], ctx.data_key)

            st.markdown('<div class="section-title">Allocation</div>', unsafe_allow_html=True)
            st.caption(
                "Hover any slice for its exact amount and share · click a legend "
                "entry to pick that holding out of the ring."
            )
            _dn = _cached_donut_specs(ctx.rows, ctx.data_key, ctx.class_key,
                                      ctx.start_month, ctx.end_month)

            def _title(container, text):
                container.markdown(f'<div class="chart-title">{text}</div>',
                                   unsafe_allow_html=True)

            def _donut_panel(key, container, text):
                spec = _dn.get(key)
                if spec:
                    _title(container, text)
                    container.vega_lite_chart(spec=spec, theme=None, width="stretch")

            # Two rows, read top-to-bottom as one comparison: what you PAID IN
            # on the first row, what it is WORTH on the second. Keeping fund and
            # asset class side by side within each row means the two questions
            # ("which holding?" and "which kind of asset?") are answered on the
            # same footing at the same moment.
            _r1c1, _r1c2 = st.columns(2)
            _donut_panel("fund", _r1c1, "By fund — contributed")
            _donut_panel("account", _r1c2, "By account — contributed")

            _val_donut = _cached_value_donut_spec(
                ctx.rows, ctx.data_key, ctx.values_key, ctx.start_month, ctx.end_month)
            _ac_value = _cached_asset_class_value_spec(
                ctx.rows, ctx.data_key, ctx.class_key, ctx.values_key, ctx.start_month, ctx.end_month)

            _r2c1, _r2c2 = st.columns(2)
            if _val_donut:
                _title(_r2c1, "By fund — current value")
                _r2c1.vega_lite_chart(spec=_val_donut, theme=None, width="stretch")
                _r2c1.caption(
                    "**▲▼ %** is the fund's return on what you paid into it. "
                    "**↗↘ pp** is how its share of the ring has shifted against "
                    "the contributions ring above, in percentage points. The two "
                    "can point opposite ways — a fund can make money and still "
                    "lose share if the rest grew faster."
                )
            else:
                _r2c1.caption(
                    "Record a valuation under **Value & returns** above to see "
                    "the same split weighted by current value."
                )

            if _ac_value:
                _title(_r2c2, "By asset class — current value")
                # Value-weighted once a valuation exists: a contributions-based
                # split can't move unless you buy something, so it never shows
                # the drift that actually changes your exposure.
                _r2c2.vega_lite_chart(spec=_ac_value, theme=None, width="stretch")
                _r2c2.caption(
                    "Same two markers, per asset class: **▲▼ %** is the return, "
                    "**↗↘ pp** the drift in its share of the portfolio. This is "
                    "the ring that moves as markets move, not only when you buy."
                )
            else:
                _donut_panel("asset_class", _r2c2, "By asset class — contributed")
                _r2c2.caption(
                    "Weighted by contributions. Record a valuation under "
                    "**Value & returns** above and this switches to your real, "
                    "current asset mix."
                )

            st.markdown('<div class="section-title">Allocation over time</div>', unsafe_allow_html=True)
            st.caption(
                "Shows your complete history, for whichever accounts are selected — "
                "not affected by the Period filter above, same as the Net Worth tab."
            )
            _allocation_over_time(ctx.rows, ctx.data_key, ctx.class_key)

            st.markdown('<div class="section-title">Detail by fund</div>', unsafe_allow_html=True)
            rows = []
            for f, acc, ac, it, amt, n, fd, ld in zip(
                d["fund_names"], d["fund_accounts"], d["fund_asset_classes"], d["fund_interest_types"],
                d["fund_amounts"], d["fund_txn_counts"], d["fund_first_dates"], d["fund_last_dates"],
            ):
                rows.append({
                    "Fund":            f,
                    "Bank":            acc,
                    "Asset class":     ac,
                    "Interest type":   it or "—",
                    "Total (€)":       amt,
                    "% of portfolio":  amt / d["total_invested"] * 100 if d["total_invested"] else 0,
                    "Contributions":   n,
                    "First":           fd.strftime("%Y-%m-%d") if fd else "",
                    "Last":            ld.strftime("%Y-%m-%d") if ld else "",
                })
            st.dataframe(
                pd.DataFrame(rows).style.format({
                    "Total (€)":      "€{:,.2f}",
                    "% of portfolio": "{:.1f}%",
                }),
                hide_index=True, width="stretch",
            )

            if "Unspecified" in d["asset_class_totals"]:
                st.caption(
                    "ℹ️ **Unspecified** = not classified yet. Use the form below to set it "
                    "yourself — for a generic bank export (e.g. BBVA's 'Contributions to "
                    "investment funds', or MyInvestor's automatic portfolio top-ups) the "
                    "program can't tell Fixed income from Equity on its own."
                )

            # ── Manual classification ─────────────────────────────────────────
            st.markdown('<div class="section-title">Classify a fund</div>', unsafe_allow_html=True)
            st.caption(
                "Override the auto-detected asset class for a fund (and, for Fixed income, "
                "its interest type). Saved permanently — applies to all its transactions, "
                "past and future."
            )
            unique_funds = sorted(set(d["fund_names"]))
            fc1, fc2, fc3, fc4 = st.columns([2, 1.4, 1.2, 0.8])
            with fc1:
                sel_fund = st.selectbox("Fund", unique_funds, key="inv_class_fund")
            cur_default = "Unspecified"
            for f, ac in zip(d["fund_names"], d["fund_asset_classes"]):
                if f == sel_fund:
                    cur_default = ac
                    break
            cur_ac, cur_it = get_classification(sel_fund, default_asset_class=cur_default)
            with fc2:
                sel_ac = st.selectbox(
                    "Asset class", ASSET_CLASSES,
                    index=ASSET_CLASSES.index(cur_ac) if cur_ac in ASSET_CLASSES else 0,
                    key="inv_class_asset",
                )
            with fc3:
                sel_it = None
                if sel_ac == "Fixed income":
                    sel_it = st.selectbox(
                        "Interest type", INTEREST_TYPES,
                        index=INTEREST_TYPES.index(cur_it) if cur_it in INTEREST_TYPES else 0,
                        key="inv_class_interest",
                    )
                else:
                    st.markdown("<br>", unsafe_allow_html=True)
                    st.caption("(only for Fixed income)")
            with fc4:
                st.markdown("<br>", unsafe_allow_html=True)
                if st.button("💾 Save", width="stretch", key="inv_class_save"):
                    set_classification(sel_fund, sel_ac, sel_it)
                    st.success(f"Saved: {sel_fund} → {sel_ac}" + (f" ({sel_it})" if sel_it else ""))
                    st.rerun()
