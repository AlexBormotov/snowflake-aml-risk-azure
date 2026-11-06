locals {
  governance  = snowflake_schema.layer["GOVERNANCE"]
  mapping_fqn = "${snowflake_database.aml.name}.GOVERNANCE.ROLE_SEGMENT_MAP"
  clear_roles = join(", ", [for role in var.pii_clear_roles : "'${role}'"])
  mapping_rows = join(", ", flatten([
    for role, segments in var.role_segments : [for segment in segments : "('${role}', '${segment}')"]
  ]))
}

# Tag-based masking: dbt tags PII columns (plan.md D2); the tag carries one masking policy per data type.
resource "snowflake_masking_policy" "pii_varchar" {
  database = local.governance.database
  schema   = local.governance.name
  name     = "PII_MASK_VARCHAR"
  argument {
    name = "VAL"
    type = "VARCHAR"
  }
  return_data_type = "VARCHAR"
  body             = trimspace(templatefile("${path.module}/sql/pii_mask_varchar.sql", { clear_roles = local.clear_roles }))
}

resource "snowflake_masking_policy" "pii_date" {
  database = local.governance.database
  schema   = local.governance.name
  name     = "PII_MASK_DATE"
  argument {
    name = "VAL"
    type = "DATE"
  }
  return_data_type = "DATE"
  body             = trimspace(templatefile("${path.module}/sql/pii_mask_date.sql", { clear_roles = local.clear_roles }))
}

resource "snowflake_tag" "pii" {
  database = local.governance.database
  schema   = local.governance.name
  name     = "PII"
  comment  = "Columns holding personal data; masked by the attached policies."
  masking_policies = [
    snowflake_masking_policy.pii_varchar.fully_qualified_name,
    snowflake_masking_policy.pii_date.fully_qualified_name,
  ]
}

# snowflake_table is a preview resource in provider 2.22, so the mapping table is created with SQL.
resource "snowflake_execute" "role_segment_map" {
  execute    = "CREATE OR REPLACE TABLE ${local.mapping_fqn} (ROLE_NAME VARCHAR, SEGMENT VARCHAR) AS SELECT * FROM VALUES ${local.mapping_rows}"
  revert     = "DROP TABLE IF EXISTS ${local.mapping_fqn}"
  query      = "SELECT ROLE_NAME, SEGMENT FROM ${local.mapping_fqn} ORDER BY 1, 2"
  depends_on = [snowflake_warehouse.aml, snowflake_schema.layer]
}

resource "snowflake_row_access_policy" "segment" {
  database = local.governance.database
  schema   = local.governance.name
  name     = "SEGMENT_ACCESS"
  argument {
    name = "ROW_SEGMENT"
    type = "VARCHAR"
  }
  body       = trimspace(templatefile("${path.module}/sql/segment_access.sql", { mapping_table = local.mapping_fqn }))
  depends_on = [snowflake_execute.role_segment_map]
}

# dbt's post-hook attaches the tag and the row access policy after every rebuild (plan.md D2).
resource "snowflake_grant_privileges_to_account_role" "transformer_apply_tag" {
  account_role_name = snowflake_account_role.role["TRANSFORMER"].name
  privileges        = ["APPLY"]
  on_schema_object {
    object_type = "TAG"
    object_name = snowflake_tag.pii.fully_qualified_name
  }
}

resource "snowflake_grant_privileges_to_account_role" "transformer_apply_row_access" {
  account_role_name = snowflake_account_role.role["TRANSFORMER"].name
  privileges        = ["APPLY"]
  on_schema_object {
    object_type = "ROW ACCESS POLICY"
    object_name = snowflake_row_access_policy.segment.fully_qualified_name
  }
}
