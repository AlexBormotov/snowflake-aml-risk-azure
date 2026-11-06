"""Replay the generated CDC batches through the local slice: silver (Spark), RAW (Postgres), vault and mart (dbt).

One Spark session serves every batch. Each batch's dbt run gets the batch's position on the synthetic business
clock as `load_ts`, so satellite history and the PIT line up with booking dates:
  batch 0 (initial snapshot)  -> EPOCH, the start of synthetic history
  batch b >= 1                -> first day of the batch's booking window
"""

import argparse
import json
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from generator.core_banking import BATCH_DAYS, EPOCH, SNAPSHOT_DAYS
from loader.load_dev import Postgres, Snowflake, load
from spark_jobs.bronze_to_silver import run
from spark_jobs.session import get_spark

DBT = ["dbt"]  # project and profiles dirs come from DBT_PROJECT_DIR / DBT_PROFILES_DIR (Makefile)
# dbt target -> RAW loader for the same warehouse
LOADERS = {"local": Postgres, "dev": Snowflake}


def batch_load_ts(batch: int) -> date:
    epoch = EPOCH.astype(date)
    return epoch if batch == 0 else epoch + timedelta(days=SNAPSHOT_DAYS + (batch - 1) * BATCH_DAYS)


def batches(bronze: Path) -> list[int]:
    return sorted(int(p.stem.split("_")[1]) for p in (bronze / "customers").glob("batch_*.parquet"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--generated", required=True, help="generator output directory")
    parser.add_argument("--silver", required=True)
    parser.add_argument("--target", choices=sorted(LOADERS), default="local", help="dbt target")
    args = parser.parse_args()

    bronze = Path(args.generated, "bronze", "core_banking").resolve()
    silver = Path(args.silver).resolve()
    shutil.rmtree(silver, ignore_errors=True)  # a replay always starts from an empty lake and vault
    subprocess.run([*DBT, "deps", "--quiet"], check=True)

    spark = get_spark(local=True)
    try:
        for batch in batches(bronze):
            load_ts = batch_load_ts(batch).isoformat()
            print(f"--- batch {batch} (load_ts {load_ts})", flush=True)
            run(spark, str(bronze), str(silver), [batch])
            mismatches = load(LOADERS[args.target](), str(silver))
            if mismatches:
                print("\n".join(mismatches), file=sys.stderr)
                return 1
            command = [*DBT, "build", "--target", args.target, "--vars", json.dumps({"load_ts": load_ts})]
            if batch == 0:
                command.append("--full-refresh")
            subprocess.run(command, check=True)
    finally:
        spark.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
