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
GROUP = f"{SUB}/resourceGroups/rg-cont-ca-dev-cus"
APP = f"{GROUP}/providers/Microsoft.App/containerApps/ca-ca-appliance-dev-cus-01"
ENVIRONMENT = f"{GROUP}/providers/Microsoft.App/managedEnvironments/cae-ca-appliance-dev-cus-01"
ROLE = f"{SUB}/providers/Microsoft.Authorization/roleAssignments/00000000-0000-0000-0000-000000000009"


def _item(kind, **values):
    return {"mode": "managed", "type": kind, "values": values}


STATE = {
    "values": {
        "root_module": {
            "resources": [
                _item("azurerm_resource_group", id=GROUP, name="rg-cont-ca-dev-cus"),
                _item("azurerm_container_app", id=APP, name="ca-ca-appliance-dev-cus-01"),
                _item("azurerm_container_app_environment", id=ENVIRONMENT, name="cae-ca-appliance-dev-cus-01"),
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
    if ($args -contains 'show') {
        return ($global:gone -and $env:T_CASE -ne 'newer' ? '{"format_version":"1.0"}' : $env:T_STATE)
    }
    if ($args -contains 'plan') {
        Write-Host "TRIAL $args"
        $refused = $env:T_CASE -eq 'old-word' -and $args -notcontains '-var=environment=dev'
        if ($env:T_CASE -eq 'bad-settings' -or $refused) {
            $global:LASTEXITCODE = 1
            return 'Error: Invalid value for variable'
        }
        return
    }
    Say "terraform $args"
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
        Say "$($bin ? 'purge' : 'delete') $Uri"
        if ($env:T_CASE -eq 'purge-forbidden') { return & $code 403 }
        $global:purged += $Uri; return & $code 204
    }
    if ($bin) {
        if ($env:T_CASE -eq 'wrong-404' -and $Uri -like '*app-1' -and -not ($global:purged -like '*/applications/*')) {
            return & $code 404
        }
        if ($env:T_CASE -eq 'late-bin' -and ++$global:asked -le 4) { return & $code 404 }
        return & $code ($Uri -in $global:purged ? 404 : 200)
    }
    if ($env:T_CASE -eq 'wrong-404' -and $Uri -like '*/applications/*') {
        if ($global:purged -like '*/applications/*') { return & $code 404 }
        return & $code (++$global:asked -le 2 ? 404 : 200)
    }
    $deleted = $Uri -in $global:purged
    if ($env:T_CASE -eq 'forgotten' -and $Uri -notlike '*rg-cont*') { return & $code ($deleted ? 404 : 200) }
    return & $code ($env:T_CASE -eq 'still-there' ? 200 : 404)
}
"""


@pytest.fixture
def run(tmp_path):
    record = tmp_path / "terraform.tfstate"
    record.write_text("{}")
    known = {"id": SUB.split("/")[2], "tenantId": "00000000-0000-0000-0000-000000000002", "name": "sample"}
    script = ROOT / "scripts" / "Remove-Appliance.ps1"

    def go(*args, case="", gone=False, state=STATE, group=(APP,), answer="rg-cont-ca-dev-cus", accounts=True):
        options = f"-TerraformDir '{tmp_path}' -VerifySeconds 6 -SettleSeconds 1 {' '.join(args)}"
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
    go.folder = tmp_path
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


def test_what_terraform_forgot_is_deleted_by_its_own_id_but_never_the_group(run):
    code, out = run("-Force", case="forgotten")
    finished(run, code, out)
    assert "delete https://graph.microsoft.com/v1.0/applications/app-1" in out
    assert "delete https://graph.microsoft.com/v1.0/servicePrincipals/sp-1" in out
    assert f"delete https://management.azure.com{ROLE}" in out
    code, out = run("-Force", case="still-there")
    assert code == 9 and f"delete https://management.azure.com{GROUP}?" not in out, out


def test_settings_that_cannot_work_stop_it_before_anything_is_asked_or_written(run):
    code, out = run("-List", "-VarFile missing.tfvars")
    assert code == 9 and "no settings file missing.tfvars" in out, out
    code, out = run("-Force", case="bad-settings")
    assert code == 9 and "Invalid value for variable" in out and "CALL terraform" not in out, out
    assert "-refresh=false" not in out  # Terraform checks the settings' rules only when it refreshes
    assert not run.pending.exists()


def test_the_settings_file_is_found_and_an_old_environment_word_does_not_block(run):
    code, out = run("-Force")
    assert code == 0 and "-var" not in out, out
    (run.folder / "dev.tfvars").write_text("")
    code, out = run("-Force", case="old-word")
    assert code == 0 and "-auto-approve -input=false -var-file=dev.tfvars -var=environment=dev" in out, out


@pytest.mark.parametrize("group", ["rg-cont-ca-dev-cus", "rg-cont-ca-test-cus"])
def test_a_newer_deployment_is_left_alone_while_an_old_removal_is_finished(run, group):
    code, out = run("-Force", case="purge-forbidden")
    assert code == 9 and run.pending.exists(), out
    text = json.dumps(STATE).replace("rg-cont-ca-dev-cus", group).replace("app-1", "app-2").replace("sp-1", "sp-2")
    newer = json.loads(text.replace("000000000009", "000000000008"))
    code, out = run("-Force", gone=True, case="newer", state=newer)
    assert code == 0 and "newer deployment is still there" in out and not run.pending.exists(), out
    assert "CALL" in out and "CALL terraform" not in out and "app-2" not in out and "sp-2" not in out, out
    assert "deletedItems/app-1" in out and "deletedItems/sp-1" in out


def test_one_wrong_not_found_is_not_taken_for_gone(run):
    code, out = run("-Force", case="wrong-404")
    finished(run, code, out)
    assert "delete https://graph.microsoft.com/v1.0/applications/app-1" in out


def test_a_damaged_list_is_not_taken_for_nothing_to_do(run):
    run.pending.write_text("")
    code, out = run(state={"format_version": "1.0"})
    assert code == 9 and "damaged" in out, out


def test_a_registration_recorded_without_its_object_id_is_still_purged(run):
    state = json.loads(json.dumps(STATE).replace('"object_id": "sp-1"', '"object_id": null'))
    finished(run, *run("-Force", state=state))
