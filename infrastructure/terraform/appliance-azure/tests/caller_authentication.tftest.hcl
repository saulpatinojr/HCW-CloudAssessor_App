# Caller authentication guard and plumbing (ticket CA-3). Plan-only, with mock providers: no credential, no network, no
# tenant and no subscription is touched, so `terraform test` is safe to run anywhere (CI runs it without any login).
# What these runs prove is what the configuration does at plan time. They do not prove how Entra or the appliance behave
# in a real tenant (README.md, "Sign-in", has the real-tenant runbook for that).

mock_provider "azurerm" {}

mock_provider "azuread" {
  mock_data "azuread_client_config" {
    defaults = {
      tenant_id = "00000000-0000-4000-8000-000000000001"
      object_id = "00000000-0000-4000-8000-000000000002"
    }
  }
}

variables {
  environment       = "demo"
  image_ref         = "docker.io/hybridcloudworks/img-ca-appliance-app@sha256:0000000000000000000000000000000000000000000000000000000000000000"
  scope_ids         = ["/subscriptions/00000000-0000-0000-0000-000000000001"]
  budget_start_date = "2026-11-01T00:00:00Z"
  # azurerm_consumption_budget_resource_group needs at least one notification block, so a plan needs a recipient even
  # though the variable's default (empty) is documented as "no notifications".
  alert_emails = ["owner@example.test"]
}

# The safe default: with nothing set, the ingress is external and there is no sign-in, so the plan must fail.
run "default_external_ingress_without_auth_is_refused" {
  command         = plan
  expect_failures = [azurerm_container_app.api]
}

run "explicit_external_ingress_without_auth_is_refused" {
  command = plan
  variables {
    external_enabled = true
    auth_enabled     = false
  }
  expect_failures = [azurerm_container_app.api]
}

# The override must be set on purpose, and it says so in the output.
run "override_allows_external_ingress_without_auth_and_says_so" {
  command = plan
  variables {
    dangerously_allow_unauthenticated_external_ingress = true
  }
  assert {
    condition     = startswith(output.caller_authentication, "NONE")
    error_message = "the override must be loud in the output"
  }
  assert {
    condition     = output.appliance_auth_settings == { CA_AUTH_ENABLED = "false" }
    error_message = "with sign-in off only CA_AUTH_ENABLED=false is set"
  }
}

# The override only relaxes the ingress rule; it does not let public results through without sign-in.
run "override_does_not_allow_public_results_without_auth" {
  command = plan
  variables {
    dangerously_allow_unauthenticated_external_ingress = true
    public_results                                     = true
  }
  expect_failures = [azurerm_container_app.api]
}

# The other supported posture: a private ingress needs no sign-in to plan.
run "private_ingress_plans_without_auth" {
  command = plan
  variables {
    external_enabled = false
  }
  assert {
    condition     = azurerm_container_app.api.ingress[0].external_enabled == false
    error_message = "external_enabled must reach the ingress"
  }
  assert {
    condition     = startswith(output.caller_authentication, "none")
    error_message = "a private ingress is reported as such"
  }
  assert {
    condition     = length(azuread_application.api) == 0
    error_message = "no Entra application without auth_enabled"
  }
}

