"""
add_month.py — Import a bank file, or add one transaction by hand.
"""

import json
import tempfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

import finance.banklink as bl
from finance.auto_parser import detect_and_parse, reparse
from finance.categories import load_categories
from finance.categorizer import find_category, load_known_merchants, save_known_merchants
from finance.self_transfer import find_transfers
from finance.storage import (
    GLOBAL_FILE, group_key, save_to_global, transaction_rows, update_categories,
)


# ── Connect a bank directly ───────────────────────────────────────────────────
# Synced transactions are handed to the SAME parser as an uploaded file and land
# in the same review flow. They are never written to gastos_global.xlsx without
# passing under your eyes first, and duplicate detection means re-syncing a
# period you already have adds nothing.
@st.fragment
def _bank_link_section():
    with st.expander("🏦  Connect a bank (sync instead of uploading)",
                     expanded=False):
        if not bl.has_secrets():
            st.markdown(
                "Transactions can be pulled straight from your bank through "
                "**GoCardless Bank Account Data**, the bank's own open-banking "
                "interface. Your banking password is never involved: you sign in "
                "on your bank's own site and it hands back a token."
            )
            st.markdown(
                "1. Create a free account at **bankaccountdata.gocardless.com**\n"
                "2. Copy your *Secret ID* and *Secret Key* from the user secrets page\n"
                "3. Paste them below — they are written to "
                f"`{bl.SECRETS_FILE.name}` on this computer and never leave it"
            )
            with st.form("gc_keys"):
                sid = st.text_input("Secret ID", type="password")
                skey = st.text_input("Secret Key", type="password")
                if st.form_submit_button("Save keys") and sid.strip() and skey.strip():
                    bl.SECRETS_FILE.write_text(json.dumps(
                        {"secret_id": sid.strip(), "secret_key": skey.strip()},
                        indent=2), encoding="utf-8")
                    st.success(f"Saved to {bl.SECRETS_FILE.name}. "
                               "Add it to .gitignore if this folder is a git repo.")
                    st.rerun(scope="fragment")
            return

        try:
            conns = bl.connections()
        except bl.BankLinkError as exc:
            st.error(str(exc))
            return

        for c in conns:
            cols = st.columns([3, 2, 1, 1])
            with cols[0]:
                st.markdown(f"**{c.get('source') or 'Bank'}** · "
                            f"`{c.get('institution_id', '')[:28]}`")
            with cols[1]:
                if c.get("error"):
                    st.markdown(f":red[{c['error'][:60]}]")
                elif c.get("status") != "LN":
                    st.markdown(":orange[authorisation not finished]")
                elif c.get("expires_in") is not None and c["expires_in"] <= 0:
                    st.markdown(":red[consent expired — link again]")
                elif c.get("expires_in") is not None:
                    st.markdown(f"{len(c['accounts'])} account(s) · "
                                f"{c['expires_in']} days left")
                else:
                    st.markdown(f"{len(c['accounts'])} account(s)")
            with cols[2]:
                if st.button("Sync", key=f"sync_{c['id']}"):
                    _run_sync(c)
            with cols[3]:
                if st.button("Forget", key=f"forget_{c['id']}"):
                    bl.forget_link(c["id"])
                    st.rerun(scope="fragment")

        st.markdown("---")
        if st.button("＋ Link a bank", key="gc_new"):
            st.session_state["gc_picking"] = True
        if st.session_state.get("gc_picking"):
            try:
                inst = bl.institutions("es")
            except bl.BankLinkError as exc:
                st.error(str(exc)); return
            names = {f"{i['name']}": i for i in inst}
            pick = st.selectbox("Which bank?", sorted(names), key="gc_inst")
            label = st.text_input(
                "Save its transactions under which account name?",
                value="BBVA", key="gc_label",
                help="Use the same label you already use for this bank — "
                     "'BBVA', 'MyInvestor' — so synced rows sit alongside the "
                     "ones you imported by hand.")
            if st.button("Get authorisation link", key="gc_go"):
                try:
                    link = bl.start_link(names[pick]["id"])
                except bl.BankLinkError as exc:
                    st.error(str(exc)); return
                bl.remember_link(link, label.strip() or "Bank")
                st.session_state["gc_picking"] = False
                st.success("Link created.")
                st.markdown(
                    f"**[Open this link to authorise with your bank]({link['link']})** "
                    "— you'll sign in on the bank's own site. Come back here and "
                    "press Sync once it's done."
                )


