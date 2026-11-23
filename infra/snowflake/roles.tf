locals {
  roles        = toset(["LOADER", "TRANSFORMER", "AML_INVESTIGATOR", "AML_ANALYST", "BI_READER"])
  reader_roles = toset(["AML_INVESTIGATOR", "AML_ANALYST", "BI_READER"])
  schema       = { for name, schema in snowflake_schema.layer : name => schema.fully_qualified_name }

  # role => schema => privileges on the schema itself
  schema_grants = {
    LOADER = { RAW = ["USAGE", "CREATE TABLE", "CREATE STAGE", "CREATE FILE FORMAT"] }
    TRANSFORMER = {
      RAW = ["USAGE"]
      # Iceberg tables over the Delta silver lake and the views dbt reads (PLAN-002 D3, A4); clear PII, so no
      # other role reads this schema.
      SILVER     = ["USAGE", "CREATE ICEBERG TABLE", "CREATE VIEW"]
      VAULT      = ["USAGE", "CREATE TABLE", "CREATE VIEW"]
      MART       = ["USAGE", "CREATE TABLE", "CREATE VIEW"]
      AUDIT      = ["USAGE", "CREATE TABLE", "CREATE VIEW"]
      GOVERNANCE = ["USAGE"]
    }
    AML_INVESTIGATOR = { MART = ["USAGE"] }
    AML_ANALYST      = { MART = ["USAGE"] }
    BI_READER        = { MART = ["USAGE"] }
  }
  schema_grant_list = merge([
    for role, schemas in local.schema_grants : {
      for schema, privileges in schemas : "${role}.${schema}" => { role = role, schema = schema, privileges = privileges }
    }
  ]...)

  # role.schema whose current and future tables and views the role reads.
  # Reader roles get no future grants on MART: dbt rebuilds marts with CREATE OR REPLACE, and a future grant would
  # expose each new table before the governance post-hook attaches masking and row access. dbt grants SELECT to
  # readers through its `grants` config, which runs after post-hooks.
  read_grants = {
    "TRANSFORMER.RAW" = { role = "TRANSFORMER", schema = "RAW" }
  }
  read_grant_list = merge([
    for key, grant in local.read_grants : {
      for plural in ["TABLES", "VIEWS"] : "${key}.${plural}" => merge(grant, { plural = plural })
    }
  ]...)
}

resource "snowflake_account_role" "role" {
  for_each = local.roles
  name     = each.key
}

resource "snowflake_grant_account_role" "to_sysadmin" {
  for_each         = local.roles
  role_name        = snowflake_account_role.role[each.key].name
  parent_role_name = "SYSADMIN"
}

resource "snowflake_grant_privileges_to_account_role" "warehouse_usage" {
  for_each          = local.roles
  account_role_name = snowflake_account_role.role[each.key].name
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "WAREHOUSE"
    object_name = snowflake_warehouse.aml.name
  }
}

resource "snowflake_grant_privileges_to_account_role" "database_usage" {
  for_each          = local.roles
  account_role_name = snowflake_account_role.role[each.key].name
  privileges        = ["USAGE"]
  on_account_object {
    object_type = "DATABASE"
    object_name = snowflake_database.aml.name
  }
}

resource "snowflake_grant_privileges_to_account_role" "schema" {
  for_each          = local.schema_grant_list
  account_role_name = snowflake_account_role.role[each.value.role].name
  privileges        = each.value.privileges
  on_schema {
    schema_name = local.schema[each.value.schema]
  }
}

resource "snowflake_grant_privileges_to_account_role" "read_future" {
  for_each          = local.read_grant_list
  account_role_name = snowflake_account_role.role[each.value.role].name
  privileges        = ["SELECT"]
  on_schema_object {
    future {
      object_type_plural = each.value.plural
      in_schema          = local.schema[each.value.schema]
    }
  }
}

resource "snowflake_grant_privileges_to_account_role" "read_all" {
  for_each          = local.read_grant_list
  account_role_name = snowflake_account_role.role[each.value.role].name
  privileges        = ["SELECT"]
  on_schema_object {
    all {
      object_type_plural = each.value.plural
      in_schema          = local.schema[each.value.schema]
    }
  }
}