# Sign-in on, registration created here: external ingress is allowed and every CA_AUTH_* value is wired.
run "auth_enabled_creates_the_registration_and_wires_the_settings" {
  command = plan
  variables {
    auth_enabled                  = true
    auth_assigned_object_ids      = ["00000000-0000-4000-8000-000000000006"]
    auth_preauthorized_client_ids = ["04b07795-8ddb-461a-bbee-02f9e1bf7b46"]
  }
  # A computed value is unknown at plan time; the override stands in for what Entra would return after an apply.
  override_resource {
    target          = azuread_application.api[0]
    override_during = plan
    values = {
      id        = "/applications/00000000-0000-4000-8000-000000000003"
      client_id = "00000000-0000-4000-8000-000000000004"
    }
  }
  override_resource {
    target          = azuread_service_principal.api[0]
    override_during = plan
    values = {
      object_id = "00000000-0000-4000-8000-000000000005"
    }
  }
  override_resource {
    target          = azuread_application.pane[0]
    override_during = plan
    values = {
      client_id = "00000000-0000-4000-8000-000000000007"
    }
  }
  override_resource {
    target          = azurerm_container_app_environment.app
    override_during = plan
    values = {
      id             = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-ca-appliance-demo-cus-01/providers/Microsoft.App/managedEnvironments/cae-ca-appliance-demo-cus-01"
      default_domain = "sample.example.test"
    }
  }
  assert {
    condition     = output.caller_authentication == "entra"
    error_message = "sign-in on is reported as entra"
  }
  assert {
    condition     = one([for s in azuread_application.pane[0].single_page_application : s.redirect_uris]) == toset(["https://ca-ca-appliance-demo-cus-01.sample.example.test/"])
    error_message = "the page's redirect address is exactly the appliance's own https address"
  }
  assert {
    condition     = azuread_application_pre_authorized.pane[0].authorized_client_id == "00000000-0000-4000-8000-000000000007"
    error_message = "the API pre-authorizes the page, so assigned users are not stopped at a consent prompt"
  }
  assert {
    condition     = output.pane_sign_in == "https://ca-ca-appliance-demo-cus-01.sample.example.test/"
    error_message = "the address to open is reported"
  }
  assert {
    condition = output.appliance_auth_settings == {
      CA_AUTH_ENABLED            = "true"
      CA_AUTH_TENANT_ID          = "00000000-0000-4000-8000-000000000001"
      CA_AUTH_AUDIENCE           = "00000000-0000-4000-8000-000000000004 api://00000000-0000-4000-8000-000000000004"
      CA_AUTH_CLIENT_ID          = "00000000-0000-4000-8000-000000000007"
      CA_AUTH_AUTHORITY_HOST     = "login.microsoftonline.com"
      CA_AUTH_CLOCK_SKEW_SECONDS = "60"
      CA_AUTH_REQUIRED_ROLES     = "Assessment.Read"
      CA_AUTH_REQUIRED_SCOPES    = "access_as_user"
      CA_AUTH_REQUIRE_ROLE       = "true"
    }
    error_message = "the CA_AUTH_* settings must match what entra.py validates"
  }
  assert {
    condition     = azuread_service_principal.api[0].app_role_assignment_required == true
    error_message = "assignment must be required, so only assigned callers can obtain a token"
  }
  assert {
    condition     = one([for a in azuread_application.api[0].api : a.requested_access_token_version]) == 2
    error_message = "v2 tokens, whose issuer and audience the code expects"
  }
  assert {
    condition     = azuread_application.api[0].sign_in_audience == "AzureADMyOrg"
    error_message = "single tenant only"
  }
  assert {
    condition     = one([for r in azuread_application.api[0].app_role : r.value]) == "Assessment.Read"
    error_message = "the app role the code requires"
  }
  assert {
    condition     = one([for a in azuread_application.api[0].api : one([for s in a.oauth2_permission_scope : s.value])]) == "access_as_user"
    error_message = "the delegated scope the code requires"
  }
  # The real azuread provider refuses a plan where one value is used by both an app role and a scope ("duplicate value
  # found"). Mock providers do not run that check, so it is asserted here, and statically in
  # tests/security/test_terraform_auth_guard.py.
  assert {
    condition = length(setintersection(
      toset([for r in azuread_application.api[0].app_role : r.value]),
      toset(flatten([for a in azuread_application.api[0].api : [for s in a.oauth2_permission_scope : s.value]])),
    )) == 0
    error_message = "no value may be both an app role and a delegated scope of the same registration"
  }
  assert {
    condition     = length(azuread_app_role_assignment.assigned) == 1 && length(azuread_application_pre_authorized.client) == 1
    error_message = "the assignment and the pre-authorized client are planned"
  }
  assert {
    condition     = output.auth_scope == "api://00000000-0000-4000-8000-000000000004/access_as_user"
    error_message = "the scope to request a token with"
  }
}

# An existing registration: nothing is created in Entra, the inputs are passed through.
run "existing_registration_passes_its_values_through" {
  command = plan
  variables {
    auth_enabled                 = true
    auth_create_app_registration = false
    auth_tenant_id               = "00000000-0000-4000-8000-0000000000aa"
    auth_audiences               = ["api://hcw-sample-assessor", "00000000-0000-4000-8000-0000000000bb"]
    auth_authority_host          = "login.example.test"
    auth_role_value              = "Assessment.Read"
    auth_scope_value             = "access_as_user"
    auth_clock_skew_seconds      = 30
  }
  assert {
    condition     = length(azuread_application.api) == 0 && length(azuread_service_principal.api) == 0
    error_message = "nothing is created in Entra for an existing registration"
  }
  assert {
    condition = output.appliance_auth_settings == {
      CA_AUTH_ENABLED            = "true"
      CA_AUTH_TENANT_ID          = "00000000-0000-4000-8000-0000000000aa"
      CA_AUTH_AUDIENCE           = "api://hcw-sample-assessor 00000000-0000-4000-8000-0000000000bb"
      CA_AUTH_AUTHORITY_HOST     = "login.example.test"
      CA_AUTH_CLOCK_SKEW_SECONDS = "30"
      CA_AUTH_REQUIRED_ROLES     = "Assessment.Read"
      CA_AUTH_REQUIRED_SCOPES    = "access_as_user"
      CA_AUTH_REQUIRE_ROLE       = "true"
    }
    error_message = "the CA_AUTH_* settings are the inputs"
  }
}

