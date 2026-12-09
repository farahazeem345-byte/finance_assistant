"""Deterministic saving findings. The LLM may phrase them; it never computes them."""
from decimal import Decimal
from typing import Iterable, Optional

from . import analytics as an
from .models import Transaction

LOW_SAVINGS_RATE = Decimal("20")


def _prev_month(month: str) -> str:
    y, m = map(int, month.split("-"))
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def _usd(v: Decimal) -> str:
    return f"${v:,.2f}"


def recommendations(txs: Iterable[Transaction], budgets: Optional[dict[str, Decimal]] = None,
                    month: Optional[str] = None, growth_pct: Decimal = Decimal("20"),
                    min_change: Decimal = Decimal("25")) -> list[dict]:
    txs = list(txs)
    if not txs:
        return []
    month = month or max(t.date.strftime("%Y-%m") for t in txs)
    cur = an.filter_month(txs, month)
    if not cur:
        return []
    prev = an.filter_month(txs, _prev_month(month))
    spent, prev_spent = an.spending_by_category(cur), an.spending_by_category(prev)
    summ = an.summary(cur)
    out: list[dict] = []

    for r in an.budget_status(txs, budgets or {}, month):
        if r["over"]:
            over = -r["remaining"]
            out.append({"kind": "over_budget", "category": r["category"], "potential_saving": over,
                        "message": f"{r['category']} is {_usd(over)} over its {_usd(r['limit'])} budget in {month}."})

    for cat, now in spent.items():
        before = prev_spent.get(cat)
        if before and now - before >= min_change:
            pct = (now - before) / before * 100
            if pct >= growth_pct:
                out.append({"kind": "rising_spend", "category": cat, "potential_saving": now - before,
                            "message": f"{cat} rose {pct:.0f}% to {_usd(now)} from {_usd(before)} the month before."})

    total = summ["expenses"]
    for cat, amt in list(spent.items())[:3]:
        out.append({"kind": "top_category", "category": cat, "potential_saving": Decimal("0.00"),
                    "message": f"{cat} is {amt / total * 100:.0f}% of {month} spending ({_usd(amt)})."})

    rate = summ["savings_rate"]
    if rate is not None and rate < LOW_SAVINGS_RATE:
        out.append({"kind": "low_savings_rate", "category": None, "potential_saving": Decimal("0.00"),
                    "message": f"Savings rate in {month} is {rate:.1f}% (target {LOW_SAVINGS_RATE}%+)."})
    elif rate is None and total > 0:
        out.append({"kind": "no_income", "category": None, "potential_saving": Decimal("0.00"),
                    "message": f"No income recorded in {month}; expenses were {_usd(total)}."})

    order = {"over_budget": 0, "rising_spend": 1, "low_savings_rate": 2, "no_income": 2, "top_category": 3}
    return sorted(out, key=lambda r: (order[r["kind"]], -r["potential_saving"]))
