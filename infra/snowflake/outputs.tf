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

# The app's client ID, taken from the consent URL's `client_id` parameter: infra/session finds the service principal
# by it, since display names are not unique in a tenant.
output "azure_client_id" {
  value = regex("client_id=([0-9a-fA-F-]{36})", local.lake_azure.azure_consent_url)[0]
}
