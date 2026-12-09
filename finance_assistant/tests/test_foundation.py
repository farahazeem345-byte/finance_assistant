from datetime import date
from decimal import Decimal

import pandas as pd
import pytest
from pydantic import ValidationError

from app.categorizer import categorize
from app.db import connect, fetch_transactions, init_db, insert_transactions
from app.ingest import IngestError, ingest_file, parse_dataframe
from app.models import Transaction


def tx(**kw):
    base = dict(date=date(2025, 1, 5), description="Starbucks", amount=Decimal("4.5"), type="expense")
    return Transaction(**{**base, **kw})


# models
def test_model_normalizes():
    t = tx(description="  Star   bucks ", amount="4.505")
    assert t.description == "Star bucks" and t.amount == Decimal("4.51")


@pytest.mark.parametrize("bad", [dict(amount=0), dict(amount=-3), dict(description="  "),
                                 dict(type="other"), dict(amount="NaN")])
def test_model_rejects(bad):
    with pytest.raises(ValidationError):
        tx(**bad)


def test_signed_amount():
    assert tx().signed_amount == Decimal("-4.50")
    assert tx(type="income").signed_amount == Decimal("4.50")


# categorizer
@pytest.mark.parametrize("desc,cat", [
    ("STARBUCKS #123", "Dining"), ("Netflix.com", "Entertainment"),
    ("Monthly RENT", "Rent"), ("random shop", "Uncategorized"),
    ("parental guidance", "Uncategorized"),  # 'rent' must not match inside 'parental'
])
def test_categorize(desc, cat):
    assert categorize(desc) == cat


# db
def test_db_roundtrip_and_dedupe():
    conn = connect(":memory:")
    init_db(conn)
    assert insert_transactions(conn, [tx(), tx(description="Rent", amount=1000)]) == {"inserted": 2, "duplicates": 0}
    assert insert_transactions(conn, [tx()]) == {"inserted": 0, "duplicates": 1}
    rows = fetch_transactions(conn, start="2025-01-01", end="2025-01-31")
    assert len(rows) == 2 and rows[0].amount == Decimal("4.50")
    assert fetch_transactions(conn, start="2025-02-01") == []


# ingestion
def test_csv_signed_amount(tmp_path):
    p = tmp_path / "a.csv"
    p.write_text("Date,Description,Amount\n2025-01-02,Walmart,-52.10\n2025-01-03,Payroll,\"2,500.00\"\n"
                 "bad-date,X,5\n2025-01-04,Y,abc\n2025-01-05,Z,0\n", encoding="utf-8")
    txs, errs = ingest_file(p)
    assert [(t.type, t.amount, t.category) for t in txs] == [
        ("expense", Decimal("52.10"), "Groceries"), ("income", Decimal("2500.00"), "Income")]
    assert [e["row"] for e in errs] == [3, 4, 5]
    assert txs[0].source == "a.csv"


def test_csv_debit_credit_and_parens(tmp_path):
    p = tmp_path / "b.csv"
    p.write_text("Posted Date,Memo,Debit,Credit\n2025-02-01,Uber ride,12.00,\n2025-02-02,Refund,,(5.00)\n"
                 "2025-02-03,Both,1,2\n", encoding="utf-8")
    txs, errs = ingest_file(p)
    assert txs[0].type == "expense" and txs[0].category == "Transport"
    assert txs[1].amount == Decimal("5.00") and txs[1].type == "expense"  # parens => negative => debit
    assert len(errs) == 1 and "both" in errs[0]["error"]


def test_excel(tmp_path):
    p = tmp_path / "c.xlsx"
    pd.DataFrame({"Date": ["2025-03-01"], "Details": ["Spotify"], "Amount": ["-9.99"]}).to_excel(p, index=False)
    txs, errs = ingest_file(p)
    assert len(txs) == 1 and not errs and txs[0].category == "Entertainment"


def test_user_category_kept(tmp_path):
    df = pd.DataFrame({"date": ["2025-01-01"], "description": ["Walmart"], "amount": ["-5"], "category": ["Gifts"]})
    txs, _ = parse_dataframe(df)
    assert txs[0].category == "Gifts"


def test_ingest_errors(tmp_path):
    with pytest.raises(IngestError, match="Unsupported"):
        ingest_file(tmp_path / "x.pdf")
    with pytest.raises(IngestError, match="not found"):
        ingest_file(tmp_path / "missing.csv")
    p = tmp_path / "d.csv"
    p.write_text("foo,bar\n1,2\n")
    with pytest.raises(IngestError, match="Missing required"):
        ingest_file(p)
    p.write_text("date,description\n2025-01-01,x\n")
    with pytest.raises(IngestError, match="amount"):
        ingest_file(p)


def test_end_to_end(tmp_path):
    p = tmp_path / "e.csv"
    p.write_text("date,description,amount\n2025-01-02,Kroger,-10\n2025-01-02,Kroger,-10\n")
    txs, _ = ingest_file(p)
    conn = connect(":memory:")
    init_db(conn)
    assert insert_transactions(conn, txs) == {"inserted": 1, "duplicates": 1}
