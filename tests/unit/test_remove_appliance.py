"""scripts/Remove-Appliance.ps1 against stand-ins for terraform, az and the two web APIs: nothing real is contacted."""

import json
import os
import shutil
import subprocess

import pytest

from ..conftest import ROOT

PWSH = shutil.which("pwsh")
pytestmark = pytest.mark.skipif(PWSH is None, reason="PowerShell 7 is required")

SUB = "/subscriptions/00000000-0000-0000-0000-000000000001"
GROUP = f"{SUB}/resourceGroups/rg-ca-appliance-demo-cus-01"
APP = f"{GROUP}/providers/Microsoft.App/containerApps/ca-ca-appliance-demo-cus-01"
ROLE = f"{SUB}/providers/Microsoft.Authorization/roleAssignments/00000000-0000-0000-0000-000000000009"


def _item(kind, **values):
    return {"mode": "managed", "type": kind, "values": values}


STATE = {
    "values": {
        "root_module": {
            "resources": [
                _item("azurerm_resource_group", id=GROUP, name="rg-ca-appliance-demo-cus-01"),
                _item("azurerm_container_app", id=APP, name="ca-ca-appliance-demo-cus-01"),
                _item("azurerm_role_assignment", id=ROLE, name="role", role_definition_name="Reader"),
                _item("azuread_application", id="/applications/app-1", object_id="app-1", display_name="Pane"),
                _item("azuread_service_principal", id="/servicePrincipals/sp-1", object_id="sp-1", display_name="Pane"),
            ]
        }
    }
}

STUBS = r"""
$global:gone = $false; $global:purged = @(); $global:calls = [Collections.Generic.List[string]]::new()
function terraform {
    $global:LASTEXITCODE = 0
    if ($args -contains 'show') { return $env:T_STATE }
    $global:calls.Add("destroy sub=$env:ARM_SUBSCRIPTION_ID tenant=$env:ARM_TENANT_ID")
    if ($env:T_DESTROY -eq 'fail') { $global:LASTEXITCODE = 1; return }
    $global:gone = $true
}
function az {
    $global:LASTEXITCODE = 0
    if ($args[0] -eq 'account' -and $args[1] -eq 'list') { return $env:T_ACCOUNTS }
    if ($args[0] -eq 'account') { return 'token' }
    return $env:T_GROUP
}
function Read-Host { return $env:T_ANSWER }
function Start-Sleep { }
function Invoke-WebRequest {
    param($Uri, $Headers, $Method = 'Get', [switch]$SkipHttpErrorCheck, $TimeoutSec)
    if ($Method -eq 'Delete') { $global:purged += $Uri; $global:calls.Add("purge $Uri"); return @{ StatusCode = 204 } }
    $binned = $global:gone -and $Uri -notin $global:purged
    if ($Uri -like '*deletedItems*') { return @{ StatusCode = $binned ? 200 : 404 } }
    if ($global:gone -and $env:T_AFTER) { return @{ StatusCode = [int]$env:T_AFTER } }
    return @{ StatusCode = $global:gone ? 404 : 200 }
}
"""


def run(*args, state=STATE, group=(APP,), answer="rg-ca-appliance-demo-cus-01", destroy="", after="", accounts=True):
    known = {"id": SUB.split("/")[2], "tenantId": "00000000-0000-0000-0000-000000000002", "name": "sample"}
    script = ROOT / "scripts" / "Remove-Appliance.ps1"
    command = (
        f"{STUBS}\n$code = 0\ntry {{ & '{script}' -VerifySeconds 1 {' '.join(args)}; $code = $LASTEXITCODE }}"
        ' catch { Write-Host "STOPPED: $_"; $code = 9 }\n'
        '$global:calls | ForEach-Object { Write-Host "CALL $_" }\nexit $code'
    )
    env = os.environ | {
        "T_STATE": json.dumps(state),
        "T_GROUP": json.dumps(list(group)),
        "T_ANSWER": answer,
        "T_DESTROY": destroy,
        "T_AFTER": after,
        "T_ACCOUNTS": json.dumps([known] if accounts else []),
        "NO_COLOR": "1",
    }
    done = subprocess.run(
        [PWSH, "-NoProfile", "-Command", command], capture_output=True, text=True, env=env, timeout=60
    )
    return done.returncode, done.stdout + done.stderr


def test_removes_everything_empties_the_recycle_bin_and_confirms():
    code, out = run()
    assert code == 0 and "all 5 items were removed" in out, out
    # the subscription and tenant come from the record, not from the CLI's default
    assert f"destroy sub={SUB.split('/')[2]} tenant=00000000-0000-0000-0000-000000000002" in out
    assert "deletedItems/app-1" in out and "deletedItems/sp-1" in out


def test_list_and_a_wrong_answer_remove_nothing():
    code, out = run("-List")
    assert code == 0 and "nothing was removed" in out and "Reader" in out and "CALL" not in out, out
    code, out = run(answer="yes")
    assert code == 1 and "nothing was removed" in out and "CALL" not in out, out


def test_a_stranger_in_the_resource_group_stops_it_even_with_force():
    code, out = run("-Force", group=(APP, f"{GROUP}/providers/Microsoft.Storage/storageAccounts/hcwsample"))
    assert code == 9 and "hcwsample" in out and "CALL" not in out, out


def test_an_empty_record_and_an_unknown_subscription():
    code, out = run(state={"format_version": "1.0"})
    assert code == 0 and "nothing to remove" in out and "CALL" not in out, out
    code, out = run(accounts=False)
    assert code == 9 and "cannot see the subscription" in out and "CALL destroy" not in out, out


@pytest.mark.parametrize(
    ("options", "words"),
    [
        ({"destroy": "fail"}, "run this again"),
        ({"after": "200"}, "still reported"),
        ({"after": "403"}, "Could not check"),
    ],
)
def test_it_never_claims_success_it_did_not_see(options, words):
    code, out = run("-Force", **options)
    assert code == 9 and words in out and "Done:" not in out, out
