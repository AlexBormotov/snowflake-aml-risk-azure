# ADF CDC ingestion (WU-12): the pipeline only calls the T-SQL in source_db/sql; its identity reads the source as a
# contained database user that `make up` creates (D7) and writes bronze through its lake role.

resource "azurerm_data_factory" "ingest" {
  name                = "aml-adf-${local.suffix}"
  resource_group_name = azurerm_resource_group.session.name
  location            = azurerm_resource_group.session.location
  tags                = local.tags

  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_data_factory_linked_service_azure_sql_database" "core_banking" {
  name            = "core_banking_sql"
  data_factory_id = azurerm_data_factory.ingest.id
  # The free database pauses when idle; the first connection resumes it, which can take about a minute.
  connection_string    = "Data Source=tcp:${local.bootstrap.sql_server_fqdn},1433;Initial Catalog=${local.bootstrap.sql_database_name};Encrypt=True;Connection Timeout=120"
  use_managed_identity = true
}

# No table: every activity on it runs a query or a stored procedure.
resource "azurerm_data_factory_dataset_azure_sql_table" "core_banking" {
  name              = "core_banking_sql"
  data_factory_id   = azurerm_data_factory.ingest.id
  linked_service_id = azurerm_data_factory_linked_service_azure_sql_database.core_banking.id
}

resource "azurerm_data_factory_linked_service_data_lake_storage_gen2" "lake" {
  name                 = "lake"
  data_factory_id      = azurerm_data_factory.ingest.id
  url                  = azurerm_storage_account.lake.primary_dfs_endpoint
  use_managed_identity = true
}

# bronze/core_banking/<table>/batch_<window_id>.parquet, the layout the Spark job reads (WU-05).
resource "azurerm_data_factory_dataset_parquet" "bronze" {
  name                = "bronze_parquet"
  data_factory_id     = azurerm_data_factory.ingest.id
  linked_service_name = azurerm_data_factory_linked_service_data_lake_storage_gen2.lake.name
  compression_codec   = "snappy"
  parameters = {
    table_name = ""
    file_name  = ""
  }

  azure_blob_fs_location {
    file_system              = azurerm_storage_container.lake["bronze"].name
    path                     = "@concat('core_banking/', dataset().table_name)"
    dynamic_path_enabled     = true
    filename                 = "@dataset().file_name"
    dynamic_filename_enabled = true
  }
}

module "cdc_activities" {
  source                = "./adf"
  source_dataset        = azurerm_data_factory_dataset_azure_sql_table.core_banking.name
  source_linked_service = azurerm_data_factory_linked_service_azure_sql_database.core_banking.name
  bronze_dataset        = azurerm_data_factory_dataset_parquet.bronze.name
}

resource "azurerm_data_factory_pipeline" "cdc_ingest" {
  name            = "cdc_ingest"
  data_factory_id = azurerm_data_factory.ingest.id
  concurrency     = 1 # two runs at once would open the same window
  activities_json = module.cdc_activities.cdc_ingest_activities
}
