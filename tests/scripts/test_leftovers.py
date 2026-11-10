"""The leftover check on `az group list` / `az resource list` output: the bootstrap set passes, anything else fails.

The fixtures follow the CLI's JSON shape with the persistent set as `make bootstrap` creates it; they are written
by hand before the live window, not recorded.
"""

import json
from pathlib import Path

from scripts.leftovers import deleting_groups, find_leftovers

FIXTURES = Path(__file__).parent / "fixtures"
GROUPS = json.loads((FIXTURES / "az_group_list.json").read_text())
RESOURCES = json.loads((FIXTURES / "az_resource_list.json").read_text())


def _group(name: str, state: str = "Succeeded") -> dict:
    return {"name": name, "properties": {"provisioningState": state}, "type": "Microsoft.Resources/resourceGroups"}


def test_the_persistent_set_is_not_a_leftover():
    assert find_leftovers(GROUPS, RESOURCES) == []


def test_one_stray_resource_is_reported():
    stray = {"name": "forgotten-vm-disk", "type": "Microsoft.Compute/disks", "resourceGroup": "aml-session"}
    assert find_leftovers([*GROUPS, _group("aml-session")], [*RESOURCES, stray]) == [
        "resource group aml-session",
        "Microsoft.Compute/disks forgotten-vm-disk in aml-session",
    ]


def test_a_group_being_deleted_is_reported_not_ignored():
    groups = [*GROUPS, _group("aml-session-synapse-managed", "Deleting")]
    assert deleting_groups(groups) == ["aml-session-synapse-managed"]
    assert find_leftovers(groups, RESOURCES) == ["resource group aml-session-synapse-managed (deleting)"]
