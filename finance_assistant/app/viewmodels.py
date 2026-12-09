"""Pure data-prep for the dashboard (no Streamlit/Plotly). Floats are for display only."""
from decimal import Decimal
from typing import Iterable, Optional

import pandas as pd

from . import analytics as an
from .models import Transaction


def txs_to_df(txs: Iterable[Transaction]) -> pd.DataFrame:
    cols = ["date", "description", "type", "category", "amount", "source"]
    rows = [[t.date, t.description, t.type, t.category, float(t.amount), t.source] for t in txs]
    return pd.DataFrame(rows, columns=cols)


def category_df(txs: Iterable[Transaction]) -> pd.DataFrame:
    d = an.spending_by_category(txs)
    return pd.DataFrame({"category": list(d), "amount": [float(v) for v in d.values()]},
                        columns=["category", "amount"])


def monthly_df(txs: Iterable[Transaction]) -> pd.DataFrame:
    rows = [[m, float(s["income"]), float(s["expenses"]), float(s["savings"])]
            for m, s in an.monthly_totals(txs).items()]
    return pd.DataFrame(rows, columns=["month", "income", "expenses", "savings"])


def budget_df(rows: list[dict]) -> pd.DataFrame:
    cols = ["category", "limit", "spent", "remaining", "percent_used", "over"]
    return pd.DataFrame([[r["category"], float(r["limit"]), float(r["spent"]), float(r["remaining"]),
                          None if r["percent_used"] is None else float(r["percent_used"]), r["over"]]
                         for r in rows], columns=cols)


def unusual_df(txs: Iterable[Transaction]) -> pd.DataFrame:
    return txs_to_df(an.unusual_transactions(list(txs))).drop(columns=["type", "source"])


def available_months(txs: Iterable[Transaction]) -> list[str]:
    return sorted({t.date.strftime("%Y-%m") for t in txs}, reverse=True)


def money(v: Decimal) -> str:
    v = Decimal(v)
    return f"-${abs(v):,.2f}" if v < 0 else f"${v:,.2f}"


def percent(v: Optional[Decimal]) -> str:
    return "—" if v is None else f"{Decimal(v):.1f}%"


def kpis(summary: dict) -> dict[str, str]:
    return {"Income": money(summary["income"]), "Expenses": money(summary["expenses"]),
            "Savings": money(summary["savings"]), "Savings rate": percent(summary["savings_rate"])}


def progress_value(percent_used: Optional[float], over: bool) -> float:
    """0..1 for st.progress; a zero limit that is exceeded shows full."""
    if percent_used is None:
        return 1.0 if over else 0.0
    return max(0.0, min(percent_used / 100, 1.0))
