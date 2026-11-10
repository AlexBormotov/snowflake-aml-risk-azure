# Snowflake reads the Delta silver lake in place (PLAN-002 D2, D3). The volume and integration are persistent while the
# lake account is recreated each session under the same name, so Azure consent for Snowflake's app is given once.

resource "snowflake_external_volume" "lake" {
  name         = "AML_LAKE"
  allow_writes = "false"
  comment      = "Delta silver written by Synapse; read only."

  storage_location {
    storage_location_name = "silver"
    storage_provider      = "AZURE"
    storage_base_url      = "azure://${var.lake_storage_account}.blob.core.windows.net/silver/"
    azure_tenant_id       = var.azure_tenant_id
  }
}

resource "snowflake_catalog_integration_object_storage" "delta" {
  name         = "AML_DELTA"
  table_format = "DELTA"
  enabled      = true
}

# TRANSFORMER creates and refreshes the Iceberg tables (scripts/refresh_silver.py), so it owns them.
resource "snowflake_grant_privileges_to_account_role" "lake_usage" {
  for_each = {
    "EXTERNAL VOLUME" = snowflake_external_volume.lake.name
    "INTEGRATION"     = snowflake_catalog_integration_object_storage.delta.name
  }
  account_role_name = snowflake_account_role.role["TRANSFORMER"].name
  privileges        = ["USAGE"]
  on_account_object {
    object_type = each.key
    object_name = each.value
  }
}

locals {
  lake_azure = snowflake_external_volume.lake.describe_output[0].storage_locations[0].azure_storage_location[0]
}
