"""Expose the session's Delta silver tables to dbt in Snowflake schema SILVER (PLAN-002 D3, A4).

Per table, as TRANSFORMER: an Iceberg table over the Delta log (`SILVER.<T>_DELTA`, replaced, since every session
has a new lake), then the view `SILVER.<T>` that dbt reads. The view selects each column by the exact name Snowflake
reports and aliases it unquoted, so the dbt models resolve the same columns whatever case the Delta names keep.
"""

import re

TABLES = ("customers", "accounts", "transactions")
EXTERNAL_VOLUME = "AML_LAKE"
CATALOG = "AML_DELTA"
SILVER_PREFIX = "core_banking"  # silver/<prefix>/<table>, written by spark_jobs.synapse_main
UNQUOTED = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*")


def iceberg_sql(table: str) -> str:
    return (
        f"create or replace iceberg table silver.{table}_delta external_volume = '{EXTERNAL_VOLUME}' "
        f"catalog = '{CATALOG}' base_location = '{SILVER_PREFIX}/{table}/' auto_refresh = false"
    )


def view_sql(table: str, columns: list[str]) -> str:
    selected = []
    for column in columns:
        if not UNQUOTED.fullmatch(column):
            raise ValueError(f"silver.{table}: column {column!r} cannot be aliased as an unquoted identifier")
        quoted = '"' + column.replace('"', '""') + '"'
        selected.append(f"{quoted} as {column}")
    return f"create or replace view silver.{table} as select {', '.join(selected)} from silver.{table}_delta"


def refresh(conn) -> None:
    cursor = conn.cursor()
    for table in TABLES:
        cursor.execute(iceberg_sql(table))
        columns = [row[0] for row in cursor.execute(f"describe table silver.{table}_delta").fetchall()]
        cursor.execute(view_sql(table, columns))
        print(f"silver.{table}: {len(columns)} columns", flush=True)


if __name__ == "__main__":
    from loader.load_dev import Snowflake

    refresh(Snowflake(role="TRANSFORMER").conn)
