"""make demo (PLAN-002 WU-13): one pass of the slice through the Azure session that `make up` created.

Steps: generate, clear the session lake, reset and seed the source (D5), run the ADF pipeline, merge bronze into
Delta silver on the Spark pool, expose silver to Snowflake (D3), dbt build on the Iceberg silver, reconcile source,
silver and mart. Every step logs its wall time. Before each step the session TTL is read from the group tag; under
10 minutes left it warns and names `make extend`, because the auto-destroy workflow deletes the group at expiry.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from scripts import session

WARN_MINUTES = 10
POLL_S = 15
GENERATED = Path("data/generated")
ADF_API = "api-version=2018-06-01"
ADF_DONE = {"Succeeded", "Failed", "Cancelled"}
SPARK_DONE = {"success", "dead", "killed", "error"}
SPARK_STARTING = {"not_started", "starting"}  # Livy batch states while the pool's nodes start


def ttl_warning(expires_at: datetime, now: datetime) -> str | None:
    left = session.minutes_left(expires_at, now)
    if left < WARN_MINUTES:
        return f"warning: {left:.0f} minutes left before auto-destroy deletes the session; run `make extend`"
    return None


def _run(*args: str) -> None:
    subprocess.run(args, check=True)


def _abfss(container: str, account: str, path: str = "core_banking") -> str:
    return f"abfss://{container}@{account}.dfs.core.windows.net/{path}"


def generate(scale: str, seed: int) -> None:
    _run(sys.executable, "-m", "generator", "--scale", scale, "--seed", str(seed), "--out", str(GENERATED))


def clear_lake(account: str) -> None:
    """The source reset restarts window ids, so a second demo in a session must not find the first one's files."""
    for container in ("bronze", "silver"):
        common = ("--file-system", container, "--name", "core_banking", "--account-name", account)
        common += ("--auth-mode", "login")
        if json.loads(session.az("storage", "fs", "directory", "exists", *common))["exists"]:
            session.az("storage", "fs", "directory", "delete", *common, "--yes")


def seed_source() -> None:
    from source_db.connection import connect
    from source_db.seed import apply_and_capture, read_batches, reset

    conn = connect()
    reset(conn)
    for number, batch in enumerate(read_batches(GENERATED)):
        apply_and_capture(conn, batch)
        print(f"batch {number}: applied and captured", flush=True)
    conn.close()


def run_pipeline(outputs: dict[str, str]) -> None:
    factory = (
        f"/subscriptions/{{subscriptionId}}/resourceGroups/{outputs['resource_group_name']}"
        f"/providers/Microsoft.DataFactory/factories/{outputs['data_factory_name']}"
    )
    created = session.az(
        "rest", "--method", "post", "--body", "{}",
        "--url", f"{factory}/pipelines/{outputs['pipeline_name']}/createRun?{ADF_API}",
    )  # fmt: skip
    run_id = json.loads(created)["runId"]
    while (status := json.loads(session.az("rest", "--url", f"{factory}/pipelineruns/{run_id}?{ADF_API}"))["status"]) \
            not in ADF_DONE:  # fmt: skip
        print(f"pipeline run {run_id}: {status}", flush=True)
        time.sleep(POLL_S)
    if status != "Succeeded":
        raise RuntimeError(f"pipeline run {run_id} ended {status}")


