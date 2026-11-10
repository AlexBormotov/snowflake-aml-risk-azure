"""Session TTL arithmetic and the grants `make up` gives the pipeline identity."""

import os
from datetime import UTC, datetime, timedelta

import pyodbc
import pytest

from generator.config import Scale
from generator.core_banking import generate
from scripts.session import (
    extended_expiry,
    first_expiry,
    format_time,
    minutes_left,
    parse_time,
    pipeline_user_statements,
)

NOW = datetime(2026, 11, 7, 10, 0, tzinfo=UTC)


def test_up_sets_expiry_to_now_plus_30_minutes():
    assert first_expiry(NOW) == NOW + timedelta(minutes=30)


def test_extend_adds_30_minutes_to_the_current_expiry_not_to_now():
    current = NOW + timedelta(minutes=5)
    assert extended_expiry(current, NOW) == NOW + timedelta(minutes=35)
    assert extended_expiry(extended_expiry(current, NOW), NOW) == NOW + timedelta(minutes=65)


def test_extend_refuses_an_expired_session():
    with pytest.raises(ValueError, match="expired"):
        extended_expiry(NOW - timedelta(seconds=1), NOW)


def test_tag_format_round_trips_in_utc():
    assert format_time(NOW) == "2026-11-07T10:00:00Z"
    assert parse_time("2026-11-07T10:00:00Z") == NOW
    assert minutes_left(NOW + timedelta(minutes=9), NOW) == 9


PIPELINE_USER = "aml-adf-test"
GRANTS_DATABASE = "aml_source_grants"


@pytest.fixture
def source():
    if "MSSQL_HOST" not in os.environ:
        pytest.skip("needs make mssql-up")
    from source_db.connection import connect

    admin = connect(autocommit=True)
    admin.execute(f"if db_id('{GRANTS_DATABASE}') is null create database {GRANTS_DATABASE}")
    admin.close()
    conn = connect(GRANTS_DATABASE)
    yield conn
    conn.close()


def test_pipeline_user_runs_the_cdc_sequence_but_cannot_change_cdc(source, tmp_path):
    from generator.__main__ import write
    from source_db.ingest_local import ingest
    from source_db.seed import apply_and_capture, read_batches, reset

    reset(source)
    source.autocommit = True
    # The database outlives test runs and a user keeps its database-scope grants: start from none.
    source.execute(f"drop user if exists [{PIPELINE_USER}]")
    for _ in range(2):  # a second `make up` in the same session runs the statements again
        for statement in pipeline_user_statements(PIPELINE_USER, external=False):
            source.execute(statement)
    source.autocommit = False
    reset(source)  # `make demo` drops and recreates the etl schema after `make up` granted
    write(generate(Scale(customers=50, transactions=200, mule_networks=1), seed=5), tmp_path / "generated")
    apply_and_capture(source, read_batches(tmp_path / "generated")[0])
    source.autocommit = True

    source.execute(f"execute as user = '{PIPELINE_USER}'")
    try:
        landed = ingest(source, tmp_path / "bronze")
        with pytest.raises(pyodbc.Error):
            source.execute("exec etl.rotate_capture_instance @table_name = 'customers'")
    finally:
        source.execute("revert")
    assert set(landed) == {"customers", "accounts", "transactions"}
