import json
from datetime import date
from decimal import Decimal as D

from app import agent
from app.db import connect, init_db, insert_transactions, set_budget
from app.models import Transaction
from app.recommendations import recommendations


def t(d, a, typ="expense", cat="Dining"):
    return Transaction(date=d, description="x", amount=D(a), type=typ, category=cat)


DEC = [t(date(2024, 12, 1), "3000", "income", "Income"), t(date(2024, 12, 5), "100", cat="Dining")]
JAN = [t(date(2025, 1, 1), "3000", "income", "Income"), t(date(2025, 1, 5), "200", cat="Dining"),
       t(date(2025, 1, 6), "2500", cat="Rent")]


def kinds(r):
    return [x["kind"] for x in r]


def test_findings_and_order():
    r = recommendations(DEC + JAN, {"Dining": D("150")})
    assert kinds(r) == ["over_budget", "rising_spend", "low_savings_rate", "top_category", "top_category"]
    assert r[0]["potential_saving"] == D("50.00") and "over its $150.00 budget" in r[0]["message"]
    assert r[1]["potential_saving"] == D("100.00") and "rose 100%" in r[1]["message"]
    assert "Savings rate in 2025-01 is 10.0%" in r[2]["message"]
    assert r[3]["category"] == "Rent" and "93%" in r[3]["message"]


def test_year_rollover_and_explicit_month():
    r = recommendations(DEC + JAN, month="2025-01")
    assert any(x["kind"] == "rising_spend" for x in r)  # Dec 2024 is the previous month of Jan 2025


def test_small_changes_ignored_and_edge_cases():
    tx = [t(date(2025, 1, 1), "10"), t(date(2025, 2, 1), "30"), t(date(2025, 2, 2), "5000", "income", "Income")]
    assert "rising_spend" not in kinds(recommendations(tx))  # +20 < min_change 25
    assert recommendations([]) == [] and recommendations(tx, month="2030-01") == []
    only_exp = recommendations([t(date(2025, 1, 1), "10")])
    assert "no_income" in kinds(only_exp)


def test_agent_tool():
    conn = connect(":memory:")
    init_db(conn)
    insert_transactions(conn, DEC + JAN)
    set_budget(conn, "Dining", "2025-01", D("150"))
    out = json.loads(agent.run_tool(conn, "savings_recommendations", {}))
    assert out[0]["kind"] == "over_budget" and out[0]["potential_saving"] == "50.00"
    assert "month" in json.loads(agent.run_tool(conn, "savings_recommendations", {"month": "x"}))["error"]
