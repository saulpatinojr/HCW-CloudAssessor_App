variable "workload" {
  type        = string
  description = "The workload word of the HCW naming convention: rg-cont-<workload>-<environment>-<location_short> for the group and <type>-<workload>-appliance-<environment>-<location_short>-01 for what is in it."
  default     = "ca"
  validation {
    condition     = can(regex("^[a-z][a-z0-9]*$", var.workload))
    error_message = "workload must be lower-case letters and digits."
  }
}
variable "environment" {
  type        = string
  description = "The environment word in every resource name and tag: prod, dev, test, stage, dr or sbx. No default: a name cannot be changed later without re-creating the resource."
  validation {
    condition     = contains(["prod", "dev", "test", "stage", "dr", "sbx"], var.environment)
    error_message = "environment must be one of the naming convention's words: prod, dev, test, stage, dr or sbx."
  }
}
variable "location" {
  type        = string
  description = "Azure region. [REVIEW REQUIRED] centralus is assumed."
  default     = "centralus"
}
variable "location_short" {
  type        = string
  description = "The region's short code in every resource name; change it together with location."
  default     = "cus"
  validation {
    condition     = can(regex("^[a-z0-9]{2,6}$", var.location_short))
    error_message = "location_short must be 2 to 6 lower-case letters or digits."
  }
}
variable "image_ref" {
  type        = string
  description = "The appliance image by digest, e.g. docker.io/hybridcloudworks/img-ca-appliance-app@sha256:<digest>. No default, so a plan never pulls a floating tag."
  validation {
    condition     = can(regex("^docker\\.io/hybridcloudworks/img-ca-appliance-app@sha256:[0-9a-f]{64}$", var.image_ref))
    error_message = "image_ref must be docker.io/hybridcloudworks/img-ca-appliance-app@sha256:<64 hex>."
  }
}
variable "scope_ids" {
  type        = list(string)
  description = "Subscriptions or resource groups the appliance may read (Reader + Cost Management Reader): /subscriptions/<guid> or /subscriptions/<guid>/resourceGroups/<name>. Also the CA_SCOPES value."
  validation {
    condition     = length(var.scope_ids) > 0 && alltrue([for s in var.scope_ids : can(regex("^/subscriptions/[0-9a-fA-F-]{36}(/resourceGroups/[^/]+)?$", s))])
    error_message = "scope_ids must hold at least one /subscriptions/<guid> or /subscriptions/<guid>/resourceGroups/<name> entry."
  }
}
variable "refresh_minutes" {
  type    = number
  default = 60
}
variable "public_results" {
  type        = bool
  description = "Release gate for the results routes (CA_PUBLIC_RESULTS). REVIEW.md R-006 is decided (2026-12-18), but opening results is a separate owner step that has not been taken: set true only on the owner's word, and only with auth_enabled = true (the appliance refuses to start otherwise, and so does the plan)."
  default     = false
}
variable "external_enabled" {
  type        = bool
  description = "Whether the Container App ingress is reachable from outside its environment. The default is true, which the plan refuses unless auth_enabled = true or the override below is set (REVIEW.md R-009, ticket CA-3). false makes the ingress internal, the private-only posture."
  default     = true
}
variable "auth_enabled" {
  type        = bool
  description = "Require a Microsoft Entra ID access token on every route except GET /api/health and, when the page can sign people in, the page's own files and GET /api/sign-in (CA_AUTH_ENABLED). This is the supported way to run an externally reachable appliance."
  default     = false
}
variable "dangerously_allow_unauthenticated_external_ingress" {
  type        = bool
  description = "DANGEROUS. Lets the plan accept external_enabled = true with auth_enabled = false, which publishes an appliance that does not check who calls it. Leave false. Setting it is a recorded owner decision (REVIEW.md), not a convenience."
  default     = false
}
variable "auth_create_app_registration" {
  type        = bool
  description = "With auth_enabled, create the Entra application, its app role (auth_role_value) and delegated scope (auth_scope_value), and its service principal (needs the azuread permissions in README.md). false uses an existing registration described by auth_tenant_id and auth_audiences."
  default     = true
}
variable "auth_tenant_id" {
  type        = string
  description = "Existing-registration mode only (auth_create_app_registration = false): the Entra tenant (directory) id whose tokens are accepted (CA_AUTH_TENANT_ID)."
  default     = ""
  validation {
    condition     = var.auth_tenant_id == "" || can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.auth_tenant_id))
    error_message = "auth_tenant_id must be empty or a GUID."
  }
}
variable "auth_audiences" {
  type        = list(string)
  description = "Existing-registration mode only: the audiences (aud claim) accepted, the application (client) id and/or its api:// URI (CA_AUTH_AUDIENCE)."
  default     = []
  validation {
    condition     = alltrue([for a in var.auth_audiences : can(regex("^[^\\s,]+$", a))])
    error_message = "auth_audiences entries must not be empty or contain spaces or commas."
  }
}
variable "auth_client_id" {
  type        = string
  description = "Existing-registration mode only: the application (client) id of a single-page application that may request the auth_scope_value scope (CA_AUTH_CLIENT_ID). Its redirect URI must be the appliance's address with a trailing slash. The API's service principal must have \"Assignment required\" on, or any member or guest of the tenant can obtain a token; auth_require_role = true is the second lock. Empty: the page cannot sign anyone in and needs a token like every other route."
  default     = ""
  validation {
    condition     = var.auth_client_id == "" || can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.auth_client_id))
    error_message = "auth_client_id must be empty or a GUID."
  }
}
variable "auth_authority_host" {
  type        = string
  description = "The Entra sign-in host name only, no scheme, path or port (CA_AUTH_AUTHORITY_HOST). It builds the issuer and the signing-key address. Sovereign clouds use their own host."
  default     = "login.microsoftonline.com"
  validation {
    condition     = can(regex("^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$", var.auth_authority_host))
    error_message = "auth_authority_host must be a lower-case host name only (no scheme, path or port)."
  }
}
variable "auth_role_value" {
  type        = string
  description = "The app role value a token may carry in its roles claim (CA_AUTH_REQUIRED_ROLES): an application, a managed identity or an assigned user. The registration this module creates defines the role with this value; an existing registration must define this role or the scope in auth_scope_value."
  default     = "Assessment.Read"
  validation {
    condition     = can(regex("^[A-Za-z0-9._-]{1,120}$", var.auth_role_value))
    error_message = "auth_role_value must be 1 to 120 letters, digits, dots, dashes or underscores."
  }
}
variable "auth_require_role" {
  type        = bool
  description = "Refuse a signed-in user's token that carries only the delegated scope (CA_AUTH_REQUIRE_ROLE). Everyone in auth_assigned_object_ids gets the role, so leave this true. false lets in anyone the tenant issues the scope to: only for an existing registration that defines no app role and requires assignment."
  default     = true
}
variable "auth_scope_value" {
  type        = string
  description = "The delegated scope a signed-in user's token may carry in its scp claim (CA_AUTH_REQUIRED_SCOPES). The registration this module creates defines the scope with this value. It must differ from auth_role_value: Entra and the azuread provider need every value unique across the app roles and scopes of one registration."
  default     = "access_as_user"
  validation {
    condition     = can(regex("^[A-Za-z0-9._-]{1,120}$", var.auth_scope_value))
    error_message = "auth_scope_value must be 1 to 120 letters, digits, dots, dashes or underscores."
  }
  validation {
    condition     = var.auth_scope_value != var.auth_role_value
    error_message = "auth_scope_value must differ from auth_role_value: the azuread provider refuses an app role and a delegated scope with the same value (duplicate value found)."
  }
}
variable "auth_clock_skew_seconds" {
  type        = number
  description = "Clock skew allowed when checking exp and nbf (CA_AUTH_CLOCK_SKEW_SECONDS), 0 to 300."
  default     = 60
  validation {
    condition     = var.auth_clock_skew_seconds >= 0 && var.auth_clock_skew_seconds <= 300 && floor(var.auth_clock_skew_seconds) == var.auth_clock_skew_seconds
    error_message = "auth_clock_skew_seconds must be a whole number from 0 to 300."
  }
}
variable "auth_assigned_object_ids" {
  type        = list(string)
  description = "Created-registration mode: object ids of the users, groups or service principals (including managed identities) given the app role (auth_role_value). The service principal requires assignment, so only these can sign in. Groups need Entra ID P1 or P2."
  default     = []
  validation {
    condition     = alltrue([for o in var.auth_assigned_object_ids : can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", o))])
    error_message = "auth_assigned_object_ids entries must be GUIDs (Entra object ids)."
  }
}
variable "auth_preauthorized_client_ids" {
  type        = list(string)
  description = "Created-registration mode: client application ids allowed to request the delegated scope without a consent prompt. Empty by default. For the real-tenant check in README.md, a sandbox may list the Azure CLI (04b07795-8ddb-461a-bbee-02f9e1bf7b46); do not do that in production."
  default     = []
  validation {
    condition     = alltrue([for c in var.auth_preauthorized_client_ids : can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", c))])
    error_message = "auth_preauthorized_client_ids entries must be GUIDs."
  }
}
variable "monthly_budget" {
  type        = number
  description = "Monthly budget amount (in the billing currency) for the appliance's resource group."
  default     = 50
}
variable "budget_start_date" {
  type        = string
  description = "First day of the month the budget starts, RFC 3339 (e.g. the current month's first day). Azure requires the first of a month, not more than twelve months ahead; no default, because any fixed date expires."
  validation {
    condition     = can(regex("^[0-9]{4}-(0[1-9]|1[0-2])-01T00:00:00Z$", var.budget_start_date))
    error_message = "budget_start_date must be the first day of a month in RFC 3339 UTC, e.g. 2026-11-01T00:00:00Z."
  }
}
variable "alert_emails" {
  type        = list(string)
  description = "Recipients of the 80 and 100 percent budget notifications. The resource-group budget is created only when this has at least one address: Azure requires a recipient on every budget notification, and a budget that tells nobody guards nothing. The default, an empty list, is the opt-out: no budget is created and the budget_notifications output says so. Each entry must be an email address and entries must be unique."
  default     = []
  validation {
    condition     = alltrue([for e in var.alert_emails : can(regex("^[^@[:space:]]+@[^@[:space:]]+\\.[^@[:space:]]+$", e))])
    error_message = "alert_emails entries must be email addresses such as owner@example.com (no blank entries, no spaces)."
  }
  validation {
    condition     = length(var.alert_emails) == length(distinct(var.alert_emails))
    error_message = "alert_emails must not repeat an address."
  }
}
variable "custom_domain" {
  type        = string
  description = "Optional custom hostname for the app; empty creates none."
  default     = ""
}
variable "tags" {
  type        = map(string)
  description = "Extra tags, or other values for the standard ones (owner, costCenter, criticality, dataClassification and so on)."
  default     = {}
}
