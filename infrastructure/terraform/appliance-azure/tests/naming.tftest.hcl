# Names and placement. Plan-only, with mock providers: nothing is created and no login is used.
# Pattern: rg-cont-ca-<environment>-<region>, then <type>-ca-appliance-<environment>-<region>-01, and everything that can be in a resource group is in this one.

mock_provider "azurerm" {}
mock_provider "azuread" {}

variables {
  environment       = "dev"
  image_ref         = "docker.io/hybridcloudworks/img-ca-appliance-app@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  scope_ids         = ["/subscriptions/00000000-0000-0000-0000-000000000001"]
  budget_start_date = "2026-11-01T00:00:00Z"
  alert_emails      = ["owner@example.test"]
  external_enabled  = false
}

run "every_name_follows_the_convention" {
  command = plan
  assert {
    condition = [
      azurerm_resource_group.app.name,
      azurerm_user_assigned_identity.app.name,
      azurerm_log_analytics_workspace.app.name,
      azurerm_container_app_environment.app.name,
      azurerm_container_app.api.name,
      azurerm_consumption_budget_resource_group.app[0].name,
      ] == [
      "rg-cont-ca-dev-cus",
      "id-ca-appliance-dev-cus-01",
      "log-ca-appliance-dev-cus-01",
      "cae-ca-appliance-dev-cus-01",
      "ca-ca-appliance-dev-cus-01",
      "budget-ca-appliance-dev-cus-01",
    ]
    error_message = "names must follow the HCW naming convention"
  }
  assert {
    condition = alltrue([for t in [
      azurerm_resource_group.app.tags,
      azurerm_user_assigned_identity.app.tags,
      azurerm_log_analytics_workspace.app.tags,
      azurerm_container_app_environment.app.tags,
      azurerm_container_app.api.tags,
    ] : alltrue([for k in ["workload", "environment", "owner", "costCenter", "managedBy", "criticality", "dataClassification"] : try(t[k], "") != ""])])
    error_message = "every resource carries the seven standard tags"
  }
  assert {
    condition = alltrue([for g in [
      azurerm_user_assigned_identity.app.resource_group_name,
      azurerm_log_analytics_workspace.app.resource_group_name,
      azurerm_container_app_environment.app.resource_group_name,
      azurerm_container_app.api.resource_group_name,
    ] : g == azurerm_resource_group.app.name])
    error_message = "every resource belongs in the appliance's own resource group"
  }
}

run "an_environment_word_outside_the_convention_is_refused" {
  command = plan
  variables {
    environment = "demo"
  }
  expect_failures = [var.environment]
}

run "a_container_app_name_over_32_characters_is_refused" {
  command = plan
  variables {
    workload = "cloudassessor"
  }
  expect_failures = [azurerm_container_app.api]
}
