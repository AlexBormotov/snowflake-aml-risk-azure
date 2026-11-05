"""Authenticate to Snowflake with key-pair auth and print the account identifier (WU-03 red check)."""

import os
import sys

import snowflake.connector


def main() -> int:
    required = ["SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER", "SNOWFLAKE_PRIVATE_KEY_PATH", "SNOWFLAKE_PRIVATE_KEY_PASSPHRASE"]
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        print(f"missing environment variables: {', '.join(missing)}", file=sys.stderr)
        return 2
    with snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        authenticator="SNOWFLAKE_JWT",
        private_key_file=os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"],
        private_key_file_pwd=os.environ["SNOWFLAKE_PRIVATE_KEY_PASSPHRASE"],
    ) as connection:
        row = (
            connection.cursor()
            .execute(
                "select current_organization_name() || '-' || current_account_name(), current_user(), current_region()"
            )
            .fetchone()
        )
    print(f"account={row[0]} user={row[1]} region={row[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
