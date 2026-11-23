"""The WU-09 smoke job and its report, against local Spark and Delta with the versions Synapse Spark 3.5 pins (A5)."""

import pytest
from deltalake import DeltaTable

from scripts.smoke import runtime_report
from spark_jobs.session import get_spark
from spark_jobs.smoke_job import write_runtime


@pytest.fixture(scope="module")
def spark():
    session = get_spark(local=True)
    yield session
    session.stop()


def test_report_reads_the_runtime_back_from_the_table_the_job_writes(spark, tmp_path):
    path = str(tmp_path / "runtime")
    write_runtime(spark, path)
    report = runtime_report(DeltaTable(path))
    assert report["java"].startswith("11.")
    assert report["spark"] == "3.5.5"
    assert "Delta-Lake/3.2.1" in report["delta"]
    assert report["protocol"] == "reader 1, writer 2"
    assert report["table features"] == "none"


def test_a_rerun_in_the_same_session_overwrites_the_row(spark, tmp_path):
    path = str(tmp_path / "runtime")
    write_runtime(spark, path)
    write_runtime(spark, path)
    assert DeltaTable(path).to_pyarrow_table().num_rows == 1
