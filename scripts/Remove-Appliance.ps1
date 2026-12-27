#requires -Version 7.2
<#
.SYNOPSIS
  Removes everything the appliance's Terraform created: Azure resources, role assignments and Entra registrations.
.DESCRIPTION
  Works only from Terraform's own record (terraform.tfstate), so it cannot touch anything Terraform did not create. The
  subscription and tenant are read from that record too, never from the default of the Azure CLI. It lists what will go,
  stops if the resource group holds anything else, asks for the group's name, removes everything, empties the two
  registrations from Entra's recycle bin, and then asks Azure and Entra whether each item is really gone.

  Before it removes anything it writes the list to terraform.tfstate.removing, beside the record and git-ignored (ids
  only, no secrets). If it is interrupted, run it again: it finishes that list, and deletes the file only once every
  item is confirmed gone. Emptying the recycle bin needs Application Administrator, Cloud Application Administrator or
  Global Administrator in Entra.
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
    # Only needed when the record holds nothing but Entra items, which do not say which subscription they belong to.
    [string]$SubscriptionId,
    # How long to wait for Azure and Entra to report each item as gone.
    [int]$VerifySeconds = 180,
    # How long the recycle bin must stay empty when a registration never showed up in it: it can arrive late.
    [int]$SettleSeconds = 30
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$arm = 'https://management.azure.com'
$graph = 'https://graph.microsoft.com/v1.0'

function Get-Tokens {
    # By subscription, so the CLI uses that subscription's own account and tenant and not its default.
    $script:headers = @{}
    foreach ($kind in 'arm', 'ms-graph') {
        $token = az account get-access-token --subscription $script:subscription --resource-type $kind --query accessToken -o tsv
        if ($LASTEXITCODE -ne 0 -or -not $token) { throw 'Not signed in to the subscription this was deployed to. Run az login, then run this again.' }
        $script:headers[$kind] = @{ Authorization = "Bearer $token" }
    }
}
# The HTTP status, or 0 when there was no answer. Never throws: the caller decides what "could not ask" means.
function Get-Status([string]$Uri, [string]$Kind, [string]$Method = 'Get') {
    try { [int](Invoke-WebRequest -Method $Method -Uri $Uri -Headers $script:headers[$Kind] -SkipHttpErrorCheck -TimeoutSec 30 -Debug:$false).StatusCode }
    catch { 0 }
}
function Get-Record {
    $json = terraform "-chdir=$dir" show -json | Out-String
    if ($LASTEXITCODE -ne 0) { throw "Terraform's record could not be read. Nothing was removed by this step." }
    foreach ($r in ($json | ConvertFrom-Json -Depth 100).values?.root_module?.resources) {
        if ($r.mode -ne 'managed') { continue }
        $label = @($r.values.role_definition_name, $r.values.name, $r.values.display_name).Where({ $_ }, 'First')
        [pscustomobject]@{ type = $r.type; id = "$($r.values.id)"; objectId = "$($r.values.object_id)"; name = ($label ? $label[0] : '') }
    }
}

$dir = (Resolve-Path $TerraformDir).Path
$pendingFile = Join-Path $dir 'terraform.tfstate.removing'
$pending = (Test-Path $pendingFile) ? (Get-Content $pendingFile -Raw | ConvertFrom-Json) : $null
if (-not $pending -and -not (Test-Path (Join-Path $dir 'terraform.tfstate'))) {
    throw "There is no Terraform record (terraform.tfstate) in $dir. That does not mean nothing is deployed: run this on the PC and in the folder it was deployed from."
}
$current = @(Get-Record)
$items = @(@($pending.items) + $current | Where-Object { $_ } | Sort-Object type, id -Unique)
if (-not $items) { Write-Host "Terraform's record is empty: there is nothing to remove."; exit 0 }

$azure = @($items | Where-Object { $_.id -match '^/subscriptions/' } | Sort-Object { $_.type -ne 'azurerm_resource_group' }, { $_.type -eq 'azurerm_role_assignment' })
if ($pending) { $subscription = $pending.subscription }
elseif ($azure -and $azure[0].id -match '^/subscriptions/([0-9a-fA-F-]{36})') { $subscription = $Matches[1] }
elseif ($SubscriptionId) { $subscription = $SubscriptionId }
else { throw 'Only Entra items are left, and they do not name a subscription. Run this again with -SubscriptionId.' }
$account = az account list --all -o json | Out-String | ConvertFrom-Json | Where-Object id -eq $subscription
if (-not $account) { throw 'The signed-in account cannot see the subscription this was deployed to. Run az login first.' }
Get-Tokens

Write-Host "Subscription: $($account.name)"
Write-Host "Terraform created these $($items.Count) items$($pending ? ' (finishing an earlier removal)' : ''):"
$items | ForEach-Object { Write-Host ('  {0}  {1}' -f $_.type, $_.name) }

