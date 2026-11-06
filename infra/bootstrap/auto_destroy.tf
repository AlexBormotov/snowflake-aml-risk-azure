# Safety net for forgotten sessions (PLAN-002 D6): every 5 minutes, delete each resource group tagged
# managed_by = aml-session whose expires_at is in the past. The actions live in workflow/auto_destroy.json.

locals {
  auto_destroy_actions = jsondecode(templatefile("${path.module}/workflow/auto_destroy.json", {
    subscription_id = data.azurerm_subscription.current.subscription_id
  }))
}

resource "azurerm_logic_app_workflow" "auto_destroy" {
  name                = "aml-auto-destroy"
  resource_group_name = azurerm_resource_group.bootstrap.name
  location            = azurerm_resource_group.bootstrap.location
  tags                = local.tags

  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_logic_app_trigger_recurrence" "every_5_minutes" {
  name         = "Every_5_minutes"
  logic_app_id = azurerm_logic_app_workflow.auto_destroy.id
  frequency    = "Minute"
  interval     = 5
}

resource "azurerm_logic_app_action_custom" "list_session_groups" {
  name         = "List_session_groups"
  logic_app_id = azurerm_logic_app_workflow.auto_destroy.id
  body         = jsonencode(local.auto_destroy_actions.List_session_groups)
}

resource "azurerm_logic_app_action_custom" "delete_expired_groups" {
  name         = "Delete_expired_groups"
  logic_app_id = azurerm_logic_app_workflow.auto_destroy.id
  body         = jsonencode(local.auto_destroy_actions.Delete_expired_groups)

  # Runs after List_session_groups, which must exist in the workflow first.
  depends_on = [azurerm_logic_app_action_custom.list_session_groups]
}

# Least privilege first: list and delete resource groups, nothing else. If deleting a group's contents needs more,
# the window records it and this falls back to Contributor (D6).
resource "azurerm_role_definition" "session_reaper" {
  name              = "AML session reaper"
  scope             = data.azurerm_subscription.current.id
  description       = "Lists and deletes expired aml-session resource groups."
  assignable_scopes = [data.azurerm_subscription.current.id]

  permissions {
    actions = [
      "Microsoft.Resources/subscriptions/resourceGroups/read",
      "Microsoft.Resources/subscriptions/resourceGroups/delete",
    ]
  }
}

resource "azurerm_role_assignment" "session_reaper" {
  scope              = data.azurerm_subscription.current.id
  role_definition_id = azurerm_role_definition.session_reaper.role_definition_resource_id
  principal_id       = azurerm_logic_app_workflow.auto_destroy.identity[0].principal_id
  principal_type     = "ServicePrincipal"
}
