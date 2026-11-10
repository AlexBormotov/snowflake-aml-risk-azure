output "resource_group_name" {
  value = azurerm_resource_group.session.name
}

output "lake_storage_account_name" {
  value = azurerm_storage_account.lake.name
}

output "data_factory_name" {
  value = azurerm_data_factory.ingest.name
}

output "pipeline_name" {
  value = azurerm_data_factory_pipeline.cdc_ingest.name
}

output "synapse_workspace_name" {
  value = azurerm_synapse_workspace.spark.name
}

output "spark_pool_name" {
  value = azurerm_synapse_spark_pool.small.name
}

output "sql_server_fqdn" {
  value = local.bootstrap.sql_server_fqdn
}

output "sql_database_name" {
  value = local.bootstrap.sql_database_name
}
