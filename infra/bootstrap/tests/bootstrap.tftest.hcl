# Asserts the configuration says what PLAN-002 WU-10 says, without credentials: mock providers stand in for Azure.
# Whether Azure accepts it is checked live by `make bootstrap-test`.

mock_provider "azurerm" {
  mock_data "azurerm_subscription" {
    defaults = {
      id              = "/subscriptions/00000000-0000-0000-0000-000000000000"
      subscription_id = "00000000-0000-0000-0000-000000000000"
    }
  }

  mock_data "azurerm_client_config" {
    defaults = {
      object_id = "11111111-1111-1111-1111-111111111111"
    }
  }

  # Generated mock ids are random strings; resources that parse an id need a well-formed one.
  mock_resource "azurerm_storage_account" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/aml-bootstrap/providers/Microsoft.Storage/storageAccounts/amltfstate"
    }
  }

  mock_resource "azurerm_mssql_server" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/aml-bootstrap/providers/Microsoft.Sql/servers/aml-source"
    }
  }

  mock_resource "azurerm_logic_app_workflow" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/aml-bootstrap/providers/Microsoft.Logic/workflows/aml-auto-destroy"
    }
  }

  mock_resource "azurerm_role_definition" {
    defaults = {
      role_definition_resource_id = "/subscriptions/00000000-0000-0000-0000-000000000000/providers/Microsoft.Authorization/roleDefinitions/22222222-2222-2222-2222-222222222222"
    }
  }
}

mock_provider "azapi" {}

variables {
  budget_contact_email = "owner@example.com"
}

run "budget_is_12_with_actual_and_forecast_notifications" {
  assert {
    condition     = azurerm_consumption_budget_subscription.monthly.amount == 12
    error_message = "the monthly budget must be $12"
  }
  assert {
    condition     = azurerm_consumption_budget_subscription.monthly.time_grain == "Monthly"
    error_message = "the budget must reset monthly"
  }
  assert {
    condition = toset([
      for n in azurerm_consumption_budget_subscription.monthly.notification : "${n.threshold_type} ${n.threshold}"
    ]) == toset(["Actual 50", "Actual 100", "Forecasted 100"])
    error_message = "notifications must be actual 50 %, actual 100 % and forecast 100 %"
  }
}

run "auto_destroy_runs_every_5_minutes" {
  assert {
    condition = (
      azurerm_logic_app_trigger_recurrence.every_5_minutes.frequency == "Minute"
      && azurerm_logic_app_trigger_recurrence.every_5_minutes.interval == 5
    )
    error_message = "the auto-destroy workflow must run every 5 minutes"
  }
}

run "auto_destroy_deletes_only_expired_session_groups" {
  assert {
    condition = (
      jsondecode(azurerm_logic_app_action_custom.list_session_groups.body).inputs.queries["$filter"]
      == "tagName eq 'managed_by' and tagValue eq 'aml-session'"
    )
    error_message = "the workflow must list only groups tagged managed_by = aml-session"
  }
  assert {
    condition = (
      jsondecode(azurerm_logic_app_action_custom.delete_expired_groups.body).actions.If_expired.expression
      == {
        and = [
          { equals = ["@item()?['tags']?['managed_by']", "aml-session"] },
          { less = ["@ticks(item()?['tags']?['expires_at'])", "@ticks(utcNow())"] },
        ]
      }
    )
    error_message = "a group is deleted only when it is tagged managed_by = aml-session and its expires_at has passed"
  }
  assert {
    condition = (
      keys(jsondecode(azurerm_logic_app_action_custom.delete_expired_groups.body).actions.If_expired.actions)
      == ["Delete_group"]
      && length(jsondecode(azurerm_logic_app_action_custom.delete_expired_groups.body).actions.If_expired["else"].actions) == 0
    )
    error_message = "the delete must sit in the expired branch only"
  }
  assert {
    condition     = azurerm_resource_group.bootstrap.tags.managed_by != "aml-session"
    error_message = "the bootstrap group must never carry the tag the workflow deletes"
  }
}

run "auto_destroy_identity_can_only_list_and_delete_groups" {
  assert {
    condition = toset(azurerm_role_definition.session_reaper.permissions[0].actions) == toset([
      "Microsoft.Resources/subscriptions/resourceGroups/read",
      "Microsoft.Resources/subscriptions/resourceGroups/delete",
    ])
    error_message = "the workflow's role must hold resource group read and delete only"
  }
  assert {
    condition     = azurerm_role_assignment.session_reaper.principal_id == azurerm_logic_app_workflow.auto_destroy.identity[0].principal_id
    error_message = "the role must be assigned to the workflow's managed identity"
  }
}

run "source_database_is_free_and_pauses_when_the_allowance_is_used" {
  assert {
    condition     = azapi_resource.source_db.body.properties.useFreeLimit == true
    error_message = "the source database must use the free offer"
  }
  assert {
    condition     = azapi_resource.source_db.body.properties.freeLimitExhaustionBehavior == "AutoPause"
    error_message = "the source database must pause, not bill, when the free allowance is used up"
  }
}

run "sql_server_accepts_entra_only" {
  assert {
    condition     = azurerm_mssql_server.source.azuread_administrator[0].azuread_authentication_only == true
    error_message = "the SQL server must accept Entra ID authentication only"
  }
}

run "state_storage_is_private_and_versioned" {
  assert {
    condition = (
      azurerm_storage_account.state.shared_access_key_enabled == false
      && azurerm_storage_account.state.allow_nested_items_to_be_public == false
      && azurerm_storage_account.state.blob_properties[0].versioning_enabled == true
    )
    error_message = "state storage must have no shared keys, no public blobs and versioning on"
  }
}
