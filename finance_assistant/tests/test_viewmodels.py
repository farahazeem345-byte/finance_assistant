import py_compile
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from app import viewmodels as vm
from app.analytics import budget_status, summary
from app.models import Transaction


def t(d, a, typ="expense", cat="Groceries"):
    return Transaction(date=d, description="x", amount=D(a), type=typ, category=cat)


TXS = [t(date(2025, 1, 1), "3000", "income", "Income"), t(date(2025, 1, 2), "100"),
       t(date(2025, 2, 2), "50")]


def test_frames():
    assert list(vm.txs_to_df(TXS).columns) == ["date", "description", "type", "category", "amount", "source"]
    assert vm.category_df(TXS).to_dict("records") == [{"category": "Groceries", "amount": 150.0}]
    m = vm.monthly_df(TXS)
    assert m["month"].tolist() == ["2025-01", "2025-02"] and m["savings"].tolist() == [2900.0, -50.0]


def test_empty_frames():
    assert vm.category_df([]).empty and vm.monthly_df([]).empty and vm.txs_to_df([]).empty
    assert vm.unusual_df([]).empty


def test_budget_df_and_progress():
    df = vm.budget_df(budget_status(TXS, {"Groceries": D("100"), "Zero": D("0")}, "2025-01"))
    assert df.loc[df.category == "Groceries", "percent_used"].iloc[0] == 100.0
    assert vm.progress_value(150.0, True) == 1.0 and vm.progress_value(40.0, False) == 0.4
    assert vm.progress_value(None, True) == 1.0 and vm.progress_value(None, False) == 0.0


def test_formatting():
    assert vm.money(D("-1234.5")) == "-$1,234.50" and vm.money(D("0")) == "$0.00"
    assert vm.percent(None) == "—" and vm.percent(D("66.66")) == "66.7%"
    assert vm.kpis(summary(TXS)) == {"Income": "$3,000.00", "Expenses": "$150.00",
                                     "Savings": "$2,850.00", "Savings rate": "95.0%"}


def test_months_sorted_desc():
    assert vm.available_months(TXS) == ["2025-02", "2025-01"]


def test_dashboard_compiles():
    py_compile.compile(str(Path(__file__).resolve().parent.parent / "dashboard.py"), doraise=True)
