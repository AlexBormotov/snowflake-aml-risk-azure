# Persistent Azure resources (PLAN-002 WU-10). Each one is free or costs cents per month when no session runs.

data "azurerm_client_config" "current" {}

data "azurerm_subscription" "current" {}

locals {
  # Globally unique names that stay the same for one subscription, so a rebuilt bootstrap keeps its URLs.
  suffix = substr(sha1(data.azurerm_subscription.current.subscription_id), 0, 8)
  # Never `aml-session`: the auto-destroy workflow deletes only groups tagged that way.
  tags = {
    project    = "aml-risk"
    managed_by = "aml-bootstrap"
  }
}

resource "azurerm_resource_group" "bootstrap" {
  name     = "aml-bootstrap"
  location = var.location
  tags     = local.tags
}

# Terraform state for infra/snowflake and infra/session.
resource "azurerm_storage_account" "state" {
  name                            = "amltfstate${local.suffix}"
  resource_group_name             = azurerm_resource_group.bootstrap.name
  location                        = azurerm_resource_group.bootstrap.location
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false
  default_to_oauth_authentication = true
  tags                            = local.tags

  blob_properties {
    versioning_enabled = true
    delete_retention_policy {
      days = 7
    }
  }
}

resource "azurerm_storage_container" "tfstate" {
  name               = "tfstate"
  storage_account_id = azurerm_storage_account.state.id
}

# The backends authenticate with Entra ID (`use_azuread_auth`), so the person running Terraform needs data access.
resource "azurerm_role_assignment" "state_owner" {
  scope                = azurerm_storage_account.state.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = data.azurerm_client_config.current.object_id
}

# Budget data arrives 8-24 hours late and budgets are evaluated daily, so this warns about a forgotten resource; it
# cannot stop a session. The TTL tag and the auto-destroy workflow do that.
resource "azurerm_consumption_budget_subscription" "monthly" {
  name            = "aml-monthly"
  subscription_id = data.azurerm_subscription.current.id
  amount          = 12
  time_grain      = "Monthly"

  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00Z", plantimestamp())
  }

  notification {
    threshold_type = "Actual"
    operator       = "GreaterThanOrEqualTo"
    threshold      = 50
    contact_emails = [var.budget_contact_email]
  }

  notification {
    threshold_type = "Actual"
    operator       = "GreaterThanOrEqualTo"
    threshold      = 100
    contact_emails = [var.budget_contact_email]
  }

  notification {
    threshold_type = "Forecasted"
    operator       = "GreaterThanOrEqualTo"
    threshold      = 100
    contact_emails = [var.budget_contact_email]
  }

  lifecycle {
    # The start date is the month of the first apply; a later plan must not move it.
    ignore_changes = [time_period]
  }
}
