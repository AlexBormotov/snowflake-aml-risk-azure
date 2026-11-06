terraform {
  required_version = "~> 1.16.0"

  required_providers {
    snowflake = {
      source  = "snowflakedb/snowflake"
      version = "~> 2.22.0"
    }
  }

  # Local state until the Azure backend exists (plan.md D3); migrated with `terraform init -migrate-state`.
}
