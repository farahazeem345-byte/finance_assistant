import statistics
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable, Optional

from .models import Transaction

ZERO = Decimal("0.00")


def _q(d: Decimal) -> Decimal:
    return d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _pct(num: Decimal, den: Decimal) -> Optional[Decimal]:
    return None if den == 0 else _q(num / den * 100)


def _month(t: Transaction) -> str:
    return t.date.strftime("%Y-%m")


def filter_month(txs: Iterable[Transaction], month: str) -> list[Transaction]:
    return [t for t in txs if _month(t) == month]


def summary(txs: Iterable[Transaction]) -> dict:
    txs = list(txs)
    inc = sum((t.amount for t in txs if t.type == "income"), ZERO)
    exp = sum((t.amount for t in txs if t.type == "expense"), ZERO)
    sav = inc - exp
    return {"income": _q(inc), "expenses": _q(exp), "savings": _q(sav), "savings_rate": _pct(sav, inc)}


def spending_by_category(txs: Iterable[Transaction]) -> dict[str, Decimal]:
    out: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for t in txs:
        if t.type == "expense":
            out[t.category] += t.amount
    return dict(sorted(((k, _q(v)) for k, v in out.items()), key=lambda kv: -kv[1]))


def monthly_totals(txs: Iterable[Transaction]) -> dict[str, dict]:
    groups: dict[str, list[Transaction]] = defaultdict(list)
    for t in txs:
        groups[_month(t)].append(t)
    return {m: summary(groups[m]) for m in sorted(groups)}


def budget_status(txs: Iterable[Transaction], budgets: dict[str, Decimal], month: str) -> list[dict]:
    spent = spending_by_category(filter_month(list(txs), month))
    rows = []
    for cat, limit in sorted(budgets.items()):
        s = spent.get(cat, ZERO)
        limit = _q(Decimal(limit))
        rows.append({"category": cat, "limit": limit, "spent": s, "remaining": limit - s,
                     "percent_used": _pct(s, limit), "over": s > limit})
    return rows


def compare_periods(a: Iterable[Transaction], b: Iterable[Transaction]) -> dict:
    """Compare period b against baseline a."""
    a, b = list(a), list(b)
    sa, sb = summary(a), summary(b)
    ca, cb = spending_by_category(a), spending_by_category(b)
    cats = []
    for c in sorted(set(ca) | set(cb)):
        va, vb = ca.get(c, ZERO), cb.get(c, ZERO)
        cats.append({"category": c, "before": va, "after": vb, "change": vb - va, "change_pct": _pct(vb - va, va)})
    cats.sort(key=lambda r: -abs(r["change"]))
    return {
        "expenses_change": sb["expenses"] - sa["expenses"],
        "expenses_change_pct": _pct(sb["expenses"] - sa["expenses"], sa["expenses"]),
        "income_change": sb["income"] - sa["income"],
        "savings_change": sb["savings"] - sa["savings"],
        "categories": cats,
    }


def unusual_transactions(txs: Iterable[Transaction], min_samples: int = 5, k: float = 1.5) -> list[Transaction]:
    """Expenses above Q3 + k*IQR within their category (needs >= min_samples in that category)."""
    by_cat: dict[str, list[Transaction]] = defaultdict(list)
    for t in txs:
        if t.type == "expense":
            by_cat[t.category].append(t)
    flagged = []
    for items in by_cat.values():
        if len(items) < min_samples:
            continue
        q1, _, q3 = statistics.quantiles([float(t.amount) for t in items], n=4, method="inclusive")
        cutoff = q3 + k * (q3 - q1)
        flagged += [t for t in items if float(t.amount) > cutoff]
    return sorted(flagged, key=lambda t: (t.date, -t.amount))
