"""SQL that exposes Delta silver to dbt in Snowflake schema SILVER."""

import pytest

from scripts.demo import _abfss
from scripts.refresh_silver import iceberg_sql, view_sql


def test_view_selects_exact_names_and_aliases_them_unquoted():
    sql = view_sql("customers", ["customer_id", "_is_deleted"])
    assert sql == (
        'create or replace view silver.customers as select "customer_id" as customer_id, '
        '"_is_deleted" as _is_deleted from silver.customers_delta'
    )


def test_view_refuses_a_column_that_cannot_be_unquoted():
    with pytest.raises(ValueError, match="unquoted"):
        view_sql("customers", ['bad"name'])


def test_iceberg_table_points_at_the_silver_path_the_spark_job_writes():
    silver_root = _abfss("silver", "amllake0000")  # container silver, the external volume's storage location
    assert silver_root.endswith("/core_banking")
    assert "base_location = 'core_banking/transactions/'" in iceberg_sql("transactions")
