from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from pyspark.sql import functions as F

from generator.__main__ import write
from generator.config import Scale
from generator.core_banking import OP_DELETE, generate
from spark_jobs.bronze_to_silver import KEYS, current_view, key_checksum, run
from spark_jobs.session import get_spark
from spark_jobs.synapse_main import run_lake

TINY = Scale(customers=300, transactions=3_000, mule_networks=3)


@pytest.fixture(scope="module")
def spark():
    session = get_spark(local=True)
    yield session
    session.stop()


@pytest.fixture(scope="module")
def lake(tmp_path_factory, spark):
    root = tmp_path_factory.mktemp("lake")
    output = generate(TINY, seed=11)
    write(output, root)
    bronze, silver = str(root / "bronze" / "core_banking"), str(root / "silver")
    run(spark, bronze, silver)
    return {"output": output, "root": root, "bronze": bronze, "silver": silver}


def _fingerprint(spark, silver: str) -> dict[str, tuple]:
    # The amount sum catches a replay that overwrites a backdated correction with its older value.
    result = {}
    for table, key in KEYS.items():
        df = current_view(spark, f"{silver}/{table}")
        amount = F.sum("amount_minor") if "amount_minor" in df.columns else F.lit(0)
        row = df.agg(F.count("*"), key_checksum(key), amount).first()
        result[table] = (row[0], int(row[1]), row[2])
    return result


def test_silver_tables_stay_readable_by_snowflake(spark, lake):
    for table in KEYS:
        detail = spark.sql(f"DESCRIBE DETAIL delta.`{lake['silver']}/{table}`").first()
        assert detail["properties"].get("delta.enableDeletionVectors") == "false"
        assert detail["minReaderVersion"] == 1


def test_replaying_batches_leaves_silver_unchanged(spark, tmp_path):
    # Own lake: replay mutates silver when broken, and must not spill into the other tests.
    write(generate(TINY, seed=11), tmp_path)
    bronze, silver = str(tmp_path / "bronze" / "core_banking"), str(tmp_path / "silver")
    run(spark, bronze, silver)
    before = _fingerprint(spark, silver)
    run(spark, bronze, silver, batches=[2])
    run(spark, bronze, silver, batches=[0])  # older inserts must not resurrect deleted keys
    assert _fingerprint(spark, silver) == before


def test_cdc_delete_removes_row_from_current_view(spark, lake):
    deleted = [
        r["transaction_id"]
        for r in lake["output"].batches[1]["transactions"].to_pylist()
        if r["__$operation"] == OP_DELETE
    ]
    assert deleted
    current = current_view(spark, f"{lake['silver']}/transactions")
    assert current.filter(F.col("transaction_id").isin(deleted)).count() == 0


def test_silver_totals_equal_source_control_totals(spark, lake):
    control = lake["output"].control_totals.to_pylist()
    last = max(r["batch"] for r in control)
    for table, key in KEYS.items():
        df = current_view(spark, f"{lake['silver']}/{table}")
        expected = {
            r["business_date"]: (r["row_count"], r["amount_minor_sum"], int(r["key_checksum"]))
            for r in control
            if r["batch"] == last and r["table"] == table
        }
        if "booking_date" in df.columns:
            rows = df.groupBy("booking_date").agg(F.count("*"), F.sum("amount_minor"), key_checksum(key)).collect()
            actual = {r[0]: (r[1], r[2], int(r[3])) for r in rows}
        else:
            row = df.agg(F.count("*"), key_checksum(key)).first()
            actual = {None: (row[0], 0, int(row[1]))}
        assert actual == expected, table


def test_new_source_column_arrives_without_code_change(spark, tmp_path):
    output = generate(TINY, seed=5)
    write(output, tmp_path)
    customers = Path(tmp_path, "bronze", "core_banking", "customers")
    drifted = output.batches[1]["customers"]
    drifted = drifted.append_column("risk_flag", pa.array(["HIGH"] * drifted.num_rows))
    pq.write_table(drifted, customers / "batch_0001.parquet")

    run(spark, str(tmp_path / "bronze" / "core_banking"), str(tmp_path / "silver"))

    silver = current_view(spark, f"{tmp_path}/silver/customers")
    assert "risk_flag" in silver.columns
    changed = set(drifted["customer_id"].to_pylist())
    flagged = {r.customer_id for r in silver.filter(F.col("risk_flag") == "HIGH").select("customer_id").collect()}
    assert flagged == changed


def test_synapse_entry_point_lists_batches_through_hadoop_and_builds_the_same_silver(spark, lake, tmp_path):
    silver = str(tmp_path / "silver")
    # Bronze as a URI, so the files are listed through Hadoop as on abfss; silver as a plain path, since Delta tells
    # file:/// and file:/ apart when it creates a table.
    run_lake(spark, Path(lake["bronze"]).as_uri(), silver)
    assert _fingerprint(spark, silver) == _fingerprint(spark, lake["silver"])
