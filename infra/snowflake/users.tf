locals {
  # Service user => default role. Public keys come from <secrets_dir>/<lowercase user>.pub (scripts/gen-keypair.sh).
  service_users = {
    TERRAFORM_SVC = "ACCOUNTADMIN"
    DBT_SVC       = "TRANSFORMER"
    LOADER_SVC    = "LOADER"
  }
  public_keys = {
    for user, _ in local.service_users : user => (
      fileexists("${var.secrets_dir}/${lower(user)}.pub")
      ? join("", [for line in split("\n", file("${var.secrets_dir}/${lower(user)}.pub")) : trimspace(line) if !startswith(line, "-----")])
      : null
    )
  }
}

resource "snowflake_service_user" "svc" {
  for_each          = local.service_users
  name              = each.key
  default_role      = each.value
  default_warehouse = snowflake_warehouse.aml.name
  # Policies check current_role(); secondary roles would let a session act beyond its primary role.
  default_secondary_roles_option = "NONE"
  rsa_public_key                 = local.public_keys[each.key]
}

resource "snowflake_grant_account_role" "svc" {
  for_each  = { for user, role in local.service_users : user => role if role != "ACCOUNTADMIN" }
  role_name = snowflake_account_role.role[each.value].name
  user_name = snowflake_service_user.svc[each.key].name
}

# Terraform in CI manages the resource monitor, which only ACCOUNTADMIN can do.
resource "snowflake_grant_account_role" "terraform_admin" {
  role_name = "ACCOUNTADMIN"
  user_name = snowflake_service_user.svc["TERRAFORM_SVC"].name
}
