"""The weekly reminder before an accepted-risk entry in `.trivyignore.yaml` expires (`register-expiry.yml`).

Two kinds of check. The static ones read the workflow: it runs on a schedule and by hand only, grants nothing at the
top and only `contents: read` and `issues: write` to its job, pins every action to a full SHA, puts no `${{ }}`
inside a script, reads the register, uses the 14-day window and the `image-scan-register` label, and looks for an
open issue before it opens one. The others run the workflow's own script against the real register and made-up
ones, with `gh` and `date` replaced by stand-in programs and the real yq, so what it does is tested, not only what it
says. They need bash and mikefarah's yq (GitHub's ubuntu-26.04 runners have both) and are skipped only where bash is
missing or `yq --version` does not say mikefarah."""

from __future__ import annotations

import copy
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from ..conftest import ROOT

WORKFLOW = ROOT / ".github" / "workflows" / "register-expiry.yml"
REGISTER = ROOT / ".trivyignore.yaml"
LABEL = "image-scan-register"
SHA_PIN = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")


def _load() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _script(doc: dict) -> str:
    runs = [step["run"] for step in doc["jobs"]["remind"]["steps"] if "run" in step]
    assert len(runs) == 1, "one script step"
    return runs[0]


def workflow_problems(doc: dict) -> list[str]:
    """Every way the workflow differs from the shared spec; an empty list means it matches."""
    found: list[str] = []
    # PyYAML reads the bare key `on` as True.
    triggers = doc.get("on", doc.get(True))
    if not isinstance(triggers, dict) or set(triggers) != {"schedule", "workflow_dispatch"}:
        found.append("triggers must be exactly schedule and workflow_dispatch")
    elif triggers["schedule"] != [{"cron": "41 3 * * 1"}] or triggers["workflow_dispatch"] not in (None, {}):
        found.append("schedule must be Mondays 03:41 UTC and workflow_dispatch must take no inputs")
    if doc.get("permissions") != {}:
        found.append("top-level permissions must be empty")
    jobs = doc.get("jobs") or {}
    if list(jobs) != ["remind"]:
        found.append("one job, remind")
        return found
    job = jobs["remind"]
    if job.get("permissions") != {"contents": "read", "issues": "write"}:
        found.append("the job's permissions must be exactly contents: read and issues: write")
    if doc.get("concurrency", {}).get("cancel-in-progress") is not False:
        found.append("concurrency must not cancel a run in progress")
    if job.get("timeout-minutes") != 5:
        found.append("timeout-minutes must be 5")
    for step in job.get("steps", []):
        if "uses" in step and not SHA_PIN.fullmatch(str(step["uses"])):
            found.append(f"{step['uses']} is not pinned to a 40-character SHA")
        checkout = str(step.get("uses", "")).startswith("actions/checkout@")
        if checkout and (step.get("with") or {}).get("persist-credentials") is not False:
            found.append("the checkout must set persist-credentials: false")
        if "${{" in str(step.get("run", "")):
            found.append("a run: script contains ${{ }} (pass values through env instead)")
    runs = [step["run"] for step in job.get("steps", []) if "run" in step]
    script = "\n".join(runs)
    if ".trivyignore.yaml" not in script:
        found.append("the script does not read .trivyignore.yaml")
    if "date -u -d '+14 days' +%F" not in script:
        found.append("the script does not use the 14-day window")
    if f"label={LABEL}" not in script:
        found.append(f"the script does not use the {LABEL} label")
    listed = script.find("gh issue list")
    created = script.find("gh issue create")
    if created == -1 or listed == -1 or listed > created:
        found.append("the script must look for an open issue before it creates one")
    return found


def test_the_workflow_matches_the_shared_spec():
    assert workflow_problems(_load()) == []


def _mutate(doc: dict, how: str) -> None:
    job = doc["jobs"]["remind"]
    step = job["steps"][1]
    match how:
        case "push trigger":
            doc[True]["push"] = {"branches": ["main"]}
        case "other cron":
            doc[True]["schedule"] = [{"cron": "0 0 * * *"}]
        case "top-level read":
            doc["permissions"] = {"contents": "read"}
        case "job writes contents":
            job["permissions"] = {"contents": "write", "issues": "write"}
        case "tag pin":
            job["steps"][0]["uses"] = "actions/checkout@v7"
        case "token on disk":
            job["steps"][0]["with"] = {}
        case "template in run":
            step["run"] = (
                step["run"].replace('"$GH_REPO"', '"${{ github.repository }}"', 1) + "\necho ${{ github.ref }}"
            )
        case "other register":
            step["run"] = step["run"].replace(".trivyignore.yaml", "register.yaml")
        case "other window":
            step["run"] = step["run"].replace("+14 days", "+7 days")
        case "other label":
            step["run"] = step["run"].replace(f"label={LABEL}", "label=security")
        case "no open-issue check":
            step["run"] = re.sub(r"gh issue list[^\n]*", "true", step["run"])
        case "cancel in progress":
            doc["concurrency"]["cancel-in-progress"] = True


