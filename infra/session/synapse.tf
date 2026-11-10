# Synapse Spark 3.5 for bronze -> silver (WU-13). The pool bills only while it runs and pauses after 5 idle minutes.

resource "azurerm_synapse_workspace" "spark" {
  name                                 = "aml-synapse-${local.suffix}"
  resource_group_name                  = azurerm_resource_group.session.name
  location                             = azurerm_resource_group.session.location
  storage_data_lake_gen2_filesystem_id = "${azurerm_storage_account.lake.primary_dfs_endpoint}${azurerm_storage_container.lake["synapse"].name}"
  # Synapse creates this group itself; it is deleted with the workspace, and the leftover check reports it until then.
  managed_resource_group_name = "aml-session-synapse-managed"
  azuread_authentication_only = true
  tags                        = local.tags

  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_synapse_firewall_rule" "operator" {
  name                 = "aml-session-operator"
  synapse_workspace_id = azurerm_synapse_workspace.spark.id
  start_ip_address     = var.client_ip
  end_ip_address       = var.client_ip
}

resource "azurerm_synapse_spark_pool" "small" {
  name                 = "amlspark"
  synapse_workspace_id = azurerm_synapse_workspace.spark.id
  spark_version        = "3.5"
  node_size_family     = "MemoryOptimized"
  node_size            = "Small"
  node_count           = 3 # the minimum; about $1.85 per running hour (research section 3)
  tags                 = local.tags

  auto_pause {
    delay_in_minutes = 5
  }
}
