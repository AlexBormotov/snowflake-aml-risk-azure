# Core banking source (WU-12): a SQL server with Entra-only authentication (PLAN-002 D7) and the free-offer serverless
# database (D1). Its contents are rebuilt by every `make demo` (D5), so nothing in it needs to survive a session.

resource "azurerm_mssql_server" "source" {
  name                = "aml-source-${local.suffix}"
  resource_group_name = azurerm_resource_group.bootstrap.name
  location            = azurerm_resource_group.bootstrap.location
  version             = "12.0"
  minimum_tls_version = "1.2"
  tags                = local.tags

  azuread_administrator {
    # A display name only; the object id is what grants access.
    login_username              = "aml-owner"
    object_id                   = data.azurerm_client_config.current.object_id
    azuread_authentication_only = true
  }
}

# azurerm 5.13 cannot set the free-offer properties (hashicorp/terraform-provider-azurerm#23438); move to
# azurerm_mssql_database once it can.
resource "azapi_resource" "source_db" {
  type      = "Microsoft.Sql/servers/databases@2025-01-01"
  name      = "aml_source"
  parent_id = azurerm_mssql_server.source.id
  location  = azurerm_resource_group.bootstrap.location
  tags      = local.tags

  body = {
    sku = {
      name     = "GP_S_Gen5_2"
      tier     = "GeneralPurpose"
      family   = "Gen5"
      capacity = 2
    }
    properties = {
      useFreeLimit = true
      # Pause for the rest of the month when the free allowance is used up, instead of billing. Irreversible once
      # set to BillOverUsage, so it is pinned here.
      freeLimitExhaustionBehavior      = "AutoPause"
      maxSizeBytes                     = 34359738368 # 32 GB, the free-offer limit
      requestedBackupStorageRedundancy = "Local"
    }
  }
}
