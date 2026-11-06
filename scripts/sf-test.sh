#!/usr/bin/env bash
# WU-04 live check: apply infra/snowflake as the admin user, require an empty follow-up plan, then test roles
# and policies. Runs inside the dev image with .env loaded (make sf-test).
set -euo pipefail

export TF_VAR_snowflake_account="$SNOWFLAKE_ACCOUNT"
export TF_VAR_snowflake_user="$SNOWFLAKE_USER"
export TF_VAR_private_key_path="$PWD/$SNOWFLAKE_PRIVATE_KEY_PATH"
export TF_VAR_private_key_passphrase="$SNOWFLAKE_PRIVATE_KEY_PASSPHRASE"

tf() { terraform -chdir=infra/snowflake "$@"; }

# State lives in the bootstrap storage account (make bootstrap); -force-copy moves an earlier local state there.
tf init -input=false -backend-config=../../.secrets/backend.hcl -migrate-state -force-copy
tf apply -input=false -auto-approve
# Exit code 2 means the plan is not empty: the module drifts from what it just applied.
tf plan -input=false -detailed-exitcode
uv run --frozen pytest tests/snowflake
