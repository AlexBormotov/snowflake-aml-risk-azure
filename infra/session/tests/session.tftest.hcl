# Asserts the session configuration says what PLAN-002 WU-11 says, without credentials: mock providers stand in for
# Azure and the bootstrap state is overridden. `make up && make down` checks it live.

mock_provider "azurerm" {
  mock_data "azurerm_client_config" {
    defaults = {
      object_id = "11111111-1111-1111-1111-111111111111"
    }
  }

  # Generated mock ids are random strings; resources that parse an id need a well-formed one.
  mock_resource "azurerm_storage_account" {
    defaults = {
      id                   = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/aml-session/providers/Microsoft.Storage/storageAccounts/amllake0000"
      primary_dfs_endpoint = "https://amllake0000.dfs.core.windows.net/"
    }
  }

  mock_resource "azurerm_synapse_workspace" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/aml-session/providers/Microsoft.Synapse/workspaces/aml-synapse-0000"
    }
  }

  mock_resource "azurerm_data_factory" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/aml-session/providers/Microsoft.DataFactory/factories/aml-adf-0000"
    }
  }

  mock_resource "azurerm_data_factory_linked_service_azure_sql_database" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/aml-session/providers/Microsoft.DataFactory/factories/aml-adf-0000/linkedservices/core_banking_sql"
    }
  }
}

mock_provider "azuread" {
  mock_data "azuread_service_principal" {
    defaults = {
      object_id = "33333333-3333-3333-3333-333333333333"
    }
  }
}

override_data {
  target = data.terraform_remote_state.bootstrap
  values = {
    outputs = {
      location                  = "westeurope"
      name_suffix               = "0000"
      lake_storage_account_name = "amllake0000"
      sql_server_id             = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/aml-bootstrap/providers/Microsoft.Sql/servers/aml-source-0000"
      sql_server_fqdn           = "aml-source-0000.database.windows.net"
      sql_database_name         = "aml_source"
    }
  }
}

variables {
  expires_at = "2026-11-07T10:30:00Z"
  client_ip  = "203.0.113.7"
}

run "session_group_is_tagged_for_auto_destroy" {
  assert {
    condition = (
      azurerm_resource_group.session.tags.managed_by == "aml-session"
      && azurerm_resource_group.session.tags.expires_at == "2026-11-07T10:30:00Z"
    )
    error_message = "the session group must carry managed_by = aml-session and the expires_at it was created with"
  }
}

run "billable_resources_live_in_the_session_group" {
  assert {
    condition = alltrue([
      for name in [
        azurerm_storage_account.lake.resource_group_name,
        azurerm_synapse_workspace.spark.resource_group_name,
        azurerm_data_factory.ingest.resource_group_name,
      ] : name == azurerm_resource_group.session.name
    ])
    error_message = "every billable session resource must be inside the tagged group"
  }
  assert {
    condition     = azurerm_synapse_workspace.spark.managed_resource_group_name != azurerm_resource_group.session.name
    error_message = "Synapse's managed group is its own; it must not be the session group"
  }
}

run "spark_pool_is_3_small_nodes_on_3_5_pausing_after_5_minutes" {
  assert {
    condition = (
      azurerm_synapse_spark_pool.small.node_count == 3
      && azurerm_synapse_spark_pool.small.node_size == "Small"
      && azurerm_synapse_spark_pool.small.spark_version == "3.5"
      && azurerm_synapse_spark_pool.small.auto_pause[0].delay_in_minutes == 5
      && length(azurerm_synapse_spark_pool.small.auto_scale) == 0
    )
    error_message = "the pool must be a fixed 3 x Small Spark 3.5 pool with a 5-minute auto-pause"
  }
}

run "lake_is_hierarchical_and_private" {
  assert {
    condition = (
      azurerm_storage_account.lake.is_hns_enabled == true
      && azurerm_storage_account.lake.allow_nested_items_to_be_public == false
      && azurerm_storage_account.lake.shared_access_key_enabled == false
    )
    error_message = "the lake must be ADLS Gen2 with no public blobs and no shared keys"
  }
  assert {
    condition     = azurerm_storage_account.lake.name == "amllake0000"
    error_message = "the lake must keep the name fixed by infra/bootstrap, which Snowflake's external volume points at"
  }
}

run "identities_have_data_access_only_where_needed" {
  assert {
    condition = (
      azurerm_role_assignment.lake_writer["data_factory"].principal_id == azurerm_data_factory.ingest.identity[0].principal_id
      && azurerm_role_assignment.lake_writer["synapse"].principal_id == azurerm_synapse_workspace.spark.identity[0].principal_id
      && alltrue([for a in azurerm_role_assignment.lake_writer : a.scope == azurerm_storage_account.lake.id])
    )
    error_message = "ADF and Synapse must write to the lake through their managed identities, scoped to the lake"
  }
  assert {
    condition     = length(azurerm_role_assignment.snowflake_reader) == 0
    error_message = "no Snowflake role assignment before its client ID is known"
  }
}

run "snowflake_reads_the_lake_once_its_client_id_is_known" {
  variables {
    snowflake_client_id = "44444444-4444-4444-4444-444444444444"
  }
  assert {
    condition = (
      azurerm_role_assignment.snowflake_reader[0].role_definition_name == "Storage Blob Data Reader"
      && azurerm_role_assignment.snowflake_reader[0].principal_id == "33333333-3333-3333-3333-333333333333"
    )
    error_message = "Snowflake's principal must get read-only access to the lake"
  }
}

run "snowflake_principal_is_never_looked_up_by_name" {
  command = plan
  variables {
    snowflake_client_id = "snowflakeapp"
  }
  expect_failures = [var.snowflake_client_id]
}

run "pipeline_runs_one_at_a_time_against_the_bootstrap_source" {
  assert {
    condition     = azurerm_data_factory_pipeline.cdc_ingest.concurrency == 1
    error_message = "two concurrent runs would open the same CDC window"
  }
  assert {
    condition     = azurerm_data_factory_linked_service_azure_sql_database.core_banking.use_managed_identity == true
    error_message = "ADF must reach the source with its managed identity, not a password"
  }
  assert {
    condition     = strcontains(azurerm_data_factory_linked_service_azure_sql_database.core_banking.connection_string, "Initial Catalog=aml_source;")
    error_message = "the linked service must point at the bootstrap source database"
  }
}

run "expires_at_must_be_utc" {
  command = plan
  variables {
    expires_at = "2026-11-07 10:30"
  }
  expect_failures = [var.expires_at]
}
