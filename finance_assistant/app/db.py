import hashlib
import sqlite3
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from typing import Iterable, Optional

from .config import DB_PATH
from .models import Transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    description TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    type TEXT NOT NULL CHECK (type IN ('income','expense')),
    category TEXT NOT NULL DEFAULT 'Uncategorized',
    source TEXT,
    fingerprint TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS idx_tx_date ON transactions(date);
CREATE INDEX IF NOT EXISTS idx_tx_category ON transactions(category);
CREATE TABLE IF NOT EXISTS budgets (
    category TEXT NOT NULL,
    month TEXT NOT NULL,
    limit_cents INTEGER NOT NULL CHECK (limit_cents >= 0),
    PRIMARY KEY (category, month)
);
"""


def _cents(d: Decimal) -> int:
    return int((d * 100).to_integral_value())


def fingerprint(t: Transaction) -> str:
    raw = f"{t.date.isoformat()}|{t.description.lower()}|{t.amount}|{t.type}"
    return hashlib.sha256(raw.encode()).hexdigest()


def connect(path: Optional[Path] = None) -> sqlite3.Connection:
    p = Path(path) if path else DB_PATH
    if str(p) != ":memory:":
        p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def get_conn(path: Optional[Path] = None):
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def insert_transactions(conn: sqlite3.Connection, txs: Iterable[Transaction]) -> dict:
    """Insert, skipping duplicates. Returns {'inserted': n, 'duplicates': n}."""
    ins = dup = 0
    for t in txs:
        cur = conn.execute(
            "INSERT OR IGNORE INTO transactions"
            "(date,description,amount_cents,type,category,source,fingerprint) "
            "VALUES (?,?,?,?,?,?,?)",
            (t.date.isoformat(), t.description, _cents(t.amount), t.type,
             t.category, t.source, fingerprint(t)),
        )
        if cur.rowcount:
            ins += 1
        else:
            dup += 1
    conn.commit()
    return {"inserted": ins, "duplicates": dup}


def fetch_transactions(conn: sqlite3.Connection, start: Optional[str] = None,
                       end: Optional[str] = None) -> list[Transaction]:
    q, args = "SELECT * FROM transactions WHERE 1=1", []
    if start:
        q += " AND date >= ?"; args.append(start)
    if end:
        q += " AND date <= ?"; args.append(end)
    rows = conn.execute(q + " ORDER BY date, id", args).fetchall()
    return [
        Transaction(date=r["date"], description=r["description"],
                    amount=Decimal(r["amount_cents"]) / 100, type=r["type"],
                    category=r["category"], source=r["source"])
        for r in rows
    ]


def set_budget(conn: sqlite3.Connection, category: str, month: str, limit: Decimal) -> None:
    if limit < 0:
        raise ValueError("budget limit must be >= 0")
    conn.execute(
        "INSERT INTO budgets(category,month,limit_cents) VALUES (?,?,?) "
        "ON CONFLICT(category,month) DO UPDATE SET limit_cents=excluded.limit_cents",
        (category, month, _cents(Decimal(limit))),
    )
    conn.commit()


def get_budgets(conn: sqlite3.Connection, month: str) -> dict[str, Decimal]:
    rows = conn.execute("SELECT category, limit_cents FROM budgets WHERE month=?", (month,))
    return {r["category"]: Decimal(r["limit_cents"]) / 100 for r in rows}