# The real-tenant check found that the provider refuses an app role and a scope that share a value. The variable
# validation turns that into a plan-time error here, offline.
run "scope_value_equal_to_the_role_value_is_refused" {
  command = plan
  variables {
    auth_enabled     = true
    auth_role_value  = "Assessment.Read"
    auth_scope_value = "Assessment.Read"
  }
  expect_failures = [var.auth_scope_value]
}

# The appliance refuses to start without a tenant and an audience, so the plan refuses first.
run "existing_registration_without_tenant_or_audience_is_refused" {
  command = plan
  variables {
    auth_enabled                 = true
    auth_create_app_registration = false
  }
  expect_failures = [azurerm_container_app.api]
}

run "assignments_without_a_created_registration_are_refused" {
  command = plan
  variables {
    auth_enabled                 = true
    auth_create_app_registration = false
    auth_tenant_id               = "00000000-0000-4000-8000-0000000000aa"
    auth_audiences               = ["api://hcw-sample-assessor"]
    auth_assigned_object_ids     = ["00000000-0000-4000-8000-000000000006"]
  }
  expect_failures = [azurerm_container_app.api]
}

# Public results need sign-in, as in the appliance's own startup check.
run "public_results_with_auth_plans" {
  command = plan
  variables {
    auth_enabled   = true
    public_results = true
  }
  assert {
    condition     = output.caller_authentication == "entra"
    error_message = "public results with sign-in plan"
  }
}

run "public_results_without_auth_is_refused" {
  command = plan
  variables {
    external_enabled = false
    public_results   = true
  }
  expect_failures = [azurerm_container_app.api]
}

# Input validation.
run "authority_host_must_be_a_bare_host_name" {
  command = plan
  variables {
    auth_enabled        = true
    auth_authority_host = "https://login.microsoftonline.com/"
  }
  expect_failures = [var.auth_authority_host]
}

run "tenant_id_must_be_a_guid" {
  command = plan
  variables {
    auth_enabled                 = true
    auth_create_app_registration = false
    auth_tenant_id               = "not-a-guid"
  }
  expect_failures = [var.auth_tenant_id]
}

run "clock_skew_is_bounded" {
  command = plan
  variables {
    auth_enabled            = true
    auth_clock_skew_seconds = 301
  }
  expect_failures = [var.auth_clock_skew_seconds]
}

run "audience_entries_must_not_hold_spaces" {
  command = plan
  variables {
    auth_enabled                 = true
    auth_create_app_registration = false
    auth_tenant_id               = "00000000-0000-4000-8000-0000000000aa"
    auth_audiences               = ["two words"]
  }
  expect_failures = [var.auth_audiences]
}

# An existing registration with its own page client: the id is passed through and the browser sign-in is offered.
run "existing_pane_client_is_passed_through" {
  command = plan
  variables {
    auth_enabled                 = true
    auth_create_app_registration = false
    auth_tenant_id               = "00000000-0000-4000-8000-0000000000aa"
    auth_audiences               = ["api://hcw-sample-assessor"]
    auth_client_id               = "00000000-0000-4000-8000-0000000000cc"
  }
  assert {
    condition     = output.appliance_auth_settings["CA_AUTH_CLIENT_ID"] == "00000000-0000-4000-8000-0000000000cc"
    error_message = "the page's client id reaches the appliance"
  }
  assert {
    condition     = length(azuread_application.pane) == 0
    error_message = "nothing is created in Entra for an existing registration"
  }
}

run "client_id_must_be_a_guid" {
  command = plan
  variables {
    auth_enabled   = true
    auth_client_id = "not-a-guid"
  }
  expect_failures = [var.auth_client_id]
}

# The scope alone does not get a person in: the created registration asks for the role as well.
run "the_app_role_is_required_by_default" {
  command = plan
  variables {
    auth_enabled = true
  }
  assert {
    condition     = local.auth_env["CA_AUTH_REQUIRE_ROLE"] == "true"
    error_message = "a scope-only token must be refused by default"
  }
}

run "a_client_id_is_refused_when_the_registration_is_created_here" {
  command = plan
  variables {
    auth_enabled   = true
    auth_client_id = "00000000-0000-4000-8000-000000000003"
  }
  expect_failures = [azurerm_container_app.api]
}
