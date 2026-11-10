#!/usr/bin/env bash
# make teardown CONFIRM=yes: remove everything this project created, in dependency order. Irreversible.
#   1. the session stack (make down), which must leave no leftovers;
#   2. infra/snowflake: database, roles, users, warehouse, external volume (its state is in the bootstrap account);
#   3. infra/bootstrap: state storage, auto-destroy workflow and its role, budget, SQL server and source database.
# The Snowflake account and the Azure subscription themselves stay; delete them in their portals if wanted.
set -euo pipefail

if [ "${CONFIRM:-}" != yes ]; then
  echo "teardown destroys the Snowflake database and all persistent Azure resources; run: make teardown CONFIRM=yes" >&2
  exit 1
fi

uv run --frozen python -m scripts.session down

# shellcheck source=scripts/snowflake-tf-env.sh
source scripts/snowflake-tf-env.sh
tf destroy -input=false -auto-approve

terraform -chdir=infra/bootstrap destroy -input=false -auto-approve
rm -f .secrets/backend.hcl
echo "teardown complete"
