output "location" {
  value = azurerm_resource_group.bootstrap.location
}

output "budget_name" {
  value = azurerm_consumption_budget_subscription.monthly.name
}

output "tenant_id" {
  value = data.azurerm_client_config.current.tenant_id
}

# Shared by the session stack's resource names.
output "name_suffix" {
  value = local.suffix
}

# The lake is created by each session (infra/session) under this fixed name, so Snowflake's external volume
# (infra/snowflake) keeps its URL and consent is given once (PLAN-002 D2).
output "lake_storage_account_name" {
  value = "amllake${local.suffix}"
}

output "sql_server_id" {
  value = azurerm_mssql_server.source.id
}

output "sql_server_fqdn" {
  value = azurerm_mssql_server.source.fully_qualified_domain_name
}

output "sql_database_name" {
  value = azapi_resource.source_db.name
}

# Partial backend configuration for infra/snowflake and infra/session; each adds its own `key`.
output "backend_config" {
  value = <<-EOT
    resource_group_name  = "${azurerm_resource_group.bootstrap.name}"
    storage_account_name = "${azurerm_storage_account.state.name}"
    container_name       = "${azurerm_storage_container.tfstate.name}"
    use_azuread_auth     = true
  EOT
}
