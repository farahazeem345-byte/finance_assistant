import argparse

from .db import get_conn, init_db, insert_transactions
from .ingest import IngestError, ingest_file


def main() -> int:
    ap = argparse.ArgumentParser(description="Import transactions from CSV/Excel")
    ap.add_argument("file")
    ap.add_argument("--db", default=None)
    a = ap.parse_args()
    try:
        txs, errs = ingest_file(a.file)
    except IngestError as e:
        print(f"Error: {e}")
        return 1
    with get_conn(a.db) as conn:
        init_db(conn)
        res = insert_transactions(conn, txs)
    print(f"Inserted {res['inserted']}, duplicates {res['duplicates']}, invalid rows {len(errs)}")
    for e in errs[:10]:
        print(f"  row {e['row']}: {e['error']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
