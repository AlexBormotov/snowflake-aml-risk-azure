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