@pytest.mark.parametrize(
    ("how", "expected"),
    [
        ("push trigger", "triggers must be exactly"),
        ("other cron", "Mondays 03:41 UTC"),
        ("top-level read", "top-level permissions must be empty"),
        ("job writes contents", "exactly contents: read and issues: write"),
        ("tag pin", "not pinned to a 40-character SHA"),
        ("token on disk", "persist-credentials: false"),
        ("template in run", "contains ${{ }}"),
        ("other register", "does not read .trivyignore.yaml"),
        ("other window", "14-day window"),
        ("other label", f"the {LABEL} label"),
        ("no open-issue check", "look for an open issue before"),
        ("cancel in progress", "must not cancel"),
    ],
)
def test_each_way_the_workflow_can_drift_from_the_spec_is_reported(how, expected):
    doc = copy.deepcopy(_load())
    _mutate(doc, how)
    assert any(expected in line for line in workflow_problems(doc)), workflow_problems(doc)


# Running the script itself.


def _is_mikefarah_yq() -> bool:
    found = shutil.which("yq")
    if found is None:
        return False
    try:
        version = subprocess.run([found, "--version"], capture_output=True, text=True, timeout=30, check=False)
    except OSError:
        return False
    return "mikefarah" in version.stdout + version.stderr


needs_tools = pytest.mark.skipif(
    shutil.which("bash") is None or not _is_mikefarah_yq(),
    reason="bash and mikefarah's yq (both on GitHub's ubuntu-26.04 runners) are needed",
)
YQ_EXPRESSION = """'.vulnerabilities[] | "\\(.expired_at) \\(.id)"'"""
# The form of the first draft: mikefarah's yq reads an unquoted 2027-01-23 as a timestamp and fails when a string is
# added to it ("unable to parse duration"), so every scheduled run would have gone red.
OLD_YQ_EXPRESSION = """'.vulnerabilities[] | .expired_at + " " + .id'"""

LIMIT = "2027-01-09"  # what the stand-in `date` answers for "+14 days"

