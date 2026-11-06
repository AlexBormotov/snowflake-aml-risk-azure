"""WU-04 live checks (A4 final window): masking, row access and warehouse settings as applied by infra/snowflake.

Skipped unless Snowflake credentials are in the environment; `make sf-test` provides them.
"""

import os

import pytest

snowflake_connector = pytest.importorskip("snowflake.connector")

pytestmark = pytest.mark.skipif(not os.environ.get("SNOWFLAKE_ACCOUNT"), reason="needs a live Snowflake account")

DATABASE = os.environ.get("SNOWFLAKE_DATABASE") or "AML"
WAREHOUSE = os.environ.get("SNOWFLAKE_WAREHOUSE") or "AML_WH"
FIXTURE = f"{DATABASE}.MART.SF_TEST_CUSTOMERS"
MASKED = "***MASKED***"
READER_ROLES = ("AML_INVESTIGATOR", "AML_ANALYST", "BI_READER")


@pytest.fixture(scope="module")
def connection():
    with snowflake_connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        authenticator="SNOWFLAKE_JWT",
        private_key_file=os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"],
        private_key_file_pwd=os.environ["SNOWFLAKE_PRIVATE_KEY_PASSPHRASE"],
        role="ACCOUNTADMIN",
        warehouse=WAREHOUSE,
    ) as conn:
        # Policies check current_role(); secondary roles would let ACCOUNTADMIN leak into a role's session.
        conn.cursor().execute("use secondary roles none")
        yield conn


@pytest.fixture(scope="module")
def fixture_table(connection):
    cur = connection.cursor()
    cur.execute(
        f"create or replace transient table {FIXTURE} as select * from values "
        "(1, 'Anna Jansen', date '1980-05-17', 'RETAIL'), (2, 'Bram de Vries', date '1975-11-02', 'SME') "
        "as v(customer_id, full_name, date_of_birth, segment)"
    )
    for column in ("full_name", "date_of_birth"):
        cur.execute(f"alter table {FIXTURE} modify column {column} set tag {DATABASE}.GOVERNANCE.PII = 'true'")
    cur.execute(f"alter table {FIXTURE} add row access policy {DATABASE}.GOVERNANCE.SEGMENT_ACCESS on (segment)")
    # Same order as dbt: policies first, reader grants last.
    cur.execute(f"grant select on table {FIXTURE} to role {', role '.join(READER_ROLES)}")
    yield FIXTURE
    cur.execute("use role ACCOUNTADMIN")
    cur.execute(f"drop table if exists {FIXTURE}")


def _rows_as(connection, role: str, table: str) -> list[tuple]:
    cur = connection.cursor()
    cur.execute(f"use role {role}")
    try:
        return cur.execute(f"select customer_id, full_name, date_of_birth, segment from {table} order by 1").fetchall()
    finally:
        cur.execute("use role ACCOUNTADMIN")


def test_pii_reads_in_clear_only_for_investigator(connection, fixture_table):
    investigator = _rows_as(connection, "AML_INVESTIGATOR", fixture_table)
    assert investigator[0][1] == "Anna Jansen"
    assert str(investigator[0][2]) == "1980-05-17"
    for role in ("AML_ANALYST", "BI_READER"):
        for _, name, birth, _ in _rows_as(connection, role, fixture_table):
            assert name == MASKED, role
            assert (birth.month, birth.day) == (1, 1), role


def test_analyst_mapped_to_retail_sees_no_sme_rows(connection, fixture_table):
    analyst = _rows_as(connection, "AML_ANALYST", fixture_table)
    assert [row[3] for row in analyst] == ["RETAIL"]
    investigator = _rows_as(connection, "AML_INVESTIGATOR", fixture_table)
    assert sorted(row[3] for row in investigator) == ["RETAIL", "SME"]


def test_readers_get_no_future_grants_on_mart(connection):
    # A future grant would expose a rebuilt mart table before dbt re-attaches its policies.
    cur = connection.cursor(snowflake_connector.DictCursor)
    grantees = {row["grantee_name"] for row in cur.execute(f"show future grants in schema {DATABASE}.MART").fetchall()}
    assert not grantees & set(READER_ROLES)


def test_warehouse_suspends_after_60_seconds_under_the_monitor(connection):
    cur = connection.cursor(snowflake_connector.DictCursor)
    warehouse = cur.execute(f"show warehouses like '{WAREHOUSE}'").fetchone()
    assert int(warehouse["auto_suspend"]) == 60
    assert warehouse["size"].upper() in {"X-SMALL", "XSMALL"}
    assert warehouse["resource_monitor"].upper() == "AML_MONITOR"
