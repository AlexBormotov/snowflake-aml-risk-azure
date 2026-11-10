"""The ADF pipeline as Terraform renders it: same query as the tested SQL, watermark committed only after landing."""

import json
import shutil
import subprocess
from pathlib import Path
from string import Template

import pytest

ADF_MODULE = Path("infra/session/adf")
OPEN_WINDOW = "activity('OpenWindow').output.firstRow"

pytestmark = pytest.mark.skipif(shutil.which("terraform") is None, reason="needs terraform (dev image)")


@pytest.fixture(scope="module")
def activities() -> list[dict]:
    rendered = subprocess.run(
        [
            "terraform",
            f"-chdir={ADF_MODULE}",
            "console",
            "-var=source_dataset=core_banking_sql",
            "-var=source_linked_service=core_banking_sql",
            "-var=bronze_dataset=bronze_parquet",
        ],
        input="local.cdc_ingest_activities",
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert rendered[0] == "<<EOT" and rendered[-1] == "EOT"
    return json.loads("\n".join(rendered[1:-1]))


def _by_name(activities: list[dict]) -> dict[str, dict]:
    return {a["name"]: a for a in activities}


def _window_activities(activities):
    each_table = _by_name(activities)["EachTable"]["typeProperties"]["activities"]
    has_changes = _by_name(each_table)["HasChanges"]
    return _by_name(each_table), _by_name(has_changes["typeProperties"]["ifTrueActivities"])


def test_query_is_rendered_from_the_tested_sql(activities):
    _, landing = _window_activities(activities)
    expected = Template(Path("source_db/sql/net_changes.sql").read_text().strip()).substitute(
        capture_instance=f"@{{{OPEN_WINDOW}.capture_instance}}",
        from_lsn=f"@{{{OPEN_WINDOW}.from_lsn}}",
        to_lsn=f"@{{{OPEN_WINDOW}.to_lsn}}",
    )
    assert landing["LandWindow"]["typeProperties"]["source"]["sqlReaderQuery"]["value"] == expected


def test_watermark_moves_only_after_the_window_landed(activities):
    window, landing = _window_activities(activities)
    assert window["HasChanges"]["dependsOn"] == [{"activity": "OpenWindow", "dependencyConditions": ["Succeeded"]}]
    commit = landing["CommitWindow"]
    assert commit["typeProperties"]["storedProcedureName"] == "etl.commit_window"
    assert commit["dependsOn"] == [{"activity": "LandWindow", "dependencyConditions": ["Succeeded"]}]


def test_tables_come_from_the_control_table(activities):
    lookup = _by_name(activities)["ListTables"]["typeProperties"]
    assert "etl.cdc_tables" in lookup["source"]["sqlReaderQuery"]
    assert lookup["firstRowOnly"] is False
