"""Synapse entry point of the bronze -> silver merge (PLAN-002 WU-13): the same merge on abfss paths.

bronze_to_silver.run globs a local directory, so the batch files are listed here through Spark's Hadoop file system.
scripts/demo.py submits this file with the spark_jobs package as --python-files.
Usage: synapse_main.py <bronze root> <silver root>
"""

import sys

from pyspark.sql import SparkSession

from spark_jobs.bronze_to_silver import KEYS, merge_batch
from spark_jobs.session import get_spark


def batch_files(spark: SparkSession, directory: str) -> list[str]:
    """batch_<window id>.parquet files in window order; none when the directory does not exist."""
    jvm = spark.sparkContext._jvm
    path = jvm.org.apache.hadoop.fs.Path(directory)
    fs = path.getFileSystem(spark.sparkContext._jsc.hadoopConfiguration())
    if not fs.exists(path):
        return []
    files = [status.getPath().toString() for status in fs.listStatus(path)]
    return sorted(f for f in files if f.rsplit("/", 1)[-1].startswith("batch_") and f.endswith(".parquet"))


def run_lake(spark: SparkSession, bronze_root: str, silver_root: str) -> None:
    for table, key in KEYS.items():
        for file in batch_files(spark, f"{bronze_root}/{table}"):
            merge_batch(spark, spark.read.parquet(file), f"{silver_root}/{table}", key)


if __name__ == "__main__":
    bronze, silver = sys.argv[1:3]
    run_lake(get_spark(local=False), bronze, silver)
