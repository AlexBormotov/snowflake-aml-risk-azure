output "warehouse" {
  value = snowflake_warehouse.aml.name
}

output "pii_tag" {
  value = snowflake_tag.pii.fully_qualified_name
}

output "row_access_policy" {
  value = snowflake_row_access_policy.segment.fully_qualified_name
}

output "role_segment_map" {
  value = snowflake_execute.role_segment_map.query_results
}

# The owner opens this once and consents for the account's Snowflake app (PLAN-002 D2).
output "azure_consent_url" {
  value = local.lake_azure.azure_consent_url
}

# The app's service principal in Entra is named by the part before the underscore and timestamp
# (`<APP_NAME>_<timestamp>`); infra/session gives it read access to the lake.
output "azure_service_principal" {
  value = replace(local.lake_azure.azure_multi_tenant_app_name, "/_[0-9]+$/", "")
}
