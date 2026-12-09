import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Union

import pandas as pd
from pydantic import ValidationError

from .categorizer import categorize
from .models import Transaction

ALIASES = {
    "date": ["date", "transaction date", "posted date", "posting date", "trans date"],
    "description": ["description", "details", "memo", "payee", "merchant", "name", "narrative"],
    "amount": ["amount", "value", "total"],
    "debit": ["debit", "withdrawal", "withdrawals", "money out"],
    "credit": ["credit", "deposit", "deposits", "money in"],
    "type": ["type", "transaction type"],
    "category": ["category"],
}
MAX_BYTES = 10 * 1024 * 1024
SUFFIXES = {".csv", ".xlsx", ".xls"}


class IngestError(ValueError):
    pass


def _norm(s) -> str:
    return re.sub(r"\s+", " ", str(s).strip().lower())


def _map_columns(df: pd.DataFrame) -> dict[str, str]:
    cols = {_norm(c): c for c in df.columns}
    out = {}
    for key, names in ALIASES.items():
        for n in names:
            if n in cols:
                out[key] = cols[n]
                break
    return out


def _to_decimal(v) -> Decimal | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip()
    if not s or s.lower() in {"nan", "none", "-"}:
        return None
    neg = s.startswith("(") and s.endswith(")") or s.startswith("-") or s.endswith("-")
    s = re.sub(r"[^\d.,]", "", s)
    if "," in s and "." in s:
        s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", s) else s.replace(",", ".")
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise ValueError(f"invalid amount: {v!r}")
    return -d if neg else d


def read_table(path: Union[str, Path]) -> pd.DataFrame:
    p = Path(path)
    if p.suffix.lower() not in SUFFIXES:
        raise IngestError(f"Unsupported file type: {p.suffix or '(none)'}. Use CSV or Excel.")
    if not p.is_file():
        raise IngestError(f"File not found: {p.name}")
    if p.stat().st_size > MAX_BYTES:
        raise IngestError("File exceeds 10 MB limit.")
    try:
        if p.suffix.lower() == ".csv":
            return pd.read_csv(p, dtype=str, keep_default_na=False, encoding="utf-8-sig", sep=None, engine="python")
        return pd.read_excel(p, dtype=str, keep_default_na=False)
    except Exception as e:
        raise IngestError(f"Could not read {p.name}: {e}") from e


def parse_dataframe(df: pd.DataFrame, source: str | None = None) -> tuple[list[Transaction], list[dict]]:
    """Return (valid transactions, errors[{row, error}]). Row numbers are 1-based data rows."""
    m = _map_columns(df)
    if "date" not in m or "description" not in m:
        raise IngestError("Missing required columns: need date and description.")
    if "amount" not in m and not ({"debit", "credit"} & m.keys()):
        raise IngestError("Missing amount column (amount, or debit/credit).")

    txs: list[Transaction] = []
    errors: list[dict] = []
    for i, row in df.iterrows():
        n = int(i) + 1
        try:
            raw_date = str(row[m["date"]]).strip()
            d = pd.to_datetime(raw_date, errors="raise", dayfirst=False).date()
            desc = str(row[m["description"]])
            if "amount" in m:
                amt = _to_decimal(row[m["amount"]])
                if amt is None:
                    raise ValueError("missing amount")
                typ = "income" if amt > 0 else "expense"
                if "type" in m and _norm(row[m["type"]]) in {"income", "expense"}:
                    typ = _norm(row[m["type"]])
                    amt = abs(amt)
            else:
                deb = _to_decimal(row[m["debit"]]) if "debit" in m else None
                cred = _to_decimal(row[m["credit"]]) if "credit" in m else None
                if deb and cred:
                    raise ValueError("both debit and credit set")
                if deb:
                    amt, typ = deb, "expense"
                elif cred:
                    amt, typ = cred, "income"
                else:
                    raise ValueError("missing amount")
                if amt < 0:  # negative debit/credit reverses direction
                    typ = "income" if typ == "expense" else "expense"
            cat = str(row[m["category"]]).strip() if "category" in m else ""
            if not cat:
                cat = "Income" if typ == "income" and categorize(desc) == "Uncategorized" else categorize(desc)
            txs.append(Transaction(date=d, description=desc, amount=abs(amt), type=typ,
                                   category=cat, source=source))
        except (ValidationError, ValueError, TypeError) as e:
            msg = e.errors()[0]["msg"] if isinstance(e, ValidationError) else str(e)
            errors.append({"row": n, "error": msg})
    return txs, errors


def ingest_file(path: Union[str, Path]) -> tuple[list[Transaction], list[dict]]:
    p = Path(path)
    return parse_dataframe(read_table(p), source=p.name)