def _run_sync(conn):
    """Fetch, then hand off to the normal import flow rather than saving."""
    since = (date.today() - timedelta(days=bl.DEFAULT_HISTORY_DAYS)).isoformat()
    try:
        with st.spinner(f"Fetching from {conn.get('source')}…"):
            result = bl.sync(conn["id"], date_from=since)
    except bl.BankLinkError as exc:
        st.error(str(exc))
        return
    for e in result.get("errors", []):
        st.warning(e)
    if not result["rows"]:
        st.info("The bank returned no transactions for this period.")
        return
    tmp = Path(tempfile.gettempdir()) / f"bank_sync_{conn['id'][:8]}.csv"
    bl.to_csv(result["rows"], tmp)
    try:
        parsed = detect_and_parse(str(tmp))
    except Exception as exc:
        st.error(f"Could not read the synced data: {exc}")
        return
    st.session_state["parse_result"] = parsed
    d = parsed["detected"]
    st.session_state["override_date"]   = d["date_col"]
    st.session_state["override_amount"] = d["amount_col"]
    st.session_state["override_desc"]   = d["desc_col"]
    st.session_state["override_desc2"]  = d["desc2_col"]
    st.session_state["source"] = result["source"]
    st.session_state["stage"] = "preview"
    st.rerun()


def _transfers_found(halves):
    st.markdown('<div class="section-title">Transfers between your accounts</div>',
                unsafe_allow_html=True)
    st.caption("The same amount left one account and arrived in another within a few days, so "
               "these were set to Self-transfer. If one is a coincidence, change its category "
               "in the table below.")
    st.dataframe(
        pd.DataFrame([{"Date": day, "Amount (€)": amount, "Description": text,
                       "Other half": f"{half[0]:%d %b %Y} · {half[4]} · {half[2]}",
                       "Saved as": half[3]}
                      for (day, amount, text), half in halves.items()])
        .style.format({"Amount (€)": "{:+,.2f}"}),
        hide_index=True, width="stretch")


def _mark_as_transfer(halves):
    """Set saved transactions to Self-transfer, finding each one's current row."""
    wanted = Counter(group_key(h) for h in halves)
    updates = []
    for t in transaction_rows(GLOBAL_FILE):
        key = (t["Date"], round(t["Amount"], 2), t["Description"].strip().lower(), t["Source"].strip())
        if wanted[key] and t["Category"] != "Self-transfer":
            wanted[key] -= 1
            updates.append({"row": t["row"], "category": "Self-transfer",
                            "expect": {k: t[k] for k in ("Date", "Amount", "Description")}})
    update_categories(updates, GLOBAL_FILE)


