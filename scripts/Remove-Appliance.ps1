#requires -Version 7.2
<#
.SYNOPSIS
  Removes everything the appliance's Terraform created: Azure resources, role assignments and Entra registrations.
.DESCRIPTION
  Works only from Terraform's own record (terraform.tfstate), so it cannot touch anything Terraform did not create. The
  subscription and tenant are read from that record too, never from the default of the Azure CLI. It lists what will go,
  stops if the resource group holds anything else, asks for the group's name, removes everything, empties the two
  registrations from Entra's recycle bin, and then asks Azure and Entra whether each item is really gone.
.EXAMPLE
  pwsh scripts/Remove-Appliance.ps1 -List
  Shows what would be removed and changes nothing.
.EXAMPLE
  pwsh scripts/Remove-Appliance.ps1
#>
[CmdletBinding()]
param(
    # The settings file the deployment was made with, in the Terraform folder.
    [string]$VarFile = 'demo.tfvars',
    # Show what would be removed, then stop.
    [switch]$List,
    # Do not ask for the resource group's name. The other checks still run.
    [switch]$Force,
    [string]$TerraformDir = (Join-Path $PSScriptRoot '../infrastructure/terraform/appliance-azure'),
    # How long to wait for Azure and Entra to report each item as gone.
    [int]$VerifySeconds = 60
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false

function Assert-Ok([string]$What) { if ($LASTEXITCODE -ne 0) { throw "$What failed. Nothing further was done." } }
function Get-Token([string]$Tenant, [string]$Kind) {
    $token = az account get-access-token --tenant $Tenant --resource-type $Kind --query accessToken -o tsv
    if ($LASTEXITCODE -ne 0 -or -not $token) { throw "Not signed in to the deployment's tenant. Run: az login --tenant $Tenant" }
    @{ Authorization = "Bearer $token" }
}
# True: it exists. False: 404. Anything else is an error, because "could not ask" must never read as "gone".
function Test-Exists([string]$Uri, [hashtable]$Headers) {
    $status = (Invoke-WebRequest -Uri $Uri -Headers $Headers -SkipHttpErrorCheck -TimeoutSec 30).StatusCode
    if ($status -eq 404) { return $false }
    if ($status -ge 200 -and $status -lt 300) { return $true }
    throw "Could not check $($Uri.Split('?')[0]) (HTTP $status)."
}

$dir = (Resolve-Path $TerraformDir).Path
$state = (terraform "-chdir=$dir" show -json | Out-String | ConvertFrom-Json -Depth 100)
Assert-Ok 'Reading the Terraform record'
$items = @($state.values?.root_module?.resources | Where-Object { $_ -and $_.mode -eq 'managed' })
if (-not $items) { Write-Host "Terraform's record is empty: there is nothing to remove."; exit 0 }

$arm = 'https://management.azure.com'
$graph = 'https://graph.microsoft.com/v1.0'
$group = $items | Where-Object type -eq 'azurerm_resource_group'
$anyArmId = ($items | Where-Object { $_.type -like 'azurerm_*' -and $_.values.id -match '^/subscriptions/' } | Select-Object -First 1).values.id
if ($anyArmId -match '^/subscriptions/([0-9a-fA-F-]{36})') { $subscription = $Matches[1] }
else { throw 'The record names no subscription (only Entra items are left). Remove them with terraform destroy.' }
$account = az account list --all -o json | Out-String | ConvertFrom-Json | Where-Object id -eq $subscription
if (-not $account) { throw 'The signed-in account cannot see the subscription this was deployed to. Run az login first.' }
$armToken = Get-Token $account.tenantId 'arm'
$graphToken = Get-Token $account.tenantId 'ms-graph'

Write-Host "Subscription: $($account.name)"
Write-Host "Terraform created these $($items.Count) items:"
$items | ForEach-Object {
    $label = @($_.values.role_definition_name, $_.values.name, $_.values.display_name).Where({ $_ }, 'First')
    Write-Host ('  {0}  {1}' -f $_.type, ($label ? $label[0] : ''))
}

if ($group -and (Test-Exists "$arm$($group.values.id)?api-version=2021-04-01" $armToken)) {
    $known = $items.values.id | ForEach-Object { "$_".ToLowerInvariant() }
    $found = az resource list --subscription $subscription --resource-group $group.values.name --query '[].id' -o json | Out-String | ConvertFrom-Json
    Assert-Ok 'Listing the resource group'
    $extra = @($found | Where-Object { $_ -and $_.ToLowerInvariant() -notin $known })
    if ($extra) {
        $names = ($extra | ForEach-Object { ($_ -split '/providers/')[-1] }) -join ', '
        throw "The resource group also holds something Terraform did not create: $names. Move or remove it first. Nothing was removed."
    }
}
if ($List) { Write-Host 'List only: nothing was removed.'; exit 0 }

if (-not $Force) {
    $word = $group ? $group.values.name : 'remove'
    if ((Read-Host "This cannot be undone. Type $word to remove all of it") -cne $word) { Write-Host 'Not confirmed: nothing was removed.'; exit 1 }
}

$env:ARM_SUBSCRIPTION_ID = $subscription
$env:ARM_TENANT_ID = $account.tenantId
terraform "-chdir=$dir" destroy -input=false -auto-approve "-var-file=$VarFile"
if ($LASTEXITCODE -ne 0) { throw 'Terraform stopped before everything was removed. What is left is still in its record: run this again.' }

# A deleted registration waits 30 days in Entra's recycle bin. Only the ids from the record are emptied.
$apps = @($items | Where-Object type -eq 'azuread_application').values.object_id
$principals = @($items | Where-Object type -eq 'azuread_service_principal').values.object_id
$checks = @($items | Where-Object type -in 'azurerm_resource_group', 'azurerm_role_assignment' | ForEach-Object {
        $version = $_.type -eq 'azurerm_resource_group' ? '2021-04-01' : '2022-04-01'
        @{ Name = "$($_.type) $($_.values.name)"; Uri = "$arm$($_.values.id)?api-version=$version"; Headers = $armToken }
    })
$checks += @($apps | Where-Object { $_ } | ForEach-Object { @{ Name = "registration $_"; Uri = "$graph/applications/$_"; Headers = $graphToken } })
$checks += @($principals | Where-Object { $_ } | ForEach-Object { @{ Name = "enterprise application $_"; Uri = "$graph/servicePrincipals/$_"; Headers = $graphToken } })
$checks += @(@($apps) + @($principals) | Where-Object { $_ } | ForEach-Object { @{ Name = "recycle bin $_"; Uri = "$graph/directory/deletedItems/$_"; Headers = $graphToken; Purge = $true } })

$deadline = (Get-Date).AddSeconds($VerifySeconds)
do {
    $left = @($checks | Where-Object {
            $exists = Test-Exists $_.Uri $_.Headers
            if ($exists -and $_.Purge) { $null = Invoke-WebRequest -Method Delete -Uri $_.Uri -Headers $_.Headers -SkipHttpErrorCheck -TimeoutSec 30 }
            $exists
        })
    if ($left -and (Get-Date) -lt $deadline) { Start-Sleep -Seconds 5 }
} while ($left -and (Get-Date) -lt $deadline)
if ($left) { throw "Removed, but still reported by Azure or Entra: $($left.Name -join ', '). It can take a few minutes; check again before trusting it." }
Write-Host "Done: all $($items.Count) items were removed, and Azure and Entra confirm they are gone."