$group = $items | Where-Object type -eq 'azurerm_resource_group' | Select-Object -First 1
if ($group) {
    $status = Get-Status "$arm$($group.id)?api-version=2021-04-01" 'arm'
    if ($status -eq 200) {
        $found = az resource list --subscription $subscription --resource-group $group.name --query '[].id' -o json | Out-String | ConvertFrom-Json
        if ($LASTEXITCODE -ne 0) { throw 'The resource group could not be listed. Nothing was removed.' }
        # A managed certificate for a custom domain is made outside Terraform and goes with its environment.
        $certificates = @($items | Where-Object type -eq 'azurerm_container_app_environment' | ForEach-Object { "$($_.id)/managedCertificates/" })
        $extra = @($found | Where-Object {
                $id = $_
                $id -and $id -notin $items.id -and -not ($certificates | Where-Object { $id.StartsWith($_, 'OrdinalIgnoreCase') })
            })
        if ($extra) {
            $names = ($extra | ForEach-Object { ($_ -split '/providers/')[-1] }) -join ', '
            throw "The resource group also holds something Terraform did not create: $names. Move or remove it first. Nothing was removed."
        }
    }
    elseif ($status -ne 404) { throw "The resource group could not be checked (HTTP $status). Nothing was removed." }
}
$entra = @($items | Where-Object { $_.type -in 'azuread_application', 'azuread_service_principal' -and $_.objectId })
if ($entra) {
    $status = Get-Status "$graph/directory/deletedItems/$($entra[0].objectId)" 'ms-graph'
    if ($status -notin 200, 404) { throw "Entra's recycle bin could not be read (HTTP $status), so the removal could not be finished. Nothing was removed." }
}
if ($List) { Write-Host 'List only: nothing was removed.'; exit 0 }

if (-not $Force) {
    $word = $group ? $group.name : 'remove'
    if ((Read-Host "This cannot be undone. Type $word to remove all of it") -cne $word) { Write-Host 'Not confirmed: nothing was removed.'; exit 1 }
}

@{ subscription = $subscription; items = $items } | ConvertTo-Json -Depth 5 | Set-Content $pendingFile
if ($current) {
    $names = 'ARM_SUBSCRIPTION_ID', 'ARM_TENANT_ID', 'TF_CLI_ARGS', 'TF_CLI_ARGS_destroy'
    $before = @{}
    foreach ($n in $names) { $before[$n] = [Environment]::GetEnvironmentVariable($n) }
    try {
        $env:ARM_SUBSCRIPTION_ID = $subscription
        $env:ARM_TENANT_ID = $account.tenantId
        $env:TF_CLI_ARGS = $null
        $env:TF_CLI_ARGS_destroy = $null
        # Twice at most: Entra sometimes answers "not found" for an item it still has, and a second pass gets past that.
        foreach ($attempt in 1, 2) {
            terraform "-chdir=$dir" destroy -input=false -auto-approve "-var-file=$VarFile"
            $code = $LASTEXITCODE
            if ($code -eq 0) { break }
            if ($attempt -eq 1) { Write-Host 'Terraform stopped early. Trying once more in 20 seconds.'; Start-Sleep -Seconds 20 }
        }
    }
    finally { foreach ($n in $names) { [Environment]::SetEnvironmentVariable($n, $before[$n]) } }
    if ($code -ne 0) { throw 'Terraform stopped before everything was removed. The list is kept: run this again to finish.' }
    if (@(Get-Record)) { throw 'Terraform still has items in its record. The list is kept: run this again to finish.' }
}

# Removal can outlast a token, so take new ones. A deleted registration waits 30 days in Entra's recycle bin.
Get-Tokens
$checks = @($entra | ForEach-Object { @{ Name = "$($_.name) in Entra's recycle bin"; Uri = "$graph/directory/deletedItems/$($_.objectId)"; Kind = 'ms-graph'; Bin = $true } })
$checks += @($entra | ForEach-Object {
        $kind = $_.type -eq 'azuread_application' ? 'applications' : 'servicePrincipals'
        @{ Name = "$($_.name) ($($_.type))"; Uri = "$graph/$kind/$($_.objectId)"; Kind = 'ms-graph' }
    })
$checks += @($items | Where-Object type -in 'azurerm_resource_group', 'azurerm_role_assignment' | ForEach-Object {
        $version = $_.type -eq 'azurerm_resource_group' ? '2021-04-01' : '2022-04-01'
        @{ Name = "$($_.name) ($($_.type))"; Uri = "$arm$($_.id)?api-version=$version"; Kind = 'arm' }
    })
$deadline = (Get-Date).AddSeconds($VerifySeconds)
$left = $checks
while ($true) {
    $left = @(foreach ($c in $left) {
            $c.Status = Get-Status $c.Uri $c.Kind
            if ($c.Status -eq 401) { Get-Tokens; $c.Status = Get-Status $c.Uri $c.Kind }
            if ($c.Status -eq 200 -and $c.Bin) {
                $c.Since = $null
                $c.Status = Get-Status $c.Uri $c.Kind 'Delete'
                if ($c.Status -in 200, 204) { $c.Purged = $true }
                $c
            }
            elseif ($c.Status -ne 404) { $c.Since = $null; $c }
            elseif ($c.Bin -and -not $c.Purged) {
                $c.Since ??= Get-Date
                if (((Get-Date) - $c.Since).TotalSeconds -lt $SettleSeconds) { $c }
            }
        })
    if (-not $left -or (Get-Date) -ge $deadline) { break }
    Start-Sleep -Seconds 5
}
if ($left) {
    $what = ($left | ForEach-Object { "$($_.Name) (HTTP $($_.Status))" }) -join ', '
    $why = ($left.Status -contains 403) ? ' HTTP 403 means your account is not allowed to: see the roles at the top of this script.' : ''
    throw "Terraform removed its items, but these are not confirmed gone: $what.$why The list is kept: run this again to finish."
}
Remove-Item $pendingFile
Write-Host "Done: all $($items.Count) items were removed. Azure and Entra confirm the resource group, role assignments and registrations are gone."
