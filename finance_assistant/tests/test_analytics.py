from datetime import date
from decimal import Decimal as D

import pytest

from app.analytics import (budget_status, compare_periods, monthly_totals, spending_by_category,
                           summary, unusual_transactions)
from app.db import connect, get_budgets, init_db, set_budget
from app.models import Transaction


def t(d, desc, amt, typ="expense", cat="Uncategorized"):
    return Transaction(date=d, description=desc, amount=D(str(amt)), type=typ, category=cat)


JAN = [t(date(2025, 1, 1), "Pay", 3000, "income", "Income"),
       t(date(2025, 1, 5), "Rent", 1000, cat="Rent"),
       t(date(2025, 1, 9), "Food", 0.10, cat="Groceries"),
       t(date(2025, 1, 10), "Food", 0.20, cat="Groceries")]
FEB = [t(date(2025, 2, 1), "Pay", 3000, "income", "Income"),
       t(date(2025, 2, 5), "Rent", 1000, cat="Rent"),
       t(date(2025, 2, 9), "Food", 300, cat="Groceries")]


def test_summary_exact_decimal():
    s = summary(JAN)
    assert s == {"income": D("3000.00"), "expenses": D("1000.30"), "savings": D("1999.70"),
                 "savings_rate": D("66.66")}


def test_summary_empty_and_no_income():
    assert summary([])["savings_rate"] is None
    assert summary([t(date(2025, 1, 1), "x", 5)])["savings"] == D("-5.00")


def test_category_and_monthly():
    assert list(spending_by_category(JAN)) == ["Rent", "Groceries"]
    assert spending_by_category(JAN)["Groceries"] == D("0.30")
    assert list(monthly_totals(JAN + FEB)) == ["2025-01", "2025-02"]


def test_budget_status():
    rows = budget_status(JAN + FEB, {"Groceries": D("250"), "Rent": D("1000"), "Dining": D("50")}, "2025-02")
    r = {x["category"]: x for x in rows}
    assert r["Groceries"]["over"] and r["Groceries"]["remaining"] == D("-50.00")
    assert r["Rent"]["remaining"] == D("0.00") and not r["Rent"]["over"]
    assert r["Dining"]["spent"] == D("0.00") and r["Dining"]["percent_used"] == D("0.00")


def test_budget_zero_limit():
    r = budget_status(FEB, {"Groceries": D("0")}, "2025-02")[0]
    assert r["percent_used"] is None and r["over"]


def test_compare_periods():
    c = compare_periods(JAN, FEB)
    assert c["expenses_change"] == D("299.70") and c["expenses_change_pct"] == D("29.96")
    assert c["categories"][0]["category"] == "Groceries" and c["categories"][0]["change"] == D("299.70")
    assert compare_periods([], FEB)["expenses_change_pct"] is None


def test_unusual():
    base = [t(date(2025, 1, i), "Food", a, cat="Groceries") for i, a in enumerate([40, 45, 50, 55, 60], 1)]
    big = t(date(2025, 1, 20), "Party", 500, cat="Groceries")
    assert unusual_transactions(base + [big]) == [big]
    assert unusual_transactions(base[:3] + [big]) == []  # too few samples
    assert unusual_transactions(base) == []


def test_budget_persistence():
    conn = connect(":memory:")
    init_db(conn)
    set_budget(conn, "Dining", "2025-01", D("100"))
    set_budget(conn, "Dining", "2025-01", D("150.50"))
    assert get_budgets(conn, "2025-01") == {"Dining": D("150.50")}
    assert get_budgets(conn, "2025-02") == {}
    with pytest.raises(ValueError):
        set_budget(conn, "Dining", "2025-01", D("-1"))
