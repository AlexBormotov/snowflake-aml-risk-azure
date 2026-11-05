"""Merge CDC net-change batches (bronze) into Delta silver tables holding the current source state.

Deletes are kept as tombstones (`_is_deleted`) and every row carries the LSN of the change that produced it.
A change is applied only when its LSN is newer than the row's, so replaying any batch or LSN window is a no-op:
a physically deleted key would be resurrected by replaying its older insert.
"""

import argparse
from pathlib import Path

from delta.tables import DeltaTable
from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from spark_jobs.session import get_spark

KEYS = {"customers": "customer_id", "accounts": "account_id", "transactions": "transaction_id"}
LSN, OPERATION, UPDATE_MASK = "__$start_lsn", "__$operation", "__$update_mask"
OP_DELETE = 1
META_COLUMNS = ["_source_lsn", "_is_deleted"]


def _latest_change_per_key(bronze: DataFrame, key: str) -> DataFrame:
    latest = Window.partitionBy(key).orderBy(F.col(LSN).desc())
    return (
        bronze.withColumn("_rn", F.row_number().over(latest))
        .filter("_rn = 1")
        .withColumn("_source_lsn", F.col(LSN))
        .withColumn("_is_deleted", F.col(OPERATION) == OP_DELETE)
        .drop("_rn", LSN, OPERATION, UPDATE_MASK)
    )


def merge_batch(spark: SparkSession, bronze: DataFrame, silver_path: str, key: str) -> None:
    changes = _latest_change_per_key(bronze, key)
    if not DeltaTable.isDeltaTable(spark, silver_path):
        # Explicit, so a Delta version or platform default cannot switch deletion vectors on under Snowflake.
        (
            DeltaTable.create(spark)
            .location(silver_path)
            .addColumns(changes.schema)
            .property("delta.enableDeletionVectors", "false")
            .execute()
        )
    spark.conf.set("spark.databricks.delta.schema.autoMerge.enabled", "true")
    (
        DeltaTable.forPath(spark, silver_path)
        .alias("t")
        .merge(changes.alias("s"), f"t.{key} = s.{key}")
        .whenMatchedUpdateAll(condition="s._source_lsn > t._source_lsn")
        .whenNotMatchedInsertAll()
        .execute()
    )


def current_view(spark: SparkSession, silver_path: str) -> DataFrame:
    return spark.read.format("delta").load(silver_path).filter(~F.col("_is_deleted")).drop(*META_COLUMNS)


def key_checksum(key_column: str):
    """Same value as generator.checksum.key_hash, summed; see that function for the contract."""
    hashed = F.conv(F.substring(F.md5(F.col(key_column).cast("string")), 1, 15), 16, 10).cast("decimal(38,0)")
    return F.sum(hashed).cast("decimal(38,0)")


def run(spark: SparkSession, bronze_root: str, silver_root: str, batches: list[int] | None = None) -> None:
    for table, key in KEYS.items():
        files = sorted(Path(bronze_root, table).glob("batch_*.parquet"))
        if batches is not None:
            files = [f for f in files if int(f.stem.split("_")[1]) in batches]
        for file in files:
            merge_batch(spark, spark.read.parquet(str(file)), f"{silver_root}/{table}", key)


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge bronze CDC batches into Delta silver.")
    parser.add_argument("--bronze", required=True)
    parser.add_argument("--silver", required=True)
    parser.add_argument("--batch", type=int, action="append", help="apply only these batches (repeatable)")
    parser.add_argument("--local", action="store_true")
    args = parser.parse_args()
    bronze, silver = args.bronze, args.silver
    if args.local:  # Delta reads a relative path as a table name
        bronze, silver = str(Path(bronze).resolve()), str(Path(silver).resolve())
    run(get_spark(args.local), bronze, silver, args.batch)


if __name__ == "__main__":
    main()