def render(ctx):

    # ── UPLOAD ────────────────────────────────────────────────────────────────
    if st.session_state["stage"] == "upload":
        _bank_link_section()

        st.markdown('<div class="section-title">Upload bank export</div>', unsafe_allow_html=True)
        st.markdown("Upload any bank file — the format is detected automatically. No need to specify the bank.")

        uploaded = st.file_uploader(
            "Bank file (.xlsx, .xls, .csv, .pdf)",
            type=["xlsx", "xls", "csv", "pdf"],
        )

        # ── MANUAL SINGLE TRANSACTION ────────────────────────────────────────
        # For a one-off you don't want to wait to show up in a bank export —
        # goes through the exact same save_to_global() as a file import, so
        # it gets the same duplicate check and lands in the same place.
        with st.expander("✏️  Or add a single transaction manually", expanded=False):
            known_sources = list(ctx.sources)
            with st.form("manual_txn_form", clear_on_submit=True):
                mc1, mc2 = st.columns(2)
                with mc1:
                    m_date   = st.date_input("Date", value=date.today())
                    m_amount = st.number_input(
                        "Amount (€) — negative for an expense, positive for income",
                        value=0.0, step=1.0, format="%.2f",
                    )
                with mc2:
                    account_options = known_sources + ["Other…"]
                    m_source_sel = st.selectbox("Account", account_options, index=0 if known_sources else 0)
                    m_source = (
                        st.text_input("New account name", placeholder='e.g. "BBVA"')
                        if m_source_sel == "Other…" else m_source_sel
                    )
                    m_category = st.selectbox("Category", load_categories())
                m_desc = st.text_input("Description", placeholder="e.g. Cena con amigos")
                m_repeat = st.checkbox(
                    "Add it even if an identical transaction is already saved",
                    help="For a real repeat, like a second identical bus fare the same day.")
                submitted = st.form_submit_button("💾  Add transaction")

                if submitted:
                    if m_amount == 0:
                        st.warning("Amount can't be zero.")
                    elif not m_desc.strip():
                        st.warning("Please add a short description.")
                    elif not m_source.strip():
                        st.warning("Please choose or type an account.")
                    else:
                        row = pd.DataFrame([{
                            "Date": m_date.strftime("%Y-%m-%d"),
                            "Amount": float(m_amount),
                            "Description": m_desc.strip(),
                            "Category": m_category,
                        }])
                        n = save_to_global(row, source=m_source.strip(),
                                           allow_repeats=m_repeat)
                        if n:
                            st.success(f"✅ Added: {m_date.strftime('%Y-%m-%d')} · €{m_amount:,.2f} · {m_desc.strip()} · {m_source.strip()}")
                        else:
                            st.info(
                                "This looks like it's already in your data (same date, amount, "
                                "description and account) — nothing added. Tick the box "
                                "above if it is a separate purchase."
                            )

        if uploaded:
            suffix = Path(uploaded.name).suffix
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(uploaded.read())
                tmp_path = tmp.name

            with st.spinner("Detecting file structure…"):
                try:
                    result = detect_and_parse(tmp_path)
                    st.session_state["parse_result"] = result
                    # Pre-fill overrides with detected values
                    d = result["detected"]
                    st.session_state["override_date"]   = d["date_col"]
                    st.session_state["override_amount"] = d["amount_col"]
                    st.session_state["override_desc"]   = d["desc_col"]
                    st.session_state["override_desc2"]  = d["desc2_col"]
                    st.session_state["stage"] = "preview"
                    st.rerun()
                except Exception as e:
                    st.error(f"Could not parse file: {e}")

    # ── PREVIEW ───────────────────────────────────────────────────────────────
    elif st.session_state["stage"] == "preview":
        result = st.session_state["parse_result"]
        conf   = result["confidence"]
        det    = result["detected"]
        cols   = result["all_columns"]
        raw_df = result["raw_df"]

        st.markdown('<div class="section-title">Auto-detected structure</div>', unsafe_allow_html=True)

        # Confidence badge
        if conf >= 0.7:
            badge = f'<span class="conf-high">● High confidence ({conf:.0%})</span>'
        elif conf >= 0.45:
            badge = f'<span class="conf-med">● Medium confidence ({conf:.0%})</span>'
        else:
            badge = f'<span class="conf-low">● Low confidence ({conf:.0%}) — please verify the columns below</span>'
        st.markdown(badge, unsafe_allow_html=True)

        st.markdown(f"**{result['n_ok']} transactions** parsed from `{len(raw_df)}` rows.")

        # Column selectors
        col_a, col_b, col_c, col_d = st.columns(4)
        with col_a:
            st.session_state["override_date"] = st.selectbox(
                "Date column", cols,
                index=cols.index(det["date_col"]) if det["date_col"] in cols else 0,
            )
        with col_b:
            st.session_state["override_amount"] = st.selectbox(
                "Amount column", cols,
                index=cols.index(det["amount_col"]) if det["amount_col"] in cols else 0,
            )
        with col_c:
            st.session_state["override_desc"] = st.selectbox(
                "Description column", cols,
                index=cols.index(det["desc_col"]) if det["desc_col"] in cols else 0,
            )
        with col_d:
            none_opt = ["(none)"] + cols
            default_d2 = det["desc2_col"] if det["desc2_col"] else "(none)"
            sel_d2 = st.selectbox(
                "2nd description (optional)", none_opt,
                index=none_opt.index(default_d2) if default_d2 in none_opt else 0,
            )
            st.session_state["override_desc2"] = None if sel_d2 == "(none)" else sel_d2

        # Live preview with selected columns
        preview_rows = reparse(
            raw_df,
            st.session_state["override_date"],
            st.session_state["override_amount"],
            st.session_state["override_desc"],
            st.session_state["override_desc2"],
        )
        if preview_rows:
            st.dataframe(pd.DataFrame(preview_rows[:6]), hide_index=True, width="stretch")
        else:
            st.warning("No rows could be parsed with these column selections.")

        st.markdown("")
        src_col, btn_col, back_col = st.columns([3, 2, 1])
        with src_col:
            st.session_state["source"] = st.text_input(
                "Account label (saved in Excel)",
                value=st.session_state.get("source", ""),
                placeholder='e.g. "BBVA", "MyInvestor"',
            )
        with btn_col:
            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("✓  Looks good — start categorising", width="stretch"):
                if not st.session_state["source"].strip():
                    st.warning("Please enter an account label.")
                elif not preview_rows:
                    st.error("No rows could be parsed. Adjust the column selections.")
                else:
                    known = load_known_merchants()
                    st.session_state["known_snapshot"] = dict(known)
                    guesses = [{**row, "category": find_category(row["description"], known)}
                               for row in preview_rows]
                    transfers = find_transfers(guesses, st.session_state["source"].strip(),
                                               ctx.all_rows)
                    categorized, pending = [], []
                    for i, (row, guess) in enumerate(zip(preview_rows, guesses)):
                        if i in transfers:
                            categorized.append({**row, "category": "Self-transfer",
                                                "other_half": transfers[i]})
                        elif guess["category"]:
                            categorized.append(guess)
                        else:
                            pending.append(row)
                    st.session_state["categorized"] = categorized
                    st.session_state["pending"]     = pending
                    st.session_state["cat_index"]   = 0
                    st.session_state["auto_count"]  = len(categorized)
                    st.session_state["stage"]       = "categorizing" if pending else "review"
                    st.rerun()
        with back_col:
            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("← Back", width="stretch"):
                st.session_state["stage"] = "upload"
                st.session_state["parse_result"] = None
                st.rerun()

    # ── CATEGORISING ──────────────────────────────────────────────────────────
    elif st.session_state["stage"] == "categorizing":
        pending = st.session_state["pending"]
        idx     = st.session_state["cat_index"]
        CATEGORIES = load_categories()

        if idx >= len(pending):
            st.session_state["stage"] = "review"
            st.rerun()

        row   = pending[idx]
        total = len(pending)
        auto  = st.session_state["auto_count"]

        st.progress(idx / total if total else 1.0,
                    text=f"Categorising unknowns · {idx}/{total}")

        colour = "#3fb950" if row["amount"] >= 0 else "#ff7b72"
        sign   = "+" if row["amount"] >= 0 else ""
        st.markdown(f"""
        <div class="txn-card">
            <div class="txn-desc">{row['description']}</div>
            <div class="txn-meta">{row['date']} &nbsp;·&nbsp;
            <span style="color:{colour}">{sign}{abs(row['amount']):,.2f} €</span></div>
        </div>
        """, unsafe_allow_html=True)

        col_cat, col_kw = st.columns([2, 1])
        with col_cat:
            chosen = st.selectbox("Category", CATEGORIES, key=f"cat_{idx}")
        with col_kw:
            kw = st.text_input("Keyword to remember (optional)",
                               placeholder="e.g. voltio", key=f"kw_{idx}").strip().lower()

        c1, c2, c3 = st.columns([2, 1, 1])
        with c1:
            if st.button("✓  Confirm & next", width="stretch"):
                pending_before = list(pending)   # snapshot for ← Back
                n_auto_resolved = 0
                st.session_state["categorized"].append({**row, "category": chosen, "keyword": kw or None})

                if kw:
                    known = load_known_merchants()
                    known[kw] = chosen
                    save_known_merchants(known)
                    st.session_state["known_snapshot"][kw] = chosen

                    # The whole "pending" queue was split off at the start of
                    # this import, using the merchants known back then. If the
                    # same merchant shows up again later in this same file, it
                    # was already sitting in "pending" and would ask again —
                    # even though you just taught it. Re-check the rest of the
                    # queue now and auto-resolve anything that newly matches.
                    remaining     = st.session_state["pending"][idx + 1:]
                    still_pending = []
                    for r in remaining:
                        c = find_category(r["description"], st.session_state["known_snapshot"])
                        if c:
                            st.session_state["categorized"].append({**r, "category": c, "keyword": None})
                            n_auto_resolved += 1
                        else:
                            still_pending.append(r)
                    st.session_state["auto_count"] += n_auto_resolved
                    st.session_state["pending"] = pending[:idx + 1] + still_pending

                st.session_state["confirm_batches"].append({
                    "count": 1 + n_auto_resolved,
                    "n_auto": n_auto_resolved,
                    "pending_before": pending_before,
                    "keyword": kw or None,
                })
                st.session_state["cat_index"] += 1
                st.rerun()
        with c2:
            if st.button("Skip → Other", width="stretch"):
                st.session_state["categorized"].append({**row, "category": "Other", "keyword": None})
                st.session_state["confirm_batches"].append({
                    "count": 1, "n_auto": 0,
                    "pending_before": list(pending), "keyword": None,
                })
                st.session_state["cat_index"] += 1
                st.rerun()
        with c3:
            if idx > 0 and st.button("← Back", width="stretch"):
                batch = st.session_state["confirm_batches"].pop()
                n = batch["count"]
                # The manually-confirmed row is always first in the batch;
                # any rows after it were auto-resolved as a side effect.
                undone = st.session_state["categorized"][-n:]
                st.session_state["categorized"] = st.session_state["categorized"][:-n]
                st.session_state["pending"] = batch["pending_before"]
                if batch["n_auto"]:
                    st.session_state["auto_count"] -= batch["n_auto"]
                kw_to_forget = batch["keyword"] or undone[0].get("keyword")
                if kw_to_forget:
                    known = load_known_merchants()
                    known.pop(kw_to_forget, None)
                    save_known_merchants(known)
                    st.session_state["known_snapshot"].pop(kw_to_forget, None)
                st.session_state["cat_index"] -= 1
                st.rerun()

        st.caption(f"Auto: {auto}  ·  Answered: {idx}  ·  Remaining: {total - idx}")

    # ── REVIEW ────────────────────────────────────────────────────────────────
    if st.session_state["stage"] in ("review", "done"):
        CATEGORIES = load_categories()
        cats = st.session_state["categorized"]
        df = pd.DataFrame([{
            "Date": r["date"], "Amount": r["amount"],
            "Description": r["description"], "Category": r["category"],
        } for r in cats]).sort_values("Date", ascending=False).reset_index(drop=True)

        c1, c2, c3 = st.columns(3)
        n_auto = st.session_state["auto_count"]
        with c1:
            st.markdown(f'<div class="fin-card"><h4>Total</h4><div class="val neutral">{len(df)}</div></div>', unsafe_allow_html=True)
        with c2:
            st.markdown(f'<div class="fin-card"><h4>Auto-categorised</h4><div class="val positive">{n_auto}</div></div>', unsafe_allow_html=True)
        with c3:
            st.markdown(f'<div class="fin-card"><h4>Manual</h4><div class="val">{len(df)-n_auto}</div></div>', unsafe_allow_html=True)

        halves = {(r["date"], r["amount"], r["description"]): r["other_half"]
                  for r in cats if r.get("other_half")}
        if halves:
            _transfers_found(halves)

        st.markdown('<div class="section-title">Review — edit if needed</div>', unsafe_allow_html=True)
        edited = st.data_editor(
            df,
            column_config={
                "Date":        st.column_config.TextColumn("Date", width="small"),
                "Amount":      st.column_config.NumberColumn("Amount", format="€%.2f"),
                "Description": st.column_config.TextColumn("Description", width="large"),
                "Category":    st.column_config.SelectboxColumn("Category", options=CATEGORIES),
            },
            hide_index=True, width="stretch", num_rows="fixed",
        )

        if st.session_state["stage"] == "review":
            # Only the ones you left as a transfer, and whose saved half isn't one yet.
            to_fix = [half for (day, amount, text), half in halves.items()
                      if half[3] != "Self-transfer" and (
                          (edited["Date"] == day) & (edited["Amount"] == amount)
                          & (edited["Description"] == text)
                          & (edited["Category"] == "Self-transfer")).any()]
            fix = bool(to_fix) and st.checkbox(
                f"Also change the {len(to_fix)} saved other half/halves to Self-transfer",
                help="They are saved as something else, such as Income, so they would count "
                     "as money earned or spent. Your file is backed up first.")
            if st.button("💾  Save to global Excel"):
                n = save_to_global(edited, source=st.session_state["source"])
                if fix:
                    _mark_as_transfer(to_fix)
                st.session_state["last_save_added"]   = n
                st.session_state["last_save_skipped"] = len(edited) - n
                if n >= 0:
                    st.session_state["stage"] = "done"
                    st.rerun()

        if st.session_state["stage"] == "done":
            added   = st.session_state.get("last_save_added")
            skipped = st.session_state.get("last_save_skipped")
            if skipped:
                st.success(
                    f"✅ Saved. {added} new transaction(s) added, "
                    f"{skipped} already existed and were skipped as duplicates."
                )
            else:
                st.success("✅ Saved. Switch to **📊 Expense Analysis** to see the updated dashboard.")
            if st.button("↩  Import another file"):
                for k in ("stage", "raw_rows", "cat_index", "categorized",
                          "pending", "parse_result"):
                    st.session_state[k] = {"stage": "upload"}.get(k, [] if "rows" in k or k in ("pending","categorized") else (0 if k == "cat_index" else None))
                st.session_state["stage"] = "upload"
                st.rerun()
