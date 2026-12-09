"""Run: streamlit run dashboard.py"""
import tempfile
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path

import plotly.express as px
import streamlit as st

from app import analytics as an
from app import viewmodels as vm
from app.agent import ask
from app.recommendations import recommendations
from app.db import connect, fetch_transactions, get_budgets, init_db, insert_transactions, set_budget
from app.extraction import ExtractionError, HttpLLMClient, extract_transactions
from app.ingest import IngestError, MAX_BYTES, ingest_file

st.set_page_config(page_title="Finance Assistant", page_icon="💰", layout="wide")
TABULAR = {".csv", ".xlsx", ".xls"}
UPLOAD_TYPES = ["csv", "xlsx", "xls", "pdf", "png", "jpg", "jpeg", "txt"]


def parse_upload(up):
    """Save to a temp file with a random name (never trust the client filename), parse, delete."""
    suffix = Path(up.name).suffix.lower()
    if up.size > MAX_BYTES:
        raise IngestError("File exceeds 10 MB limit.")
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / f"{uuid.uuid4().hex}{suffix}"
        p.write_bytes(up.getbuffer())
        txs, errs = (ingest_file(p) if suffix in TABULAR else extract_transactions(p, HttpLLMClient()))
    for t in txs:
        t.source = up.name
    return txs, errs


def upload_tab(conn):
    st.subheader("Import transactions")
    if "flash" in st.session_state:
        st.success(st.session_state.pop("flash"))
    up = st.file_uploader("CSV, Excel, PDF, receipt image or TXT", type=UPLOAD_TYPES,
                          on_change=lambda: st.session_state.pop("pending", None))
    if up and st.button("Parse file", type="primary"):
        try:
            with st.spinner("Parsing..."):
                st.session_state["pending"] = parse_upload(up)
        except (IngestError, ExtractionError) as e:
            st.session_state.pop("pending", None)
            st.error(str(e))
    if "pending" in st.session_state:
        txs, errs = st.session_state["pending"]
        st.write(f"**{len(txs)}** valid rows, **{len(errs)}** rejected.")
        if txs:
            st.dataframe(vm.txs_to_df(txs), width="stretch", hide_index=True)
        if errs:
            with st.expander("Rejected rows"):
                st.dataframe(errs, width="stretch", hide_index=True)
        if txs:
            st.warning("Not saved yet. Click 'Import to database' to show these in Overview.")
        if txs and st.button("Import to database"):
            res = insert_transactions(conn, txs)
            st.session_state.pop("pending")
            st.session_state["flash"] = f"Imported {res['inserted']}; skipped {res['duplicates']} duplicates."
            st.rerun()


def overview_tab(conn, all_txs):
    if not all_txs:
        st.info("No transactions yet. Import a file in the Import tab.")
        return
    lo, hi = min(t.date for t in all_txs), max(t.date for t in all_txs)
    c1, c2 = st.columns(2)
    start = c1.date_input("From", lo, min_value=lo, max_value=hi)
    end = c2.date_input("To", hi, min_value=lo, max_value=hi)
    txs = [t for t in all_txs if start <= t.date <= end]
    if not txs:
        st.warning("No transactions in this range.")
        return
    for col, (k, v) in zip(st.columns(4), vm.kpis(an.summary(txs)).items()):
        col.metric(k, v)
    left, right = st.columns(2)
    cat = vm.category_df(txs)
    if not cat.empty:
        left.plotly_chart(px.bar(cat, x="amount", y="category", orientation="h", title="Spending by category")
                          .update_yaxes(autorange="reversed"), width="stretch")
    mon = vm.monthly_df(txs).melt("month", ["income", "expenses"], var_name="kind", value_name="amount")
    right.plotly_chart(px.bar(mon, x="month", y="amount", color="kind", barmode="group",
                              title="Monthly income vs expenses"), width="stretch")
    st.subheader("Unusual transactions")
    un = vm.unusual_df(txs)
    if len(un):
        st.dataframe(un, width="stretch", hide_index=True)
    else:
        st.caption("None detected.")
    st.subheader("Saving opportunities")
    latest = vm.available_months(txs)[0]
    recs = recommendations(txs, get_budgets(conn, latest), latest)
    for r in recs:
        st.markdown(f"- {r['message']}")
    if not recs:
        st.caption("Nothing to flag.")
    st.subheader("Transactions")
    st.dataframe(vm.txs_to_df(txs), width="stretch", hide_index=True)


def budget_tab(conn, all_txs):
    months = vm.available_months(all_txs) or []
    month = st.selectbox("Month", months) if months else st.text_input("Month (YYYY-MM)")
    if not month:
        return
    cats = sorted({t.category for t in all_txs if t.type == "expense"})
    with st.form("budget"):
        c1, c2 = st.columns(2)
        cat = c1.selectbox("Category", cats) if cats else c1.text_input("Category")
        limit = c2.text_input("Monthly limit", "0")
        if st.form_submit_button("Save budget"):
            try:
                set_budget(conn, cat, month, Decimal(limit))
                st.success("Saved.")
            except (InvalidOperation, ValueError):
                st.error("Enter a valid non-negative number.")
    rows = an.budget_status(all_txs, get_budgets(conn, month), month)
    if not rows:
        st.caption("No budgets set for this month.")
    for r in rows:
        pv = vm.progress_value(None if r["percent_used"] is None else float(r["percent_used"]), r["over"])
        st.write(f"**{r['category']}**: {vm.money(r['spent'])} of {vm.money(r['limit'])} "
                 f"({vm.money(r['remaining'])} left)" + ("  ⚠️ over budget" if r["over"] else ""))
        st.progress(pv)


def assistant_tab(conn):
    st.session_state.setdefault("chat", [])
    for role, text in st.session_state["chat"]:
        st.chat_message(role).write(text)
    q = st.chat_input("Ask about your spending, budgets or savings...")
    if q:
        st.session_state["chat"].append(("user", q))
        st.chat_message("user").write(q)
        try:
            with st.spinner("Thinking..."):
                ans = ask(conn, q, HttpLLMClient()).answer
        except ExtractionError as e:
            ans = f"Assistant unavailable: {e}"
        st.session_state["chat"].append(("assistant", ans))
        st.chat_message("assistant").write(ans)


def main():
    st.title("💰 AI Personal Finance Assistant")
    conn = connect()
    try:
        init_db(conn)
        all_txs = fetch_transactions(conn)
        t1, t2, t3, t4 = st.tabs(["Overview", "Import", "Budgets", "Assistant"])
        with t1:
            overview_tab(conn, all_txs)
        with t2:
            upload_tab(conn)
        with t3:
            budget_tab(conn, all_txs)
        with t4:
            assistant_tab(conn)
    finally:
        conn.close()


main()