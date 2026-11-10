"""Session lifecycle (PLAN-002 WU-11): make up, make extend, make down, and the TTL later steps read.

The session group carries `expires_at`; the auto-destroy workflow in infra/bootstrap deletes the group once that
time has passed, so a session that is never taken down still ends. Runs in the dev image after `make az-login`.
"""

import argparse
import ipaddress
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import UTC, datetime, timedelta

from scripts import leftovers

SESSION_GROUP = "aml-session"
TTL = timedelta(minutes=30)
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
BACKEND_CONFIG = "../../.secrets/backend.hcl"  # relative to infra/session, written by make bootstrap
DELETE_TIMEOUT_S = 20 * 60


def parse_time(value: str) -> datetime:
    return datetime.strptime(value, TIME_FORMAT).replace(tzinfo=UTC)


def format_time(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime(TIME_FORMAT)


def first_expiry(now: datetime) -> datetime:
    return now + TTL


def extended_expiry(current: datetime, now: datetime) -> datetime:
    """Thirty minutes on top of the current expiry, not on top of now, so repeated extends add up predictably."""
    if current <= now:
        raise ValueError(f"the session expired at {format_time(current)}; auto-destroy may already be deleting it")
    return current + TTL


def minutes_left(expires_at: datetime, now: datetime) -> float:
    return (expires_at - now).total_seconds() / 60


def pipeline_user_statements(user: str, external: bool) -> list[str]:
    """T-SQL that lets the ADF identity run the CDC sequence. `external` is Azure SQL (an Entra managed identity);
    locally a user without login stands in for it in tests."""
    quoted, literal = "[" + user.replace("]", "]]") + "]", "N'" + user.replace("'", "''") + "'"
    source = "from external provider" if external else "without login"
    return [
        f"if database_principal_id({literal}) is null create user {quoted} {source}",
        # Database scope, so the grants survive `make demo` dropping and recreating the etl schema (D5). Read and run
        # procedures only: rotating a capture instance needs db_owner, which the pipeline does not get.
        f"grant select, execute to {quoted}",
    ]


def _run(*args: str, capture: bool = False) -> str:
    result = subprocess.run(args, check=True, text=True, capture_output=capture)
    return result.stdout.strip() if capture else ""


def az(*args: str) -> str:
    return _run("az", *args, capture=True)


def terraform(*args: str, stack: str = "session", capture: bool = False) -> str:
    return _run("terraform", f"-chdir=infra/{stack}", *args, capture=capture)


def session_outputs() -> dict[str, str]:
    raw = json.loads(terraform("output", "-json", capture=True))
    return {name: output["value"] for name, output in raw.items()}


def client_ip() -> str:
    with urllib.request.urlopen("https://api.ipify.org", timeout=10) as response:
        return str(ipaddress.IPv4Address(response.read().decode().strip()))


def snowflake_service_principal() -> str:
    """Empty until infra/snowflake is applied and consent is given; the session then skips Snowflake's lake role."""
    result = subprocess.run(
        ["terraform", "-chdir=infra/snowflake", "output", "-raw", "azure_service_principal"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or not result.stdout.strip():
        print("no Snowflake service principal yet (make sf-test, then consent): Snowflake cannot read the lake")
        return ""
    return result.stdout.strip()


def expires_at() -> datetime:
    return parse_time(az("group", "show", "--name", SESSION_GROUP, "--query", "tags.expires_at", "--output", "tsv"))


def grant_pipeline(outputs: dict[str, str]) -> None:
    from source_db.connection import connect

    os.environ["AZURE_SQL_SERVER"] = outputs["sql_server_fqdn"]
    os.environ["AZURE_SQL_DATABASE"] = outputs["sql_database_name"]
    conn = connect(autocommit=True)
    for statement in pipeline_user_statements(outputs["data_factory_name"], external=True):
        conn.execute(statement)
    conn.close()


def up() -> None:
    terraform("init", "-input=false", f"-backend-config={BACKEND_CONFIG}", "-reconfigure")
    terraform(
        "apply",
        "-input=false",
        "-auto-approve",
        f"-var=expires_at={format_time(first_expiry(datetime.now(UTC)))}",
        f"-var=client_ip={client_ip()}",
        f"-var=snowflake_service_principal={snowflake_service_principal()}",
    )
    grant_pipeline(session_outputs())
    # Read back: on a re-run the group keeps the expiry it already had (Terraform ignores the tag after creation).
    print(f"session up until {format_time(expires_at())}; make extend adds {TTL.seconds // 60} minutes")


def extend() -> None:
    new = extended_expiry(expires_at(), datetime.now(UTC))
    az("group", "update", "--name", SESSION_GROUP, "--set", f"tags.expires_at={format_time(new)}")
    print(f"session extended until {format_time(new)}")


def ttl() -> None:
    print(f"{minutes_left(expires_at(), datetime.now(UTC)):.0f} minutes left")


def down() -> None:
    terraform("init", "-input=false", f"-backend-config={BACKEND_CONFIG}", "-reconfigure")
    # Variable values do not matter for a destroy, but must be valid.
    terraform(
        "destroy",
        "-input=false",
        "-auto-approve",
        f"-var=expires_at={format_time(datetime.now(UTC))}",
        "-var=client_ip=0.0.0.0",
    )
    deadline = time.monotonic() + DELETE_TIMEOUT_S
    while (deleting := leftovers.deleting_groups(leftovers.az_json("group", "list"))) and time.monotonic() < deadline:
        print(f"waiting for {', '.join(deleting)} to finish deleting")
        time.sleep(30)
    sys.exit(leftovers.check())


def main() -> None:
    commands = {"up": up, "extend": extend, "ttl": ttl, "down": down}
    parser = argparse.ArgumentParser(description="Bring the Azure session up, extend its TTL or take it down.")
    parser.add_argument("command", choices=commands)
    commands[parser.parse_args().command]()


if __name__ == "__main__":
    main()
