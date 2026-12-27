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
ENVIRONMENT = f"{GROUP}/providers/Microsoft.App/managedEnvironments/cae-ca-appliance-demo-cus-01"
ROLE = f"{SUB}/providers/Microsoft.Authorization/roleAssignments/00000000-0000-0000-0000-000000000009"


def _item(kind, **values):
    return {"mode": "managed", "type": kind, "values": values}


STATE = {
    "values": {
        "root_module": {
            "resources": [
                _item("azurerm_resource_group", id=GROUP, name="rg-ca-appliance-demo-cus-01"),
                _item("azurerm_container_app", id=APP, name="ca-ca-appliance-demo-cus-01"),
                _item("azurerm_container_app_environment", id=ENVIRONMENT, name="cae-ca-appliance-demo-cus-01"),
                _item("azurerm_role_assignment", id=ROLE, name="role", role_definition_name="Reader"),
                _item("azuread_application", id="/applications/app-1", object_id="app-1", display_name="Pane"),
                _item("azuread_service_principal", id="/servicePrincipals/sp-1", object_id="sp-1", display_name="Pane"),
            ]
        }
    }
}

STUBS = r"""
$global:gone = $env:T_GONE -eq '1'; $global:token = 0; $global:asked = 0; $global:tries = 0; $global:purged = @()
function Say($Text) { Write-Host "CALL $Text" }
function terraform {
    $global:LASTEXITCODE = 0
    if ($args -contains 'show') { return ($global:gone ? '{"format_version":"1.0"}' : $env:T_STATE) }
    Say "destroy sub=$env:ARM_SUBSCRIPTION_ID tenant=$env:ARM_TENANT_ID args=[$env:TF_CLI_ARGS_destroy]"
    if ($env:T_CASE -eq 'destroy-fails') { $global:LASTEXITCODE = 1; return }
    if ($env:T_CASE -eq 'destroy-fails-once' -and ++$global:tries -eq 1) { $global:LASTEXITCODE = 1; return }
    $global:gone = $true
}
function az {
    $global:LASTEXITCODE = 0
    if ($args[0] -eq 'account' -and $args[1] -eq 'list') { return $env:T_ACCOUNTS }
    if ($args[0] -eq 'account') { $global:token++; return "token$global:token" }
    return $env:T_GROUP
}
function Read-Host { return $env:T_ANSWER }
function Start-Sleep { Microsoft.PowerShell.Utility\Start-Sleep -Milliseconds 100 }
function Invoke-WebRequest {
    param($Uri, $Headers, $Method = 'Get', [switch]$SkipHttpErrorCheck, $TimeoutSec, [switch]$Debug)
    $code = { param($n) @{ StatusCode = $n } }
    $bin = $Uri -like '*deletedItems*'
    if ($env:T_CASE -eq 'bin-forbidden' -and $bin) { return & $code 403 }
    if (-not $global:gone) { return & $code ($bin ? 404 : 200) }
    if ($env:T_CASE -eq 'no-answer') { throw 'connection refused' }
    $old = $Headers.Authorization -in 'Bearer token1', 'Bearer token2', 'Bearer token3', 'Bearer token4'
    if ($env:T_CASE -eq 'expired' -and $old) { return & $code 401 }
    if ($Method -eq 'Delete') {
        Say "purge $Uri"
        if ($env:T_CASE -eq 'purge-forbidden') { return & $code 403 }
        $global:purged += $Uri; return & $code 204
    }
    if ($bin) {
        if ($env:T_CASE -eq 'late-bin' -and ++$global:asked -le 4) { return & $code 404 }
        return & $code ($Uri -in $global:purged ? 404 : 200)
    }
    return & $code ($env:T_CASE -eq 'still-there' ? 200 : 404)
}
"""


@pytest.fixture
def run(tmp_path):
    record = tmp_path / "terraform.tfstate"
    record.write_text("{}")
    known = {"id": SUB.split("/")[2], "tenantId": "00000000-0000-0000-0000-000000000002", "name": "sample"}
    script = ROOT / "scripts" / "Remove-Appliance.ps1"

    def go(*args, case="", gone=False, state=STATE, group=(APP,), answer="rg-ca-appliance-demo-cus-01", accounts=True):
        options = f"-TerraformDir '{tmp_path}' -VerifySeconds 3 -SettleSeconds 1 {' '.join(args)}"
        command = (
            f"{STUBS}\ntry {{ & '{script}' {options}; exit $LASTEXITCODE }}"
            ' catch { Write-Host "STOPPED: $_"; exit 9 }'
        )
        env = os.environ | {
            "T_STATE": json.dumps(state),
            "T_GROUP": json.dumps(list(group)),
            "T_ANSWER": answer,
            "T_CASE": case,
            "T_GONE": "1" if gone else "0",
            "T_ACCOUNTS": json.dumps([known] if accounts else []),
            "TF_CLI_ARGS_destroy": "-target=x",
            "NO_COLOR": "1",
        }
        argv = [PWSH, "-NoProfile", "-Command", command]
        done = subprocess.run(argv, capture_output=True, text=True, env=env, timeout=60)
        return done.returncode, done.stdout + done.stderr

    go.record = record
    go.pending = tmp_path / "terraform.tfstate.removing"
    return go


