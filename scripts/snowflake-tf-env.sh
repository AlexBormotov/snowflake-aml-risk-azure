# Sourced by scripts that run Terraform on infra/snowflake inside the dev image with .env loaded: maps .env to the
# module's variables, reads the Azure names from infra/bootstrap and initialises the backend it created.
# shellcheck shell=bash

export TF_VAR_snowflake_account="$SNOWFLAKE_ACCOUNT"
export TF_VAR_snowflake_user="$SNOWFLAKE_USER"
export TF_VAR_private_key_path="$PWD/$SNOWFLAKE_PRIVATE_KEY_PATH"
export TF_VAR_private_key_passphrase="$SNOWFLAKE_PRIVATE_KEY_PASSPHRASE"
TF_VAR_azure_tenant_id=$(terraform -chdir=infra/bootstrap output -raw tenant_id)
TF_VAR_lake_storage_account=$(terraform -chdir=infra/bootstrap output -raw lake_storage_account_name)
export TF_VAR_azure_tenant_id TF_VAR_lake_storage_account

tf() { terraform -chdir=infra/snowflake "$@"; }

# State lives in the bootstrap storage account (make bootstrap); -force-copy moves an earlier local state there.
tf init -input=false -backend-config=../../.secrets/backend.hcl -migrate-state -force-copy
