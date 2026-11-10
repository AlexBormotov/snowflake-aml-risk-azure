terraform {
  required_version = "~> 1.16.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 5.13.0"
    }
    azuread = {
      source  = "hashicorp/azuread"
      version = "~> 3.10.0"
    }
  }

  # State in the bootstrap storage account; the account is filled in at init from .secrets/backend.hcl.
  backend "azurerm" {
    key = "session.tfstate"
  }
}
