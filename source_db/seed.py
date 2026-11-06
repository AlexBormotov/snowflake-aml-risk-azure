"""Reset the core banking source and apply the generator's CDC batches to it as DML (PLAN-002 D5).

Each batch is one transaction of deletes, updates and inserts, so CDC captures real changes and a window over one
batch yields the net changes the generator emitted for it.
"""

import argparse
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pyodbc

from source_db.connection import DATABASE, connect, run_script

SQL = Path(__file__).parent / "sql"
KEYS = {"customers": "customer_id", "accounts": "account_id", "transactions": "transaction_id"}
OP_DELETE, OP_INSERT, OP_UPDATE = 1, 2, 4
CDC_COLUMNS = ("__$start_lsn", "__$operation", "__$update_mask")


def capture_instance(table: str) -> str:
    return f"dbo_{table}"


def reset(conn: pyodbc.Connection) -> None:
    """Drop and recreate tables, CDC and the control table; nothing in the source survives between sessions."""
    if conn.execute("select is_cdc_enabled from sys.databases where name = db_name()").fetchval():
        conn.execute("exec sys.sp_cdc_disable_db")
    # Every dbo table, not only KEYS: a table added through the control table must not outlive the session either.
    source_tables = [r.name for r in conn.execute("select name from sys.tables where schema_id = schema_id('dbo')")]
    for statement in (
        "drop procedure if exists etl.open_window",
        "drop procedure if exists etl.commit_window",
        "drop procedure if exists etl.count_changes",
        "drop procedure if exists etl.rotate_capture_instance",
        "drop table if exists etl.cdc_tables",
        "drop schema if exists etl",
        *(f"drop table dbo.[{table.replace(']', ']]')}]" for table in source_tables),
    ):
        conn.execute(statement)
    run_script(conn, SQL / "schema.sql")
    run_script(conn, SQL / "etl.sql")
    conn.execute("exec sys.sp_cdc_enable_db")
    for table in KEYS:
        enable_cdc(conn, table)
    conn.commit()


def enable_cdc(conn: pyodbc.Connection, table: str) -> None:
    """Capture a dbo table with net changes and list it for ingestion: adding a source table is this one call."""
    conn.execute(
        "exec sys.sp_cdc_enable_table @source_schema = N'dbo', @source_name = ?, @role_name = null, "
        "@supports_net_changes = 1, @capture_instance = ?",
        table,
        capture_instance(table),
    )
    conn.execute(
        "insert into etl.cdc_tables (table_name, capture_instance) values (?, ?)", table, capture_instance(table)
    )


def add_column(conn: pyodbc.Connection, table: str, column_ddl: str) -> None:
    """Schema drift at the source: add a column, then rotate the capture instance so CDC captures it."""
    conn.execute(f"alter table dbo.{table} add {column_ddl}")
    conn.execute("exec etl.rotate_capture_instance @table_name = ?", table)
    conn.commit()


def _newest_capture_instance(conn: pyodbc.Connection, table: str) -> str:
    return conn.execute(
        "select top 1 capture_instance from cdc.change_tables where source_object_id = object_id(?) "
        "order by create_date desc",
        f"dbo.{table}",
    ).fetchval()


def _rows(table: pa.Table, columns: list[str]) -> list[tuple]:
    return list(zip(*(table.column(c).to_pylist() for c in columns), strict=True))


def _executemany(conn: pyodbc.Connection, sql: str, rows: list[tuple]) -> None:
    if rows:
        cursor = conn.cursor()
        cursor.fast_executemany = True
        cursor.executemany(sql, rows)


def apply_batch(conn: pyodbc.Connection, name: str, changes: pa.Table) -> None:
    """Apply one generator batch of one table as DML, without committing."""
    key = KEYS[name]
    columns = [c for c in changes.column_names if c not in CDC_COLUMNS]
    op = changes.column("__$operation").to_numpy()
    deleted, updated, inserted = (changes.filter(pa.array(op == code)) for code in (OP_DELETE, OP_UPDATE, OP_INSERT))

    conn.execute(f"select top 0 {', '.join(columns)} into #stage from dbo.{name}")
    placeholders = ", ".join("?" * len(columns))
    _executemany(conn, f"insert into #stage ({', '.join(columns)}) values ({placeholders})", _rows(deleted, columns))
    conn.execute(f"delete t from dbo.{name} as t inner join #stage as s on s.{key} = t.{key}")
    conn.execute("truncate table #stage")
    _executemany(conn, f"insert into #stage ({', '.join(columns)}) values ({placeholders})", _rows(updated, columns))
    assignments = ", ".join(f"t.{c} = s.{c}" for c in columns if c != key)
    conn.execute(f"update t set {assignments} from dbo.{name} as t inner join #stage as s on s.{key} = t.{key}")
    conn.execute("drop table #stage")
    _executemany(
        conn, f"insert into dbo.{name} ({', '.join(columns)}) values ({placeholders})", _rows(inserted, columns)
    )


def apply_and_capture(conn: pyodbc.Connection, batch: dict[str, pa.Table], timeout_s: float = 180) -> None:
    """Apply a batch as one transaction and wait until CDC has captured it.

    Capture is asynchronous (SQL Agent locally, a built-in scheduler on Azure SQL). It processes whole transactions,
    so once the batch's last change appears in its change table after the pre-batch maximum LSN, all of it has.
    """
    # NULL until CDC has captured anything in this database.
    before = conn.execute("select coalesce(sys.fn_cdc_get_max_lsn(), 0x00000000000000000000)").fetchval()
    last = None
    for name, changes in batch.items():
        apply_batch(conn, name, changes)
        if changes.num_rows:
            last = (name, changes.column(KEYS[name])[-1].as_py())
    conn.commit()
    if last is None:
        return
    name, key_value = last
    instance = _newest_capture_instance(conn, name)
    probe = f"select count(*) from cdc.[{instance}_CT] where {KEYS[name]} = ? and __$start_lsn > ?"
    deadline = time.monotonic() + timeout_s
    while not conn.execute(probe, key_value, before).fetchval():
        conn.commit()  # end the read transaction so the next poll sees new captures
        if time.monotonic() > deadline:
            raise TimeoutError(f"CDC did not capture the batch within {timeout_s} s")
        time.sleep(1)
    conn.commit()


def read_batches(generated: Path) -> list[dict[str, pa.Table]]:
    bronze = generated / "bronze" / "core_banking"
    count = len(list((bronze / "customers").glob("batch_*.parquet")))
    return [{name: pq.read_table(bronze / name / f"batch_{b:04d}.parquet") for name in KEYS} for b in range(count)]


def main() -> None:
    parser = argparse.ArgumentParser(description="Reset the source database and apply generated CDC batches.")
    parser.add_argument("--generated", type=Path, default=Path("data/generated"))
    parser.add_argument("--database", default=DATABASE)
    args = parser.parse_args()
    conn = connect(args.database)
    reset(conn)
    for number, batch in enumerate(read_batches(args.generated)):
        apply_and_capture(conn, batch)
        print(f"batch {number}: applied and captured")


if __name__ == "__main__":
    main()
