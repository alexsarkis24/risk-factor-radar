"""Streamlit front end. Run with:  streamlit run app.py"""

import html
from difflib import SequenceMatcher

import pandas as pd
import streamlit as st

from radar.edgar import EdgarError
from radar.extract import ExtractionError
from radar.report import build_memo, run_radar

st.set_page_config(page_title="Risk Factor Radar", layout="wide")

EXAMPLES = ["NVDA", "BA", "TSLA", "AAPL", "MELI"]

# One muted colour per label, used in the table and the detail view.
COLORS = {
    "New": "#1f4e79",         # navy
    "Removed": "#64748b",     # slate
    "Modified": "#a16207",    # ochre
    "Unchanged": "#94a3b8",   # light slate
    "Higher": "#9f1239",      # crimson
    "Lower": "#15803d",       # forest green
    "Neutral": "#64748b",
    "Verified": "#15803d",
    "Unverified": "#9f1239",
}


def color_text(label):
    """Pandas Styler rule: colour a table cell by its label."""
    color = COLORS.get(label)
    return f"color: {color}; font-weight: 600" if color else ""


def badge(label, text=None):
    """A small coloured tag, e.g. badge("Higher", "Higher risk")."""
    color = COLORS.get(label, "#64748b")
    return (f"<span style='color:{color};border:1px solid {color};border-radius:4px;"
            f"padding:2px 8px;margin-right:6px;font-size:0.85em;font-weight:600'>"
            f"{html.escape(text or label)}</span>")


def highlight_diff(old, new):
    """Word-level redline: deleted words in red, inserted words in green."""
    old_words, new_words = old.split(), new.split()
    out = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, old_words, new_words,
                                               autojunk=False).get_opcodes():
        if op in ("delete", "replace"):
            out.append("<del style='background:#ffd7d5;color:#82071e'>"
                       + html.escape(" ".join(old_words[i1:i2])) + "</del>")
        if op in ("insert", "replace"):
            out.append("<ins style='background:#ccffd8;color:#055d20;text-decoration:none'>"
                       + html.escape(" ".join(new_words[j1:j2])) + "</ins>")
        if op == "equal":
            out.append(html.escape(" ".join(old_words[i1:i2])))
    return " ".join(out)


def run_example():
    """Clicking an example fills in the ticker box and starts a run."""
    if st.session_state["example"]:
        st.session_state["ticker_input"] = st.session_state["example"]
        st.session_state["run"] = True


# ---------- Sidebar: inputs ----------
st.session_state.setdefault("ticker_input", "NVDA")
with st.sidebar:
    st.header("Risk Factor Radar")
    st.caption("What changed in a company's 10-K risk factors this year, ranked by how "
               "much it matters.")
    ticker = st.text_input("US ticker", key="ticker_input").strip()
    st.pills("Examples", EXAMPLES, key="example", on_change=run_example)
    if st.button("Run analysis", type="primary", width="stretch"):
        st.session_state["run"] = True
    show_unchanged = st.checkbox("Show unchanged risks", value=False)

# ---------- Run the pipeline ----------
if st.session_state.pop("run", False) and ticker:
    bar = st.progress(0.0, text="Starting...")
    try:
        st.session_state["result"] = run_radar(ticker, progress=lambda f, m: bar.progress(f, text=m))
    except (EdgarError, ExtractionError) as error:
        st.session_state.pop("result", None)
        st.error(str(error))
    bar.empty()

result = st.session_state.get("result")
if not result:
    st.title("Risk Factor Radar")
    st.markdown(
        "Every year US public companies rewrite the **Risk Factors** section of their "
        "10-K. It is often 30+ pages, and the changes are where the signal is: new "
        "threats, escalated risks, risks that quietly disappeared.\n\n"
        "Pick a ticker on the left. The app downloads the last two 10-Ks from SEC "
        "EDGAR, finds what changed, and uses an LLM to rank the changes and cite the "
        "exact sentence behind each judgment."
    )
    st.stop()

