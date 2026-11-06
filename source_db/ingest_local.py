"""Local stand-in for the ADF ingestion pipeline (PLAN-002 D4).

Runs the sequence the pipeline runs, with the same SQL: for each row of etl.cdc_tables, etl.open_window, the
net-changes query rendered from sql/net_changes.sql when the window has changes, a Parquet file in bronze named
by window id (the layout spark_jobs.bronze_to_silver reads), then etl.commit_window.
"""

import argparse
import datetime
import decimal
import re
from pathlib import Path
from string import Template

import pyarrow as pa
import pyarrow.parquet as pq
import pyodbc

from source_db.connection import DATABASE, connect

NET_CHANGES = Template((Path(__file__).parent / "sql" / "net_changes.sql").read_text())
LSN_COLUMN = "__$start_lsn"


def render_net_changes(capture_instance: str, from_lsn: str, to_lsn: str) -> str:
    if not re.fullmatch(r"\w+", capture_instance) or not all(
        re.fullmatch(r"0x[0-9A-F]{20}", v) for v in (from_lsn, to_lsn)
    ):
        raise ValueError(f"refusing to render net changes for {capture_instance!r} {from_lsn!r} {to_lsn!r}")
    return NET_CHANGES.substitute(capture_instance=capture_instance, from_lsn=from_lsn, to_lsn=to_lsn)


def _arrow_type(name: str, type_code: type, precision: int, scale: int) -> pa.DataType:
    if name == LSN_COLUMN:
        return pa.binary(10)
    if type_code is bool:
        return pa.bool_()
    if type_code is int:
        return pa.int32() if precision <= 10 else pa.int64()  # tinyint, smallint, int vs bigint
    if type_code is decimal.Decimal:
        return pa.decimal128(precision, scale)
    if type_code is datetime.datetime:
        return pa.timestamp("us")
    return {
        str: pa.string(),
        bytes: pa.binary(),
        bytearray: pa.binary(),  # pyodbc's type for varbinary
        datetime.date: pa.date32(),
        float: pa.float64(),
    }[type_code]


def fetch_arrow(cursor: pyodbc.Cursor) -> pa.Table:
    """Result set to Arrow with types taken from the SQL columns, so a new source column needs no code change."""
    description = cursor.description
    rows = cursor.fetchall()
    columns = list(zip(*rows, strict=True)) if rows else [()] * len(description)
    return pa.table(
        {
            d[0]: pa.array(values, _arrow_type(d[0], d[1], d[4], d[5]))
            for d, values in zip(description, columns, strict=True)
        }
    )


def ingest(conn: pyodbc.Connection, bronze_root: Path, commit: bool = True) -> dict[str, int]:
    """Land every table's open window in bronze; return rows landed per table. commit=False models a pipeline
    that fails after landing and before committing its watermark."""
    landed = {}
    tables = [row.table_name for row in conn.execute("select table_name from etl.cdc_tables order by table_name")]
    for table in tables:
        window = conn.execute("exec etl.open_window @table_name = ?", table).fetchone()
        if window.change_count == 0:
            continue
        query = render_net_changes(window.capture_instance, window.from_lsn, window.to_lsn)
        changes = fetch_arrow(conn.execute(query))
        path = bronze_root / table / f"batch_{window.window_id:04d}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(changes, path)
        landed[table] = changes.num_rows
        if commit:
            conn.execute(
                "exec etl.commit_window @table_name = ?, @window_id = ?, @to_lsn = ?",
                table,
                window.window_id,
                window.to_lsn,
            )
    return landed


def main() -> None:
    parser = argparse.ArgumentParser(description="Land CDC net changes from the source database in bronze.")
    parser.add_argument("--bronze", type=Path, required=True)
    parser.add_argument("--database", default=DATABASE)
    args = parser.parse_args()
    for table, rows in ingest(connect(args.database, autocommit=True), args.bronze).items():
        print(f"{table}: {rows} rows landed")


if __name__ == "__main__":
    main()