FAKE_GH = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$GH_LOG"
case "$1 $2" in
  "issue list")
    case "$*" in
      *"--jq length"*) echo "$GH_OPEN" ;;
      *) echo 17 ;;
    esac ;;
  "issue create")
    while [ $# -gt 0 ]; do [ "$1" = --body-file ] && cp "$2" "$GH_BODY"; shift; done ;;
esac
exit 0
"""

FAKE_DATE = """#!/usr/bin/env bash
[ "$*" = "-u -d +14 days +%F" ] || { echo "unexpected date call: $*" >&2; exit 2; }
echo "$FAKE_LIMIT"
"""


def _entry(cve: str, expiry: str) -> str:
    return (
        f"  - id: {cve}\n    statement: >-\n      a reason long enough to be read by a stranger who checks it later\n"
        f"    owner: saulpatinojr\n    expired_at: {expiry}\n"
    )


def _run(
    tmp_path: Path, register: str | None, *, open_issues: int = 0, script_text: str | None = None
) -> tuple[subprocess.CompletedProcess, str]:
    work = tmp_path / "repo"
    stubs = tmp_path / "stubs"
    work.mkdir()
    stubs.mkdir()
    if register is not None:
        (work / ".trivyignore.yaml").write_text(register, encoding="utf-8")
    for name, body in (("gh", FAKE_GH), ("date", FAKE_DATE)):
        (stubs / name).write_text(body, encoding="utf-8")
        (stubs / name).chmod(0o755)
    log = tmp_path / "gh.log"
    log.write_text("", encoding="utf-8")
    script = tmp_path / "remind.sh"
    script.write_text(script_text or _script(_load()), encoding="utf-8")
    env = {
        "PATH": f"{stubs}{os.pathsep}{os.environ.get('PATH', '')}",
        "HOME": str(tmp_path),
        "TMPDIR": str(tmp_path),
        "GH_LOG": str(log),
        "GH_BODY": str(tmp_path / "body.md"),
        "GH_OPEN": str(open_issues),
        "GH_REPO": "example/example",
        "GH_TOKEN": "not-a-token",
        "FAKE_LIMIT": LIMIT,
    }
    result = subprocess.run(["bash", str(script)], cwd=work, env=env, capture_output=True, text=True, check=False)
    return result, log.read_text(encoding="utf-8")


def _creates(log: str) -> list[str]:
    return [line for line in log.splitlines() if line.startswith("issue create")]


@needs_tools
def test_the_real_register_runs_cleanly(tmp_path):
    """The real register is read without error; whether it opens an issue depends on today's date."""
    result, log = _run(tmp_path, REGISTER.read_text(encoding="utf-8"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(_creates(log)) <= 1


@needs_tools
def test_nothing_due_exits_cleanly_and_opens_no_issue(tmp_path):
    register = "vulnerabilities:\n" + _entry("CVE-2026-0001", "2027-03-01") + _entry("CVE-2026-0002", "2027-01-10")
    result, log = _run(tmp_path, register)
    assert result.returncode == 0, result.stdout + result.stderr
    assert log == "", "nothing due: no call to gh at all"
    assert "The earliest review date is 2027-01-10." in result.stdout


@needs_tools
def test_one_entry_due_opens_exactly_one_issue_naming_it(tmp_path):
    register = "vulnerabilities:\n" + _entry("CVE-2026-0001", "2027-03-01") + _entry("CVE-2026-0002", LIMIT)
    result, log = _run(tmp_path, register)
    assert result.returncode == 0, result.stdout + result.stderr
    creates = _creates(log)
    assert len(creates) == 1, log
    assert f"by {LIMIT}" in creates[0] and f"--label {LABEL}" in creates[0]
    assert "- `CVE-2026-0002`, review date 2027-01-09" in result.stdout
    assert "CVE-2026-0001" not in result.stdout


@needs_tools
def test_an_entry_already_past_its_date_is_due(tmp_path):
    result, log = _run(tmp_path, "vulnerabilities:\n" + _entry("CVE-2026-0003", "2026-01-01"))
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(_creates(log)) == 1


@needs_tools
def test_an_open_issue_means_no_second_issue(tmp_path):
    result, log = _run(tmp_path, "vulnerabilities:\n" + _entry("CVE-2026-0002", LIMIT), open_issues=1)
    assert result.returncode == 0, result.stdout + result.stderr
    assert _creates(log) == [], log
    assert "Issue #17 is already open" in result.stdout


@needs_tools
@pytest.mark.parametrize(
    "register",
    [
        None,
        "",
        "vulnerabilities: []\n",
        "vulnerabilities:\n  - id: CVE-2026-0001\n    owner: saulpatinojr\n",
        "vulnerabilities:\n  - id: CVE-2026-0001\n    expired_at: next quarter\n",
        "vulnerabilities:\n  - expired_at: 2027-01-01\n    owner: saulpatinojr\n",
        "vulnerabilities: [unclosed\n",
        "# nothing here\n",
        "vulnerabilities:\n" + _entry("not-an-advisory", "2027-01-01"),
        "vulnerabilities:\n" + _entry('"CVE-2026-0001 and more"', "2027-01-01"),
        "vulnerabilities:\n" + _entry('"[link](https://example.com)"', "2027-01-01"),
    ],
    ids=[
        "missing",
        "empty file",
        "empty list",
        "no expiry",
        "not a date",
        "no id",
        "not yaml",
        "no list",
        "id not an advisory",
        "id with a space",
        "id with markdown",
    ],
)
def test_a_missing_empty_or_unreadable_register_fails_the_run(tmp_path, register):
    result, log = _run(tmp_path, register)
    assert result.returncode != 0, result.stdout + result.stderr
    assert _creates(log) == []


@needs_tools
def test_the_issue_names_the_entry_links_the_register_and_says_how_it_is_closed(tmp_path):
    result, log = _run(tmp_path, "vulnerabilities:\n" + _entry("GHSA-abcd-1234-wxyz", f'"{LIMIT}"'))
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(_creates(log)) == 1, log
    body = (tmp_path / "body.md").read_text(encoding="utf-8")
    assert f"- `GHSA-abcd-1234-wxyz`, review date {LIMIT}" in body
    assert "https://github.com/example/example/blob/main/.trivyignore.yaml" in body
    assert (
        "Close this issue in the pull request that removes the entries or moves their dates; while it stays open, "
        "the next reminder is not opened." in body
    )
    assert body.rstrip().endswith("---\n_Opened by the weekly register-expiry workflow._")


@needs_tools
def test_the_old_expression_fails_with_the_real_yq(tmp_path):
    """Proves these tests run the real yq: the `+` form of the first draft fails on the real register."""
    script = _script(_load())
    assert f"yq -r {YQ_EXPRESSION}" in script
    result, log = _run(
        tmp_path,
        REGISTER.read_text(encoding="utf-8"),
        script_text=script.replace(YQ_EXPRESSION, OLD_YQ_EXPRESSION, 1),
    )
    assert result.returncode != 0 and "yq could not read" in result.stdout + result.stderr
    assert _creates(log) == []
