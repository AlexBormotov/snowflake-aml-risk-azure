"""make check-leftovers: fail on anything in the subscription outside the persistent bootstrap group (PLAN-002 WU-11).

Nothing is ignored: a group still being deleted (Synapse's managed group after `make down`) is reported as such.
"""

import json
import subprocess
import sys

PERSISTENT_GROUP = "aml-bootstrap"


def _persistent(group_name: str) -> bool:
    return group_name.lower() == PERSISTENT_GROUP  # Azure group names are case-insensitive


def deleting_groups(groups: list[dict]) -> list[str]:
    return [
        g["name"]
        for g in groups
        if not _persistent(g["name"]) and g.get("properties", {}).get("provisioningState") == "Deleting"
    ]


def find_leftovers(groups: list[dict], resources: list[dict]) -> list[str]:
    """Groups from `az group list` and resources from `az resource list` that are not in the persistent set."""
    deleting = set(deleting_groups(groups))
    found = [
        f"resource group {g['name']}" + (" (deleting)" if g["name"] in deleting else "")
        for g in groups
        if not _persistent(g["name"])
    ]
    found += [
        f"{r['type']} {r['name']} in {r['resourceGroup']}" for r in resources if not _persistent(r["resourceGroup"])
    ]
    return found


def az_json(*args: str) -> list[dict]:
    result = subprocess.run(["az", *args, "--output", "json"], check=True, capture_output=True, text=True)
    return json.loads(result.stdout)


def check() -> int:
    found = find_leftovers(az_json("group", "list"), az_json("resource", "list"))
    for line in found:
        print(f"leftover: {line}")
    print(f"{len(found)} leftovers" if found else "no leftovers outside the persistent set")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(check())
