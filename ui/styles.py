"""The app's CSS, injected once per run."""

import streamlit as st


def inject():
    # ── CSS ───────────────────────────────────────────────────────────────────────
    st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=DM+Sans:wght@300;400;500;600&display=swap');
html,body,[class*="css"]{font-family:'DM Sans',sans-serif}
[data-testid="stSidebar"]{background:#0d1117;border-right:1px solid #21262d}
[data-testid="stSidebar"] *{color:#c9d1d9!important}
[data-testid="stSidebar"] label{color:#8b949e!important;font-size:.78rem;letter-spacing:.05em;text-transform:uppercase}
.stApp{background:#0d1117}
.stTabs [data-baseweb="tab-list"]{background:#161b22;border-radius:8px;padding:4px;gap:4px;border:1px solid #21262d}
.stTabs [data-baseweb="tab"]{color:#8b949e;background:transparent;border-radius:6px;font-weight:500;font-size:.88rem;padding:6px 18px}
.stTabs [aria-selected="true"]{background:#21262d!important;color:#58a6ff!important}
.fin-card{background:#161b22;border:1px solid #21262d;border-radius:10px;padding:18px 22px;margin-bottom:12px}
.fin-card h4{margin:0 0 4px 0;color:#8b949e;font-size:.75rem;text-transform:uppercase;letter-spacing:.08em;font-weight:500}
.fin-card .val{font-size:1.7rem;font-weight:600;color:#c9d1d9;font-family:'DM Mono',monospace}
.fin-card .val.positive{color:#3fb950}
.fin-card .val.negative{color:#ff7b72}
.fin-card .val.neutral{color:#58a6ff}
.section-title{color:#58a6ff;font-size:.7rem;font-weight:600;text-transform:uppercase;letter-spacing:.12em;margin:24px 0 10px 0;padding-bottom:6px;border-bottom:1px solid #21262d}
.txn-card{background:#161b22;border:1px solid #30363d;border-left:3px solid #ffa657;border-radius:6px;padding:14px 18px;margin-bottom:10px}
.txn-desc{font-size:1rem;color:#c9d1d9;font-weight:500}
.txn-meta{font-size:.78rem;color:#8b949e;margin-top:3px;font-family:'DM Mono',monospace}
.detect-box{background:#161b22;border:1px solid #21262d;border-radius:8px;padding:14px 18px;margin:10px 0}
.conf-high{color:#3fb950;font-weight:600}
.conf-med{color:#e3b341;font-weight:600}
.conf-low{color:#ff7b72;font-weight:600}
.stButton>button{background:#238636;color:#fff;border:none;border-radius:6px;font-weight:600;padding:8px 20px;font-size:.88rem}
.stButton>button:hover{background:#2ea043}
/* Heading above a chart. The donut charts render their title here rather than
   inside the Vega spec, because Vega lays a title out above the plot origin and
   it gets clipped when the chart also carries a tall legend. */
.chart-title{color:#c9d1d9;font-size:.95rem;font-weight:600;margin:2px 0 -6px 2px}
/* Vega-Lite's hover tooltip (interactive.py charts). Its stock styling is a
   white card, which flashes against the dark panels, so it gets the same
   palette as .fin-card. Streamlit's own Altair theme would handle this, but
   these charts pass theme=None to keep their custom dark axes/legend. */
#vg-tooltip-element{background:#161b22!important;border:1px solid #30363d!important;
  border-radius:8px!important;color:#c9d1d9!important;font-family:'DM Sans',sans-serif!important;
  font-size:.82rem!important;box-shadow:0 6px 20px rgba(0,0,0,.45)!important;padding:8px 10px!important}
#vg-tooltip-element table tr td.key{color:#8b949e!important;font-weight:500!important;padding-right:10px}
#vg-tooltip-element table tr td.value{color:#f0f6fc!important;font-weight:600!important}
</style>
""", unsafe_allow_html=True)
