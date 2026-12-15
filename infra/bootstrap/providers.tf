# Credentials come from `az login` (AZURE_CONFIG_DIR in the dev container) and ARM_SUBSCRIPTION_ID; nothing here
# holds a secret (PLAN-002 D7).
provider "azurerm" {
  features {}
  # The state account has shared keys disabled, so data-plane calls authenticate with Entra ID.
  storage_use_azuread = true
  # azurerm 5 registers no resource providers by default; a new subscription has none of these (PLAN-002 A9).
  resource_providers_to_register = ["Microsoft.Logic", "Microsoft.Sql", "Microsoft.Storage"]
}

provider "azapi" {}
