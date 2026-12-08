"""Interim loader (dev only): copy local Delta silver into the RAW schema of Postgres or Snowflake.

Silver is read with delta-rs, tombstones included, so the vault can record deletes. Each load replaces the RAW
table (truncate-and-load) and then verifies row count and `sum(amount_minor)` of live rows against silver;
any mismatch exits non-zero. Never part of the Azure run (`make demo` reads silver through Iceberg there).
"""

import argparse
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq
from deltalake import DeltaTable

TABLES = ("customers", "accounts", "transactions")

_PG_TYPES = {pa.int64(): "bigint", pa.int32(): "integer", pa.string(): "text", pa.large_string(): "text",
             pa.date32(): "date", pa.bool_(): "boolean"}  # fmt: skip
_SF_TYPES = {pa.int64(): "number(19,0)", pa.int32(): "number(10,0)", pa.string(): "varchar",
             pa.large_string(): "varchar", pa.date32(): "date", pa.bool_(): "boolean"}  # fmt: skip


@dataclass(frozen=True)
class Totals:
    rows: int
    live_rows: int
    live_amount: int

    @classmethod
    def of(cls, table: pa.Table) -> "Totals":
        live = table.filter(pc.invert(table["_is_deleted"]))
        amount = pc.sum(live["amount_minor"]).as_py() if "amount_minor" in live.column_names else 0
        return cls(table.num_rows, live.num_rows, amount or 0)


def snapshot(silver_table: str) -> pa.Table:
    """Silver as one Arrow table. The binary LSN becomes a hex string, which both targets store as text."""
    table = DeltaTable(silver_table).to_pyarrow_table()
    lsn = table.column_names.index("_source_lsn")
    hex_lsn = pa.array([v.hex() if v is not None else None for v in table["_source_lsn"].to_pylist()], pa.string())
    return table.set_column(lsn, "_source_lsn", hex_lsn)


def ddl_columns(schema: pa.Schema, types: dict[pa.DataType, str]) -> str:
    unsupported = [f"{f.name}: {f.type}" for f in schema if f.type not in types]
    if unsupported:
        raise TypeError(f"no RAW type for {', '.join(unsupported)}")
    return ", ".join(f"{f.name} {types[f.type]}" for f in schema)


class Postgres:
    def __init__(self):
        import psycopg2

        self.conn = psycopg2.connect(
            host=os.environ.get("PGHOST", "localhost"),
            port=os.environ.get("PGPORT", "5432"),
            user=os.environ.get("PGUSER", "aml"),
            password=os.environ.get("PGPASSWORD", ""),
            dbname=os.environ.get("PGDATABASE", "aml"),
        )

    def load(self, name: str, table: pa.Table) -> None:
        with tempfile.TemporaryDirectory() as tmp, self.conn, self.conn.cursor() as cur:
            path = Path(tmp, f"{name}.csv")
            pacsv.write_csv(table, path, pacsv.WriteOptions(include_header=True))
            cur.execute("create schema if not exists raw")
            cur.execute(f"drop table if exists raw.{name} cascade")  # dbt staging views are rebuilt on every run
            cur.execute(f"create table raw.{name} ({ddl_columns(table.schema, _PG_TYPES)})")
            with path.open() as f:
                cur.copy_expert(f"copy raw.{name} from stdin with (format csv, header true)", f)

    def totals(self, name: str, has_amount: bool) -> Totals:
        amount = "coalesce(sum(amount_minor) filter (where not _is_deleted), 0)" if has_amount else "0"
        with self.conn, self.conn.cursor() as cur:
            cur.execute(f"select count(*), count(*) filter (where not _is_deleted), {amount} from raw.{name}")
            return Totals(*(int(v) for v in cur.fetchone()))


def snowflake_private_key():
    """The encrypted key at SNOWFLAKE_PRIVATE_KEY_PATH, decrypted in memory (PLAN-002 A6).

    Passed to the connector as a key object, not a path: under Docker Desktop on Windows the bind-mounted key file
    reads as mode 0777, and connector 5.x refuses a key file writable by others. The key stays encrypted on disk.
    """
    from cryptography.hazmat.primitives import serialization

    data = Path(os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"]).read_bytes()
    return serialization.load_pem_private_key(data, password=os.environ["SNOWFLAKE_PRIVATE_KEY_PASSPHRASE"].encode())


class Snowflake:
    def __init__(self, role: str | None = None):
        import snowflake.connector

        self.conn = snowflake.connector.connect(
            account=os.environ["SNOWFLAKE_ACCOUNT"],
            user=os.environ["SNOWFLAKE_USER"],
            authenticator="SNOWFLAKE_JWT",
            private_key=snowflake_private_key(),
            role=role or os.environ.get("SNOWFLAKE_ROLE") or "LOADER",
            warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE") or "AML_WH",
            database=os.environ.get("SNOWFLAKE_DATABASE") or "AML",
            schema="RAW",
        )

    def load(self, name: str, table: pa.Table) -> None:
        cur = self.conn.cursor()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, f"{name}.parquet")
            pq.write_table(table, path)
            cur.execute(f"create or replace table raw.{name} ({ddl_columns(table.schema, _SF_TYPES)})")
            cur.execute(f"put 'file://{path.as_posix()}' @~/aml_load/ overwrite = true auto_compress = false")
            cur.execute(
                f"copy into raw.{name} from @~/aml_load/{path.name} file_format = (type = parquet) "
                "match_by_column_name = case_insensitive purge = true"
            )

    def totals(self, name: str, has_amount: bool) -> Totals:
        amount = "coalesce(sum(iff(_is_deleted, 0, amount_minor)), 0)" if has_amount else "0"
        row = self.conn.cursor().execute(f"select count(*), count_if(not _is_deleted), {amount} from raw.{name}")
        return Totals(*(int(v) for v in row.fetchone()))


TARGETS = {"postgres": Postgres, "snowflake": Snowflake}


def load(target, silver_root: str) -> list[str]:
    """Load every table; return one message per mismatch (empty when RAW equals silver)."""
    mismatches = []
    for name in TABLES:
        table = snapshot(f"{silver_root}/{name}")
        target.load(name, table)
        expected, actual = Totals.of(table), target.totals(name, "amount_minor" in table.column_names)
        status = "ok" if actual == expected else "MISMATCH"
        print(f"{name}: silver {expected} raw {actual} {status}")
        if actual != expected:
            mismatches.append(f"{name}: silver {expected} != raw {actual}")
    return mismatches


def main() -> int:
    parser = argparse.ArgumentParser(description="Load local Delta silver into RAW and verify totals.")
    parser.add_argument("--target", choices=sorted(TARGETS), required=True)
    parser.add_argument("--silver", required=True)
    args = parser.parse_args()
    mismatches = load(TARGETS[args.target](), str(Path(args.silver).resolve()))
    for message in mismatches:
        print(message, file=sys.stderr)
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
