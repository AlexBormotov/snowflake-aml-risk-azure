# Credentials come from `az login` (AZURE_CONFIG_DIR in the dev container) and ARM_SUBSCRIPTION_ID (PLAN-002 D7).
provider "azurerm" {
  features {}
  # The lake has shared keys disabled, so data-plane calls authenticate with Entra ID.
  storage_use_azuread = true
}

provider "azuread" {}
