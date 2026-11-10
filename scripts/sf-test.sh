#!/usr/bin/env bash
# WU-04 live check: apply infra/snowflake as the admin user, require an empty follow-up plan, then test roles
# and policies. Runs inside the dev image with .env loaded (make sf-test), after make bootstrap.
set -euo pipefail

# shellcheck source=scripts/snowflake-tf-env.sh
source scripts/snowflake-tf-env.sh

tf apply -input=false -auto-approve
# Exit code 2 means the plan is not empty: the module drifts from what it just applied.
tf plan -input=false -detailed-exitcode
uv run --frozen pytest tests/snowflake
