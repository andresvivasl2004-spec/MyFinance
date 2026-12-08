"""⚙️ Categories tab — category list, data file summary, backups."""

import streamlit as st

from finance.categories import load_categories, add_category, delete_category, reset_to_defaults
from finance.storage import GLOBAL_FILE, describe_backups, restore_backup, BACKUP_KEEP
from ui.cache import _cached_global_summary


# ══════════════════════════════════════════════════════════════════════════════
# TAB 8 — CATEGORIES
# ══════════════════════════════════════════════════════════════════════════════
def render(ctx):
    all_data_raw = ctx.all_data_raw
    DATA_KEY = ctx.data_key
    st.markdown('<div class="section-title">Category management</div>', unsafe_allow_html=True)
    st.markdown("Add or remove spending categories. Changes take effect immediately.")

    # Add new category
    col_input, col_btn = st.columns([3, 1])
    with col_input:
        new_cat = st.text_input("New category name", placeholder='e.g. "Pets"',
                                label_visibility="collapsed")
    with col_btn:
        if st.button("＋  Add", width="stretch"):
            if new_cat.strip():
                add_category(new_cat.strip())
                st.rerun()

    st.markdown("")

    # Category list with delete buttons
    for i, cat in enumerate(load_categories()):
        col_name, col_del = st.columns([5, 1])
        with col_name:
            st.markdown(f'<div style="padding:8px 12px;background:#161b22;border:1px solid #21262d;border-radius:6px;margin-bottom:4px;color:#c9d1d9">{cat}</div>',
                        unsafe_allow_html=True)
        with col_del:
            if st.button("🗑", key=f"del_{i}_{cat}", help=f"Delete {cat}"):
                delete_category(cat)
                st.rerun()

    st.markdown("")
    if st.button("↩  Reset to defaults"):
        reset_to_defaults()
        st.rerun()

    st.markdown('<div class="section-title">Data file</div>', unsafe_allow_html=True)
    summary = _cached_global_summary(all_data_raw, DATA_KEY)
    if summary.empty:
        st.caption("No global file found yet.")
    else:
        st.dataframe(summary, hide_index=True, width="stretch")

    # ── Backups ───────────────────────────────────────────────────────────────
    # Every save copies the previous file into backups/ before touching the
    # original. Listing them here is what makes that worth doing: a bad import
    # or a mis-edit is one click away from being undone, and restoring is itself
    # backed up, so picking the wrong one is not a dead end either.
    st.markdown('<div class="section-title">Backups</div>', unsafe_allow_html=True)
    backups = describe_backups(GLOBAL_FILE)
    if not backups:
        st.caption("No backups yet — one is made automatically before each save.")
    else:
        st.caption(f"The {BACKUP_KEEP} most recent saves are kept. "
                   "Restoring first backs up the current file, so it can be undone.")
        live_rows = len(all_data_raw)
        for i, bk in enumerate(backups):
            c_when, c_rows, c_btn = st.columns([3, 2, 1])
            with c_when:
                st.markdown(
                    f'<div style="padding:8px 12px;background:#161b22;border:1px solid #21262d;'
                    f'border-radius:6px;margin-bottom:4px;color:#c9d1d9">'
                    f'{bk["when"]:%d %b %Y &nbsp;·&nbsp; %H:%M:%S}</div>',
                    unsafe_allow_html=True)
            with c_rows:
                if bk["rows"] is None:
                    txt, colour = "unreadable", "#f85149"
                else:
                    delta = bk["rows"] - live_rows
                    tail  = "same as now" if delta == 0 else f"{delta:+d} vs now"
                    txt, colour = f"{bk['rows']:,} txns · {tail}", "#8b949e"
                st.markdown(
                    f'<div style="padding:8px 4px;margin-bottom:4px;color:{colour};'
                    f'font-size:0.85rem">{txt}</div>', unsafe_allow_html=True)
            with c_btn:
                if st.button("Restore", key=f"restore_{i}",
                             disabled=bk["rows"] is None,
                             width="stretch"):
                    try:
                        n = restore_backup(bk["path"], GLOBAL_FILE)
                        st.cache_data.clear()
                        st.success(f"Restored {n:,} transactions "
                                   f"from {bk['when']:%d %b %H:%M}.")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Could not restore that backup: {exc}")
