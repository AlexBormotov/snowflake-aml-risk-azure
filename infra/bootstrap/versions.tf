terraform {
  required_version = "~> 1.16.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.13.0"
    }
    azapi = {
      source  = "Azure/azapi"
      version = "~> 2.13.0"
    }
  }

  # Local state: this module creates the state storage the other modules use (PLAN-001 D3). Losing the file means
  # `terraform import` of a handful of persistent resources, not data loss.
}
