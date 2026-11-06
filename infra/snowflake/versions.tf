terraform {
  required_version = "~> 1.16.0"

  required_providers {
    snowflake = {
      source  = "snowflakedb/snowflake"
      version = "~> 2.22.0"
    }
  }

  # State in the bootstrap storage account (plan.md D3, PLAN-002 WU-10). The account is filled in at init from
  # .secrets/backend.hcl, written by `make bootstrap`; local state moves there with `-migrate-state`.
  backend "azurerm" {
    key = "snowflake.tfstate"
  }
}
