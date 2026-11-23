"""Reconcile core banking transactions per business date across source, silver and mart.

Each layer yields, per booking date, (row count, sum(amount_minor), key checksum) of live transactions:
  source  the source database (--source-db, the Azure session) or the control totals the generator computed from
          source state after the last batch (--control, the local slice)
  silver  the Delta silver table (current view)
  mart    mart_customer_account_daily, debit side (every transfer has exactly one debit account)
Comparison is exact integer equality. One audit row per layer pair and date goes to AUDIT.RECONCILIATION with both
sides and a run id; the run exits non-zero when any pair differs and names the first differing layer.
"""

import argparse
import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from itertools import pairwise

import pyarrow.compute as pc
import pyarrow.parquet as pq
from deltalake import DeltaTable

from generator.checksum import key_hash

LAYERS = ("source", "silver", "mart")
Totals = tuple[int, int, int]  # row count, sum(amount_minor), key checksum


@dataclass(frozen=True)
class AuditRow:
    run_id: str
    checked_at: datetime
    business_date: date
    left_layer: str
    right_layer: str
    left: Totals | None
    right: Totals | None

    @property
    def matches(self) -> bool:
        return self.left == self.right


def source_totals(control_totals_path: str) -> dict[date, Totals]:
    control = pq.read_table(control_totals_path).to_pylist()
    last = max(r["batch"] for r in control)
    return {
        r["business_date"]: (r["row_count"], r["amount_minor_sum"], int(r["key_checksum"]))
        for r in control
        if r["batch"] == last and r["table"] == "transactions"
    }


# Same key checksum as generator.checksum.key_hash: the first 15 hex digits of md5 of the key's text form, read as a
# big-endian integer after a leading 0 pads them to 8 bytes.
SOURCE_DB_TOTALS_SQL = """
select booking_date, count(*), sum(amount_minor),
    sum(convert(decimal(38, 0), convert(bigint, convert(varbinary(8),
        '0' + left(convert(char(32), hashbytes('MD5', convert(varchar(20), transaction_id)), 2), 15), 2))))
from dbo.transactions
group by booking_date
"""


def source_db_totals(conn) -> dict[date, Totals]:
    return {row[0]: (int(row[1]), int(row[2]), int(row[3])) for row in conn.execute(SOURCE_DB_TOTALS_SQL).fetchall()}


def silver_totals(silver_transactions: str) -> dict[date, Totals]:
    # On the session lake (abfss://), as the `az login` identity.
    options = {"use_azure_cli": "true"} if silver_transactions.startswith("abfss://") else None
    table = DeltaTable(silver_transactions, storage_options=options).to_pyarrow_table(
        columns=["transaction_id", "amount_minor", "booking_date", "_is_deleted"]
    )
    table = table.filter(pc.invert(table["_is_deleted"]))
    totals: dict[date, list[int]] = {}
    columns = (table[c].to_pylist() for c in ("transaction_id", "amount_minor", "booking_date"))
    for tx, amount, day in zip(*columns, strict=True):
        entry = totals.setdefault(day, [0, 0, 0])
        entry[0] += 1
        entry[1] += amount
        entry[2] += key_hash(tx)
    return {day: tuple(v) for day, v in totals.items()}


MART_TOTALS_SQL = """
select booking_date, sum(debit_count), sum(debit_amount_minor), sum(debit_key_checksum)
from {mart}
group by booking_date
"""


def mart_totals(cursor, mart: str) -> dict[date, Totals]:
    cursor.execute(MART_TOTALS_SQL.format(mart=mart))
    return {row[0]: (int(row[1]), int(row[2]), int(row[3])) for row in cursor.fetchall()}


def compare(layers: dict[str, dict[date, Totals]], run_id: str, checked_at: datetime) -> list[AuditRow]:
    rows = []
    dates = sorted(set().union(*(totals.keys() for totals in layers.values())))
    for left, right in pairwise(LAYERS):
        for day in dates:
            rows.append(AuditRow(run_id, checked_at, day, left, right, layers[left].get(day), layers[right].get(day)))
    return rows


def first_differing_layer(rows: list[AuditRow]) -> str | None:
    """The right-hand layer of the earliest pair, in pipeline order, that has a mismatch."""
    for left, right in pairwise(LAYERS):
        if any(not r.matches for r in rows if (r.left_layer, r.right_layer) == (left, right)):
            return right
    return None


AUDIT_DDL = """
create table if not exists {audit}.reconciliation (
    run_id varchar(36), checked_at timestamp, table_name varchar(64), business_date date,
    left_layer varchar(16), right_layer varchar(16),
    left_row_count bigint, left_amount_minor bigint, left_key_checksum decimal(38, 0),
    right_row_count bigint, right_amount_minor bigint, right_key_checksum decimal(38, 0),
    matches boolean
)
"""


def write_audit(cursor, audit_schema: str, rows: list[AuditRow], placeholder: str) -> None:
    cursor.execute(AUDIT_DDL.format(audit=audit_schema))
    values = [
        (r.run_id, r.checked_at, "transactions", r.business_date, r.left_layer, r.right_layer,
         *(r.left or (None, None, None)), *(r.right or (None, None, None)), r.matches)
        for r in rows
    ]  # fmt: skip
    marks = ", ".join([placeholder] * 13)
    cursor.executemany(f"insert into {audit_schema}.reconciliation values ({marks})", values)


def _connect(target: str):
    """(connection, mart relation, audit schema, parameter placeholder) for the warehouse holding the mart."""
    if target == "postgres":
        from loader.load_dev import Postgres

        conn = Postgres().conn
        with conn.cursor() as cur:
            cur.execute("create schema if not exists audit")  # Terraform creates AUDIT on Snowflake
        return conn, "mart.mart_customer_account_daily", "audit", "%s"
    from loader.load_dev import Snowflake

    conn = Snowflake(role="TRANSFORMER").conn  # mapped to every segment, so the row access policy hides nothing
    return conn, "MART.MART_CUSTOMER_ACCOUNT_DAILY", "AUDIT", "%s"


def _source_db_totals() -> dict[date, Totals]:
    from source_db.connection import connect

    conn = connect()
    try:
        return source_db_totals(conn)
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Reconcile source, silver and mart totals per business date.")
    parser.add_argument("--target", choices=["postgres", "snowflake"], required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--control", help="control_totals.parquet from the generator")
    source.add_argument("--source-db", action="store_true", help="query the core banking source database")
    parser.add_argument("--silver", required=True, help="silver root holding the transactions Delta table")
    args = parser.parse_args()

    conn, mart, audit, placeholder = _connect(args.target)
    cursor = conn.cursor()
    layers = {
        "source": _source_db_totals() if args.source_db else source_totals(args.control),
        "silver": silver_totals(f"{args.silver}/transactions"),
        "mart": mart_totals(cursor, mart),
    }
    run_id = str(uuid.uuid4())
    rows = compare(layers, run_id, datetime.now(UTC).replace(tzinfo=None))
    write_audit(cursor, audit, rows, placeholder)
    conn.commit()

    failed = [r for r in rows if not r.matches]
    print(f"run {run_id}: {len(rows) - len(failed)} of {len(rows)} audit rows match")
    layer = first_differing_layer(rows)
    if layer:
        for r in failed[:10]:
            print(f"  {r.business_date} {r.left_layer}={r.left} {r.right_layer}={r.right}", file=sys.stderr)
        print(f"first differing layer: {layer}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
