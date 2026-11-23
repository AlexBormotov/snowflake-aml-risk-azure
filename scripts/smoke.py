"""make smoke (PLAN-002 WU-09, A5): what the session's Azure resources really give, before `make demo` relies on it.

After `make up`: runs spark_jobs/smoke_job.py on the pool and reports the Java, Spark and Delta versions, the
protocol and properties a new Delta table gets, and the cold start (submit to running). Then resets the source
database (D5) and requires CDC enabled on it. A zero Spark quota shows earlier, as `make up` failing to create the pool.
"""

import os
import sys
from pathlib import Path

from deltalake import DeltaTable

from scripts import session
from scripts.demo import POLL_S, _abfss, run_spark_job


def runtime_report(table: DeltaTable) -> dict[str, str]:
    row = table.to_pyarrow_table().to_pylist()[0]
    protocol = table.protocol()
    features = sorted(set(protocol.reader_features or []) | set(protocol.writer_features or []))
    properties = sorted(table.metadata().configuration.items())
    return {
        "java": row["java_version"],
        "spark": row["spark_version"],
        "delta": table.history(1)[0]["engineInfo"],
        "protocol": f"reader {protocol.min_reader_version}, writer {protocol.min_writer_version}",
        "table features": ", ".join(features) or "none",
        "properties": ", ".join(f"{key}={value}" for key, value in properties) or "none",
    }


def cdc_tables() -> int:
    """Reset the source (D5) and count its CDC change tables; 0 when CDC is not enabled on the database."""
    from source_db.connection import connect
    from source_db.seed import reset

    conn = connect()
    reset(conn)
    enabled = conn.execute("select is_cdc_enabled from sys.databases where name = db_name()").fetchval()
    count = conn.execute("select count(*) from cdc.change_tables").fetchval() if enabled else 0
    conn.close()
    return count


def main() -> int:
    from source_db.seed import KEYS

    outputs = session.session_outputs()
    os.environ["AZURE_SQL_SERVER"] = outputs["sql_server_fqdn"]
    os.environ["AZURE_SQL_DATABASE"] = outputs["sql_database_name"]
    table = _abfss("synapse", outputs["lake_storage_account_name"], "smoke/runtime")

    cold_start = run_spark_job(outputs, Path("spark_jobs/smoke_job.py"), table)
    for name, value in runtime_report(DeltaTable(table, storage_options={"use_azure_cli": "true"})).items():
        print(f"{name:<16}{value}")
    print(f"{'cold start':<16}{cold_start:.0f} s, submit to running (polled every {POLL_S} s)")
    count = cdc_tables()
    print(f"{'cdc':<16}{count} of {len(KEYS)} core tables captured")
    return 0 if count == len(KEYS) else 1


if __name__ == "__main__":
    sys.exit(main())