def run_spark_job(outputs: dict[str, str], main: Path, *arguments: str) -> float:
    """Run `main` with the spark_jobs package on the session pool; returns seconds from submit to running (A5)."""
    account = outputs["lake_storage_account_name"]
    with tempfile.TemporaryDirectory() as tmp:
        package = Path(tmp, "spark_jobs.zip")
        with zipfile.ZipFile(package, "w") as archive:
            for source in Path("spark_jobs").glob("*.py"):
                archive.write(source, f"spark_jobs/{source.name}")
        for local, name in ((main, main.name), (package, "spark_jobs.zip")):
            session.az(
                "storage", "blob", "upload", "--account-name", account, "--container-name", "synapse",
                "--name", f"jobs/{name}", "--file", str(local), "--auth-mode", "login", "--overwrite",
            )  # fmt: skip
    pool = ("--workspace-name", outputs["synapse_workspace_name"], "--spark-pool-name", outputs["spark_pool_name"])
    jobs = _abfss("synapse", account, "jobs")
    submitted = session.az(
        "synapse", "spark", "job", "submit", *pool, "--name", main.stem, "--language", "PySpark",
        "--main-definition-file", f"{jobs}/{main.name}", "--python-files", f"{jobs}/spark_jobs.zip",
        "--executors", "2", "--executor-size", "Small", "--arguments", *arguments,
    )  # fmt: skip
    submitted_at = time.monotonic()
    livy_id = str(json.loads(submitted)["id"])
    show = ("synapse", "spark", "job", "show", *pool, "--livy-id", livy_id, "--query", "state", "--output", "tsv")
    running_after = None
    while (state := session.az(*show)) not in SPARK_DONE:
        if running_after is None and state not in SPARK_STARTING:
            running_after = time.monotonic() - submitted_at
        print(f"spark job {livy_id}: {state}", flush=True)
        time.sleep(POLL_S)
    if state != "success":
        raise RuntimeError(f"spark job {livy_id} ended {state}")
    return running_after if running_after is not None else time.monotonic() - submitted_at


def run_spark(outputs: dict[str, str]) -> None:
    account = outputs["lake_storage_account_name"]
    run_spark_job(outputs, Path("spark_jobs/synapse_main.py"), _abfss("bronze", account), _abfss("silver", account))


def refresh_silver() -> None:
    from loader.load_dev import Snowflake
    from scripts.refresh_silver import refresh

    conn = Snowflake(role="TRANSFORMER").conn
    refresh(conn)
    conn.close()


def dbt_build() -> None:
    common = ("--project-dir", "dbt", "--profiles-dir", "dbt")
    _run("dbt", "deps", "--quiet", *common)
    # Full refresh: the source was reset, so the vault is rebuilt from this session's silver.
    variables = json.dumps({"silver_source": "iceberg"})
    _run("dbt", "build", *common, "--target", "dev", "--full-refresh", "--vars", variables)


def reconcile(outputs: dict[str, str]) -> None:
    silver = _abfss("silver", outputs["lake_storage_account_name"])
    _run(sys.executable, "-m", "reconcile.reconcile", "--target", "snowflake", "--source-db", "--silver", silver)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scale", default="small")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    outputs = session.session_outputs()
    os.environ["AZURE_SQL_SERVER"] = outputs["sql_server_fqdn"]
    os.environ["AZURE_SQL_DATABASE"] = outputs["sql_database_name"]
    steps: list[tuple[str, Callable[[], None]]] = [
        ("generate", lambda: generate(args.scale, args.seed)),
        ("clear lake", lambda: clear_lake(outputs["lake_storage_account_name"])),
        ("seed source", seed_source),
        ("adf ingest", lambda: run_pipeline(outputs)),
        ("spark merge", lambda: run_spark(outputs)),
        ("refresh silver", refresh_silver),
        ("dbt build", dbt_build),
        ("reconcile", lambda: reconcile(outputs)),
    ]
    timings: list[tuple[str, float]] = []
    try:
        for name, step in steps:
            if warning := ttl_warning(session.expires_at(), datetime.now(UTC)):
                print(warning, file=sys.stderr, flush=True)
            print(f"--- {name}", flush=True)
            started = time.monotonic()
            step()
            timings.append((name, time.monotonic() - started))
    except (subprocess.CalledProcessError, RuntimeError) as error:
        print(f"step {name} failed: {error}", file=sys.stderr)
        return 1
    finally:
        for done, seconds in timings:
            print(f"{done:<16}{seconds:>8.0f} s")
        print(f"{'total':<16}{sum(s for _, s in timings):>8.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
