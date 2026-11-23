"""Synapse smoke job (PLAN-002 WU-09, A5): the runtime the session's Spark pool really has.

Writes one row (Java and Spark versions) as a new Delta table with the pool's default properties; the commit
records the Delta version (`engineInfo`) and the protocol shows which table features are on by default.
scripts/smoke.py reads the table back from the lake.
Usage: smoke_job.py <table path>
"""

import sys

from pyspark.sql import SparkSession

from spark_jobs.session import get_spark


def write_runtime(spark: SparkSession, path: str) -> None:
    java = spark.sparkContext._jvm.java.lang.System.getProperty("java.version")
    row = spark.createDataFrame([(java, spark.version)], "java_version string, spark_version string")
    row.write.format("delta").mode("overwrite").save(path)
    spark.sql(f"show tblproperties delta.`{path}`").show(truncate=False)


if __name__ == "__main__":
    write_runtime(get_spark(local=False), sys.argv[1])
