"""WU-12 against the local SQL Server stand-in: the CDC window sequence ADF runs, end to end into silver."""

import os
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pyodbc
import pytest
from pyspark.sql import functions as F

from generator.__main__ import write
from generator.config import Scale
from generator.core_banking import generate
from source_db.connection import connect
from source_db.ingest_local import fetch_arrow, ingest
from source_db.seed import KEYS, OP_UPDATE, add_column, apply_and_capture, enable_cdc, read_batches, reset
from spark_jobs.bronze_to_silver import current_view, key_checksum, run
from spark_jobs.session import get_spark

pytestmark = pytest.mark.skipif("MSSQL_HOST" not in os.environ, reason="needs make mssql-up")

TEST_DATABASE = "aml_source_test"
TINY = Scale(customers=300, transactions=3_000, mule_networks=3)


@pytest.fixture(scope="module")
def generated(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("generated")
    write(generate(TINY, seed=11), root)
    return root


@pytest.fixture(scope="module")
def batches(generated):
    return read_batches(generated)


@pytest.fixture(scope="module")
def database():
    admin = connect(autocommit=True)
    admin.execute(f"if db_id('{TEST_DATABASE}') is null create database {TEST_DATABASE}")
    admin.close()
    return TEST_DATABASE


@pytest.fixture
def source(database):
    conn = connect(database)
    reset(conn)
    conn.autocommit = True
    yield conn
    conn.close()


def _window(conn, table):
    return conn.execute("select last_lsn, last_window_id from etl.cdc_tables where table_name = ?", table).fetchone()


def _seed(conn, batch):
    conn.autocommit = False
    apply_and_capture(conn, batch)
    conn.autocommit = True


def test_second_run_without_source_changes_lands_nothing(source, batches, tmp_path):
    _seed(source, batches[0])
    first = ingest(source, tmp_path)
    assert first == {name: batches[0][name].num_rows for name in KEYS}
    files = sorted(tmp_path.rglob("*.parquet"))

    assert ingest(source, tmp_path) == {}
    assert sorted(tmp_path.rglob("*.parquet")) == files


def test_failed_landing_keeps_the_watermark_and_repeats_the_window(source, batches, tmp_path):
    _seed(source, batches[0])
    ingest(source, tmp_path, commit=False)
    assert tuple(_window(source, "transactions")) == (None, 0)
    landed = pq.read_table(tmp_path / "transactions" / "batch_0001.parquet")

    ingest(source, tmp_path)
    assert _window(source, "transactions").last_window_id == 1
    assert pq.read_table(tmp_path / "transactions" / "batch_0001.parquet").equals(landed)


def test_a_window_cannot_be_committed_twice(source, batches, tmp_path):
    _seed(source, batches[0])
    ingest(source, tmp_path)
    to_lsn = "0x" + _window(source, "customers").last_lsn.hex().upper()
    with pytest.raises(pyodbc.Error, match="already committed or out of order"):
        source.execute("exec etl.commit_window @table_name = 'customers', @window_id = 1, @to_lsn = ?", to_lsn)


def test_adding_a_table_is_one_control_table_row(source, tmp_path):
    source.execute("create table dbo.branches (branch_id bigint not null primary key, city nvarchar(50) not null)")
    enable_cdc(source, "branches")
    source.autocommit = False
    source.execute("insert into dbo.branches values (1, N'Utrecht'), (2, N'Leiden')")
    source.commit()
    source.autocommit = True
    for _ in range(60):
        if ingest(source, tmp_path).get("branches"):
            break
        source.execute("waitfor delay '00:00:01'")
    branches = pq.read_table(tmp_path / "branches" / "batch_0001.parquet")
    assert sorted(branches.column("city").to_pylist()) == ["Leiden", "Utrecht"]


def test_watermark_below_the_retained_changes_fails_loudly(source, batches, tmp_path):
    _seed(source, batches[0])
    source.execute("update etl.cdc_tables set last_lsn = 0x00000000000000000001 where table_name = 'accounts'")
    with pytest.raises(pyodbc.Error, match="below the minimum LSN"):
        ingest(source, tmp_path)


@pytest.fixture(scope="module")
def spark():
    session = get_spark(local=True)
    yield session
    session.stop()


def _fingerprint(spark, silver: str) -> dict[str, tuple]:
    result = {}
    for table, key in KEYS.items():
        df = current_view(spark, f"{silver}/{table}")
        amount = F.sum("amount_minor") if "amount_minor" in df.columns else F.lit(0)
        row = df.agg(F.count("*"), key_checksum(key), amount).first()
        result[table] = (row[0], int(row[1]), row[2])
    return result


def test_cdc_bronze_builds_the_same_silver_as_the_generator_and_replays_cleanly(
    spark, source, generated, batches, tmp_path
):
    bronze = tmp_path / "bronze"
    for batch in batches:  # one window per batch, as one ADF run per session step
        _seed(source, batch)
        ingest(source, bronze)

    generator_bronze = generated / "bronze" / "core_banking"
    for name in KEYS:
        assert pq.read_schema(bronze / name / "batch_0001.parquet").equals(
            pq.read_schema(generator_bronze / name / "batch_0000.parquet")
        )

    cdc_silver, generator_silver = str(tmp_path / "silver_cdc"), str(tmp_path / "silver_generator")
    run(spark, str(bronze), cdc_silver)
    run(spark, str(generator_bronze), generator_silver)
    for name in KEYS:
        ours, theirs = current_view(spark, f"{cdc_silver}/{name}"), current_view(spark, f"{generator_silver}/{name}")
        assert ours.exceptAll(theirs).count() == 0
        assert theirs.exceptAll(ours).count() == 0

    before = _fingerprint(spark, cdc_silver)
    run(spark, str(bronze), cdc_silver)  # replaying every landed window
    assert _fingerprint(spark, cdc_silver) == before


def _rows(df) -> set[tuple]:
    return {tuple(r) for r in df.collect()}


def test_a_new_source_column_reaches_silver_through_a_rotated_capture_instance(spark, source, batches, tmp_path):
    bronze, silver = tmp_path / "bronze", str(tmp_path / "silver")
    _seed(source, batches[0])
    ingest(source, bronze)
    _seed(source, batches[1])  # changes made before the column exists, still unread when it is added
    add_column(source, "customers", "risk_flag bit null")

    flagged = batches[0]["customers"].slice(0, 5)
    flagged = flagged.set_column(
        flagged.schema.get_field_index("__$operation"), "__$operation", pa.array([OP_UPDATE] * 5, pa.int32())
    ).append_column("risk_flag", pa.array([True] * 5))
    _seed(source, {"customers": flagged})

    pending = "select pending_capture_instance from etl.cdc_tables where table_name = 'customers'"
    for _ in range(30):  # until the table has switched to the new instance and nothing is left to land
        landed = ingest(source, bronze)
        if source.execute(pending).fetchval() is None and not landed:
            break
        source.execute("waitfor delay '00:00:01'")
    assert source.execute(pending).fetchval() is None

    run(spark, str(bronze), silver)
    for name in KEYS:  # nothing lost or doubled across the switch: silver equals the source, column included
        expected = fetch_arrow(source.execute(f"select * from dbo.{name}"))
        actual = current_view(spark, f"{silver}/{name}").select(*expected.column_names)
        assert _rows(actual) == set(zip(*expected.to_pydict().values(), strict=True))
    flags = current_view(spark, f"{silver}/customers").filter("risk_flag").select("customer_id").collect()
    assert sorted(r[0] for r in flags) == flagged.column("customer_id").to_pylist()