# ---------- Header ----------
st.title(f"{result['company']} ({result['ticker']})")
st.caption(f"10-K for period ending {result['new_filing']['period']} vs. "
           f"{result['old_filing']['period']}  ·  model: {result['model']}  ·  "
           f"[new filing]({result['new_filing']['url']})  ·  "
           f"[old filing]({result['old_filing']['url']})")

counts = result["counts"]
m1, m2, m3, m4 = st.columns(4)
m1.metric("New risks", counts["new"])
m2.metric("Removed risks", counts["removed"])
m3.metric("Modified", counts["modified"])
m4.metric("Unchanged", counts["unchanged"])

if result["llm_error"]:
    st.warning(f"LLM step stopped: {result['llm_error']}  \nThe diff below is still "
               "accurate; severity scores are missing.")
for warning in result.get("warnings", []):
    st.warning(warning)

# ---------- Ranked table ----------
changes = [c for c in result["changes"] if show_unchanged or c["status"] != "unchanged"]
rows = []
for c in changes:
    rows.append({
        "Severity": c["severity"] or None,
        "Change": c["status"].capitalize(),
        "Risk factor": c["heading"],
        "What changed": c.get("summary", c.get("error", "")),
        "Direction": c.get("direction", "").capitalize(),
        "Quote": {True: "Verified", False: "Unverified"}.get(c.get("quote_verified"), ""),
        "Category": c["category"],
    })

table = pd.DataFrame(rows).style.map(color_text, subset=["Change", "Direction", "Quote"])

st.subheader("Changes ranked by severity")
st.dataframe(
    table, width="stretch", hide_index=True,
    column_config={
        "Severity": st.column_config.ProgressColumn(min_value=0, max_value=5, format="%d",
                                                    width="small"),
        "Change": st.column_config.TextColumn(width=105),
        "Risk factor": st.column_config.TextColumn(width="large"),
        "What changed": st.column_config.TextColumn(width="large"),
        "Direction": st.column_config.TextColumn(width="small"),
        "Quote": st.column_config.TextColumn(width="small", help="Verified = the LLM's "
                                             "quote was found word for word in the changed text"),
        "Category": st.column_config.TextColumn(width="medium"),
    },
)

# ---------- Detail view ----------
st.subheader("Look closer")
if not changes:
    st.info("No changes to show.")
    st.stop()

labels = [f"{i + 1}. [{c['status']}] {c['heading'][:110]}" for i, c in enumerate(changes)]
chosen = changes[labels.index(st.selectbox("Pick a risk factor", labels))]

if chosen.get("summary"):
    direction = chosen["direction"].capitalize()
    verified = "Verified" if chosen["quote_verified"] else "Unverified"
    st.markdown(
        badge(chosen["status"].capitalize())
        + badge(direction, f"{direction} risk")
        + badge(verified, "Quote verified" if chosen["quote_verified"] else "Quote not found"),
        unsafe_allow_html=True,
    )
    left, right = st.columns([1, 3])
    left.metric("Severity", f"{chosen['severity']} / 5")
    right.markdown(f"**What changed:** {chosen['summary']}  \n"
                   f"**Why it matters:** {chosen['why_it_matters']}")

    note = ("Found word for word in the text that changed." if chosen["quote_verified"] else
            "Not found in the text that changed. Treat this judgment with caution.")
    st.markdown(
        f"<div style='border-left:3px solid {COLORS[verified]};padding:8px 14px;"
        f"margin:8px 0 16px 0;background:#f8fafc'>"
        f"<div style='font-size:0.8em;color:{COLORS[verified]};font-weight:600'>"
        f"EVIDENCE · {note}</div>"
        f"<div style='font-style:italic;margin-top:4px'>“{html.escape(chosen['evidence_quote'])}”"
        f"</div></div>",
        unsafe_allow_html=True,
    )

st.markdown("**Redline: last year → this year** (red = removed, green = added)")
with st.container(height=420):
    st.markdown(highlight_diff(chosen["old_text"], chosen["new_text"]), unsafe_allow_html=True)

st.download_button("Download memo (Markdown)", build_memo(result),
                   file_name=f"{result['ticker']}_risk_factor_memo.md")
