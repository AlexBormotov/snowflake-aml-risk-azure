"""The reconciler's source layer from the source database equals the generator's control totals (WU-13)."""

import os

import pytest

from generator.__main__ import write
from generator.config import Scale
from generator.core_banking import generate
from reconcile.reconcile import source_db_totals, source_totals
from source_db.connection import connect
from source_db.seed import apply_and_capture, read_batches, reset

pytestmark = pytest.mark.skipif("MSSQL_HOST" not in os.environ, reason="needs make mssql-up")

DATABASE = "aml_source_reconcile"
TINY = Scale(customers=300, transactions=3_000, mule_networks=3)


def test_tsql_totals_and_key_checksum_equal_the_generators(tmp_path):
    write(generate(TINY, seed=11), tmp_path)
    admin = connect(autocommit=True)
    admin.execute(f"if db_id('{DATABASE}') is null create database {DATABASE}")
    admin.close()
    conn = connect(DATABASE)
    reset(conn)
    for batch in read_batches(tmp_path):
        apply_and_capture(conn, batch)

    expected = source_totals(str(tmp_path / "control" / "control_totals.parquet"))
    assert len(expected) > 1
    assert source_db_totals(conn) == expected
    conn.close()
