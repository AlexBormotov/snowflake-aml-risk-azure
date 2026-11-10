# Session resources (PLAN-002 WU-11): everything billable lives in one resource group, tagged so the auto-destroy
# workflow in infra/bootstrap deletes it once expires_at has passed, even if `make down` never runs.

data "azurerm_client_config" "current" {}

# Local state of infra/bootstrap: the source SQL server and the names it fixes.
data "terraform_remote_state" "bootstrap" {
  backend = "local"
  config = {
    path = "${path.module}/../bootstrap/terraform.tfstate"
  }
}

locals {
  bootstrap = data.terraform_remote_state.bootstrap.outputs
  suffix    = local.bootstrap.name_suffix
  tags      = { project = "aml-risk" }
}

resource "azurerm_resource_group" "session" {
  name     = "aml-session"
  location = local.bootstrap.location
  tags = merge(local.tags, {
    managed_by = "aml-session"
    expires_at = var.expires_at
  })

  lifecycle {
    # `make extend` moves the tag through the CLI; Terraform must not move it back.
    ignore_changes = [tags["expires_at"]]
  }
}

# ADLS Gen2 lake. The name is fixed by infra/bootstrap, so Snowflake's external volume (infra/snowflake) keeps its URL
# across sessions and consent is given once (D2).
resource "azurerm_storage_account" "lake" {
  name                            = local.bootstrap.lake_storage_account_name
  resource_group_name             = azurerm_resource_group.session.name
  location                        = azurerm_resource_group.session.location
  account_kind                    = "StorageV2"
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  is_hns_enabled                  = true
  min_tls_version                 = "TLS1_2"
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false
  default_to_oauth_authentication = true
  tags                            = local.tags
}

resource "azurerm_storage_container" "lake" {
  for_each           = toset(["bronze", "silver", "synapse"])
  name               = each.key
  storage_account_id = azurerm_storage_account.lake.id
}

# Data access: ADF lands bronze, Synapse writes silver, the person running the session uploads the Spark job and
# reads results, Snowflake reads silver (only once its service principal exists after consent).
locals {
  lake_writers = {
    data_factory = azurerm_data_factory.ingest.identity[0].principal_id
    synapse      = azurerm_synapse_workspace.spark.identity[0].principal_id
    operator     = data.azurerm_client_config.current.object_id
  }
}

resource "azurerm_role_assignment" "lake_writer" {
  for_each             = local.lake_writers
  scope                = azurerm_storage_account.lake.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = each.value
}

data "azuread_service_principal" "snowflake" {
  count        = var.snowflake_service_principal == "" ? 0 : 1
  display_name = var.snowflake_service_principal
}

resource "azurerm_role_assignment" "snowflake_reader" {
  count                = length(data.azuread_service_principal.snowflake)
  scope                = azurerm_storage_account.lake.id
  role_definition_name = "Storage Blob Data Reader"
  principal_id         = data.azuread_service_principal.snowflake[0].object_id
}

# The source server is persistent (infra/bootstrap); these rules open it for the session and go with `make down`.
resource "azurerm_mssql_firewall_rule" "azure_services" {
  name             = "aml-session-azure-services" # 0.0.0.0 is Azure's convention for "Azure services", used by ADF
  server_id        = local.bootstrap.sql_server_id
  start_ip_address = "0.0.0.0"
  end_ip_address   = "0.0.0.0"
}

resource "azurerm_mssql_firewall_rule" "operator" {
  name             = "aml-session-operator"
  server_id        = local.bootstrap.sql_server_id
  start_ip_address = var.client_ip
  end_ip_address   = var.client_ip
}
