import os
from datetime import date

import pyarrow as pa
import pytest
from deltalake import write_deltalake

from loader.load_dev import TABLES, Postgres, Totals, load, snapshot

TEST_DATABASE = "aml_loader_test"


def _silver(root, extra_column: bool = False) -> str:
    """Tiny silver lake in the shape bronze_to_silver writes: data columns, _source_lsn, _is_deleted."""
    lsn = [i.to_bytes(10, "big") for i in range(1, 4)]
    tables = {
        "customers": {"customer_id": [1, 2, 3], "segment": ["RETAIL", "SME", "RETAIL"]},
        "accounts": {"account_id": [10, 11, 12], "customer_id": [1, 2, 3]},
        "transactions": {
            "transaction_id": [100, 101, 102],
            "amount_minor": pa.array([500, 700, 900], pa.int64()),
            "booking_date": [date(2026, 1, 2)] * 3,
        },
    }
    for name, columns in tables.items():
        data = {**columns, "_source_lsn": pa.array(lsn, pa.binary(10)), "_is_deleted": [False, False, True]}
        if extra_column and name == "customers":
            data["risk_flag"] = ["HIGH", None, "LOW"]
        write_deltalake(f"{root}/{name}", pa.table(data))
    return str(root)


def test_snapshot_keeps_tombstones_and_renders_lsn_as_hex(tmp_path):
    table = snapshot(f"{_silver(tmp_path)}/transactions")
    assert table.num_rows == 3
    assert table["_is_deleted"].to_pylist() == [False, False, True]
    assert table["_source_lsn"].to_pylist()[0] == "00000000000000000001"


def test_totals_count_only_live_amounts(tmp_path):
    assert Totals.of(snapshot(f"{_silver(tmp_path)}/transactions")) == Totals(rows=3, live_rows=2, live_amount=1200)


@pytest.fixture(scope="module")
def postgres():
    if not os.environ.get("PGHOST"):
        pytest.skip("needs the local Postgres from `make pg-up`")
    psycopg2 = pytest.importorskip("psycopg2")
    admin = psycopg2.connect(host=os.environ["PGHOST"], user="aml", dbname="aml")
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute(f"drop database if exists {TEST_DATABASE} with (force)")
        cur.execute(f"create database {TEST_DATABASE}")
    os.environ["PGDATABASE"] = TEST_DATABASE
    yield
    os.environ.pop("PGDATABASE")
    with admin.cursor() as cur:
        cur.execute(f"drop database if exists {TEST_DATABASE} with (force)")
    admin.close()


def test_load_into_postgres_matches_silver_and_follows_schema_drift(tmp_path, postgres):
    target = Postgres()
    assert load(target, _silver(tmp_path, extra_column=True)) == []
    with target.conn.cursor() as cur:
        cur.execute("select risk_flag from raw.customers order by customer_id")
        assert [r[0] for r in cur.fetchall()] == ["HIGH", None, "LOW"]
    for name in TABLES:
        assert target.totals(name, name == "transactions").rows == 3


class _LosesFirstRow(Postgres):
    def load(self, name, table):
        super().load(name, table.slice(1))


def test_load_reports_mismatch_when_raw_differs_from_silver(tmp_path, postgres):
    mismatches = load(_LosesFirstRow(), _silver(tmp_path))
    assert [m.split(":")[0] for m in mismatches] == list(TABLES)
