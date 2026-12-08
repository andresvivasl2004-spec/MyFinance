"""✏️ Fix Categories tab."""

import pandas as pd
import streamlit as st

from finance.categories import load_categories
from finance.categorizer import load_known_merchants, save_known_merchants
from finance.storage import GLOBAL_FILE, transaction_rows, update_categories


# ══════════════════════════════════════════════════════════════════════════════
# TAB 7 — FIX CATEGORIES
# ══════════════════════════════════════════════════════════════════════════════
# Until now a category could only be set during import: once a transaction was
# saved, a mistake was permanent. That left every misfiling in the file forever
# — and there are real ones, from a bar payment sitting in Water to the whole
# 111-transaction "Other" pile that no keyword rule can ever reach, because the
# bank sent no description to match on.
#
# A fragment, because filtering is the main activity here and re-running the
# whole app for each keystroke would make it unusable.
@st.fragment
def _edit_section(data_key):
    st.caption(
        "Change the category of anything already saved. Edits go through the "
        "same protected write as everything else: your file is backed up first, "
        "the new version is verified before it replaces the old one, and if a "
        "row no longer matches what you edited the whole change is refused "
        "rather than applied to the wrong transaction."
    )
    rows = transaction_rows(GLOBAL_FILE)
    if not rows:
        st.info("No transactions saved yet.")
        return

    cats = load_categories()
    f1, f2, f3 = st.columns([3, 2, 2])
    with f1:
        q = st.text_input("Search description", key="edit_q",
                          placeholder="e.g. bizum, endesa, lidl")
    with f2:
        only = st.multiselect("Only these categories", sorted({r["Category"] for r in rows}),
                              key="edit_cats")
    with f3:
        order = st.selectbox("Sort by", ["Newest first", "Largest amount", "Oldest first"],
                             key="edit_sort")

    sel = rows
    if q:
        ql = q.lower()
        sel = [r for r in sel if ql in r["Description"].lower()]
    if only:
        sel = [r for r in sel if r["Category"] in only]
    sel = sorted(sel,
                 key={"Newest first": lambda r: r["Date"],
                      "Oldest first": lambda r: r["Date"],
                      "Largest amount": lambda r: -abs(r["Amount"])}[order],
                 reverse=(order == "Newest first"))

    total = sum(r["Amount"] for r in sel if r["Amount"] < 0)
    st.caption(f"{len(sel)} of {len(rows)} transactions · €{-total:,.2f} of spending"
               + ("  — showing the first 300" if len(sel) > 300 else ""))
    sel = sel[:300]
    if not sel:
        st.info("Nothing matches those filters.")
        return

    df = pd.DataFrame([{"Date": r["Date"], "Amount": r["Amount"],
                        "Description": r["Description"], "Category": r["Category"],
                        "Source": r["Source"], "_row": r["row"]} for r in sel])
    edited = st.data_editor(
        df, hide_index=True, width="stretch", key="edit_table",
        column_config={
            "Date": st.column_config.TextColumn("Date", disabled=True, width="small"),
            "Amount": st.column_config.NumberColumn("Amount", disabled=True,
                                                    format="€%.2f", width="small"),
            "Description": st.column_config.TextColumn("Description", disabled=True,
                                                       width="large"),
            "Category": st.column_config.SelectboxColumn("Category", options=cats,
                                                         required=True, width="medium"),
            "Source": st.column_config.TextColumn("Source", disabled=True, width="small"),
            "_row": None,
        },
    )

    changes = []
    for i in range(len(df)):
        before, after = df.iloc[i], edited.iloc[i]
        if str(before["Category"]) != str(after["Category"]):
            changes.append({
                "row": int(before["_row"]),
                "expect": {"Date": before["Date"], "Amount": float(before["Amount"]),
                           "Description": before["Description"]},
                "category": str(after["Category"]),
                "description": before["Description"],
            })

    if not changes:
        st.caption("Change a category above to enable saving.")
        return

    st.markdown(f"**{len(changes)} change{'' if len(changes) == 1 else 's'} pending**")
    for c in changes[:8]:
        st.markdown(
            f'<div style="padding:6px 12px;margin-bottom:4px;background:#161b22;'
            f'border:1px solid #21262d;border-left:3px solid #3fb950;border-radius:6px;'
            f'color:#c9d1d9;font-size:0.85rem">{c["description"][:52]} → '
            f'<b>{c["category"]}</b></div>', unsafe_allow_html=True)
    if len(changes) > 8:
        st.caption(f"…and {len(changes) - 8} more.")

    # Remembering the merchant is what stops the same fix being needed every
    # month. It is opt-in because it is a different, broader action than fixing
    # one row: a blank "Bizum: sent, no description" must NOT teach the
    # categoriser that every future description-less Bizum is whatever this one
    # happened to be.
    learn = st.checkbox(
        "Also remember these merchants for future imports", value=False,
        key="edit_learn",
        help="Adds each description to the known-merchants list so the next "
             "import categorises it automatically. Leave off for generic "
             "descriptions like a Bizum with no concept — they would teach the "
             "categoriser the wrong thing.")

    if st.button("💾  Save changes", type="primary", key="edit_save"):
        try:
            n = update_categories(changes, GLOBAL_FILE)
        except Exception as exc:
            st.error(f"Nothing was changed. {exc}")
            return
        if learn:
            known = load_known_merchants()
            for c in changes:
                key = c["description"].strip().lower()
                if key:
                    known[key] = c["category"]
            save_known_merchants(known)
        st.cache_data.clear()
        st.success(f"Saved {n} change{'' if n == 1 else 's'}."
                   + (" Merchants remembered for next time." if learn else ""))
        st.rerun()


def render(ctx):
    DATA_KEY = ctx.data_key
    if st.session_state["stage"] in ("preview", "categorizing"):
        st.info("Finish importing on **📥 Add New Month** before editing saved transactions.")
    else:
        st.markdown('<div class="section-title">Fix a category</div>',
                    unsafe_allow_html=True)
        _edit_section(DATA_KEY)
