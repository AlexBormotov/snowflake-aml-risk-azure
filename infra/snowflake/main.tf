resource "snowflake_database" "aml" {
  name    = var.database_name
  comment = "Customer Risk 360 / AML. Synthetic data only."
}

resource "snowflake_schema" "layer" {
  for_each = toset(["RAW", "SILVER", "VAULT", "MART", "AUDIT", "GOVERNANCE"])
  database = snowflake_database.aml.name
  name     = each.key
}

resource "snowflake_resource_monitor" "aml" {
  name                      = "AML_MONITOR"
  credit_quota              = var.monthly_credit_quota
  notify_triggers           = [50, 80]
  suspend_trigger           = 100
  suspend_immediate_trigger = 110
}

resource "snowflake_warehouse" "aml" {
  name                = var.warehouse_name
  warehouse_size      = "XSMALL"
  auto_suspend        = 60
  auto_resume         = "true"
  initially_suspended = true
  resource_monitor    = snowflake_resource_monitor.aml.fully_qualified_name
}