def finished(run, code, out):
    assert code == 0 and "Done: all 6 items" in out, out
    assert "purge https://graph.microsoft.com/v1.0/directory/deletedItems/app-1" in out
    assert "purge https://graph.microsoft.com/v1.0/directory/deletedItems/sp-1" in out
    assert not run.pending.exists()


def test_removes_everything_empties_the_recycle_bin_and_confirms(run):
    code, out = run()
    finished(run, code, out)
    # the subscription and tenant come from the record, and an inherited -target cannot make the destroy partial
    assert f"destroy sub={SUB.split('/')[2]} tenant=00000000-0000-0000-0000-000000000002 args=[]" in out


def test_list_and_a_wrong_answer_remove_nothing(run):
    code, out = run("-List")
    assert code == 0 and "nothing was removed" in out and "Reader" in out and "CALL" not in out, out
    code, out = run(answer="yes")
    assert code == 1 and "nothing was removed" in out and "CALL" not in out, out
    assert not run.pending.exists()


def test_a_stranger_in_the_resource_group_stops_it_even_with_force(run):
    code, out = run("-Force", group=(APP, f"{GROUP}/providers/Microsoft.Storage/storageAccounts/hcwsample"))
    assert code == 9 and "hcwsample" in out and "CALL" not in out, out


def test_a_managed_certificate_of_a_recorded_environment_is_not_a_stranger(run):
    code, out = run("-List", group=(APP, f"{ENVIRONMENT}/managedCertificates/hcw-sample"))
    assert code == 0, out
    code, out = run("-List", group=(APP, f"{ENVIRONMENT}-other/managedCertificates/hcw-sample"))
    assert code == 9, out


def test_nothing_to_remove_is_said_only_when_there_is_a_record(run):
    code, out = run(state={"format_version": "1.0"})
    assert code == 0 and "nothing to remove" in out and "CALL" not in out, out
    run.record.unlink()
    code, out = run(state={"format_version": "1.0"})
    assert code == 9 and "does not mean nothing is deployed" in out, out


def test_an_unknown_subscription_and_an_unreadable_recycle_bin_stop_it_first(run):
    code, out = run(accounts=False)
    assert code == 9 and "cannot see the subscription" in out and "CALL" not in out, out
    code, out = run("-Force", case="bin-forbidden")
    assert code == 9 and "Nothing was removed" in out and "CALL" not in out, out


@pytest.mark.parametrize("case", ["expired", "late-bin"])
def test_an_expired_token_and_a_late_recycle_bin_are_waited_out(run, case):
    finished(run, *run("-Force", case=case))


@pytest.mark.parametrize(
    ("case", "words"),
    [
        ("destroy-fails", "run this again"),
        ("still-there", "not confirmed gone"),
        ("no-answer", "not confirmed gone"),
        ("purge-forbidden", "not allowed to"),
    ],
)
def test_an_interrupted_removal_never_says_done_and_the_next_run_finishes_it(run, case, words):
    code, out = run("-Force", case=case)
    assert code == 9 and words in out and "Done:" not in out, out
    assert run.pending.exists()
    code, out = run("-Force", gone=True)  # Terraform's record is empty by now: only the kept list knows the items
    finished(run, code, out)
    assert "CALL destroy" not in out


def test_a_passing_error_from_entra_is_retried_once(run):
    code, out = run("-Force", case="destroy-fails-once")
    finished(run, code, out)
    assert out.count("CALL destroy") == 2


def test_a_half_finished_destroy_still_purges_what_terraform_already_forgot(run):
    code, out = run("-Force", case="destroy-fails")
    assert code == 9, out
    items = STATE["values"]["root_module"]["resources"]
    left = {"values": {"root_module": {"resources": [i for i in items if i["type"].startswith("azurerm_")]}}}
    code, out = run("-Force", state=left)
    finished(run, code, out)
    assert "CALL destroy" in out


def test_only_entra_items_left_needs_the_subscription_named(run):
    items = STATE["values"]["root_module"]["resources"]
    state = {"values": {"root_module": {"resources": [i for i in items if i["type"].startswith("azuread_")]}}}
    code, out = run("-Force", state=state)
    assert code == 9 and "-SubscriptionId" in out and "CALL" not in out, out
    code, out = run("-Force", f"-SubscriptionId {SUB.split('/')[2]}", state=state, answer="")
    assert code == 0 and "Done: all 2 items" in out, out
