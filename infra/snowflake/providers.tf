locals {
  # SNOWFLAKE_ACCOUNT is `orgname-accountname`; account names cannot contain a hyphen, organization names can.
  account_parts     = split("-", var.snowflake_account)
  organization_name = join("-", slice(local.account_parts, 0, length(local.account_parts) - 1))
  account_name      = local.account_parts[length(local.account_parts) - 1]
}

provider "snowflake" {
  organization_name      = local.organization_name
  account_name           = local.account_name
  user                   = var.snowflake_user
  role                   = "ACCOUNTADMIN"
  authenticator          = "SNOWFLAKE_JWT"
  private_key            = file(var.private_key_path)
  private_key_passphrase = var.private_key_passphrase
  # The governance mapping table is filled by a CTAS, which needs a warehouse; it is created in this module.
  warehouse = var.warehouse_name
}
