"""The image scan's accepted-risk register, pinned as tests (copied from the model in HCW-CloudCrawler_App).

Two things are checked here. The accepted-risk file `.trivyignore.yaml` must give every entry an id, a reason, an
owner and an expiry date, and must not hold an entry past its expiry (a stale decision turns this test red on every
pull request until someone reads the entry again). And `publish-images.yml` must keep its gate exactly as it was
(fixable HIGH/CRITICAL findings fail the run, and the gate never reads the register, so the register cannot hide a
finding that has a fix), followed by a register pass that reads the file, includes unfixed findings, scans with the
gate's database without a cache restore or a download, and does not fail the run (a broken register pass shows as a
warning). These are static checks of the files; they do not prove how Trivy or GitHub behave."""

from __future__ import annotations

import copy
import re
from datetime import date, timedelta

import pytest
import yaml

from ..conftest import ROOT

REGISTER = ROOT / ".trivyignore.yaml"
WORKFLOW = ROOT / ".github" / "workflows" / "publish-images.yml"
TRIVY_ACTION = "aquasecurity/trivy-action@"
MAX_DAYS_AHEAD = 180
# The Trivy release the gate installs (and the register pass reuses). 0.72.0 is the first with the plugin
# path-traversal fix (GHSA-69fq-xp46-6x23); the pin matches HCW-CloudCrawler_App's scripts/scan-image.sh.
PINNED_TRIVY = "v0.76.1"
MIN_TRIVY = (0, 72, 0)
REQUIRED = ("id", "statement", "owner", "expired_at")
OPTIONAL = ("paths", "purls")
VULN_ID = re.compile(r"^(CVE-\d{4}-\d{4,}|GHSA(-[23456789cfghjmpqrvwx]{4}){3}|DSA-\d+-\d+|DLA-\d+-\d+)$")
OWNER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")


def parse_register(text: str) -> list[dict[str, str]]:
    """Read the register: a `vulnerabilities:` list of flat entries; scalars are plain, quoted or `>-` folded blocks.

    The format is deliberately narrower than YAML: PyYAML (a dev dependency) would read the file, but it would also
    accept shapes Trivy and this check do not expect. A line that does not fit is an error, so the file cannot drift
    into a shape this test does not understand."""
    entries: list[dict[str, str]] = []
    key = ""
    block = False
    seen_root = False
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line == "vulnerabilities: []":
            return []
        if line == "vulnerabilities:":
            seen_root = True
            continue
        if not seen_root:
            raise ValueError(f"line {number}: expected 'vulnerabilities:' first: {line!r}")
        start = re.fullmatch(r"  - (\w+): ?(.*)", line)
        field = re.fullmatch(r"    (\w+): ?(.*)", line)
        if start or field:
            match = start or field
            assert match is not None
            if start:
                entries.append({})
            if not entries:
                raise ValueError(f"line {number}: a field before the first '- ' entry")
            key, value = match.group(1), match.group(2).strip()
            if key in entries[-1]:
                raise ValueError(f"line {number}: {key} appears twice in one entry")
            block = value in (">-", ">", "|", "|-")
            entries[-1][key] = "" if block else value.strip("\"'")
        elif block and line.startswith("      "):
            joined = f"{entries[-1][key]} {line.strip()}"
            entries[-1][key] = joined.strip()
        else:
            raise ValueError(f"line {number}: not an entry, a field or a folded line: {line!r}")
    if not seen_root:
        raise ValueError("no 'vulnerabilities:' list")
    return entries


def problems(entries: list[dict[str, str]], today: date) -> list[str]:
    """Every way an accepted-risk entry is not acceptable; an empty list means the register is sound."""
    found: list[str] = []
    ids: list[str] = []
    for position, entry in enumerate(entries, start=1):
        label = entry.get("id") or f"entry {position}"
        for name in REQUIRED:
            if not entry.get(name, "").strip():
                found.append(f"{label}: no {name}")
        for name in entry:
            if name not in REQUIRED + OPTIONAL:
                found.append(f"{label}: unknown field {name}")
        if entry.get("id") and not VULN_ID.fullmatch(entry["id"]):
            found.append(f"{label}: id is not a CVE, GHSA, DSA or DLA identifier")
        if entry.get("id"):
            ids.append(entry["id"])
        if entry.get("statement") and len(entry["statement"].split()) < 12:
            found.append(f"{label}: the reason is too short to be checked by a stranger")
        if entry.get("owner") and not OWNER.fullmatch(entry["owner"]):
            found.append(f"{label}: owner is not a GitHub user name")
        raw = entry.get("expired_at", "").strip()
        if raw:
            try:
                expiry = date.fromisoformat(raw)
            except ValueError:
                found.append(f"{label}: expired_at {raw!r} is not a YYYY-MM-DD date")
            else:
                if expiry <= today:
                    found.append(f"{label}: expired on {expiry}; re-read the entry and renew or remove it")
                elif expiry > today + timedelta(days=MAX_DAYS_AHEAD):
                    found.append(f"{label}: expires {expiry}, more than {MAX_DAYS_AHEAD} days ahead")
    found.extend(f"{name}: listed more than once" for name in sorted({i for i in ids if ids.count(i) > 1}))
    return found


GOOD = {
    "id": "CVE-2026-0001",
    "statement": "the flawed tool is installed but nothing in the appliance runs it and the container has no shell",
    "owner": "saulpatinojr",
    "expired_at": "2027-01-23",
}
TODAY = date(2026, 10, 25)


def test_the_register_is_sound_today():
    entries = parse_register(REGISTER.read_text(encoding="utf-8"))
    assert problems(entries, date.today()) == []


def test_a_sound_entry_passes():
    assert problems([dict(GOOD)], TODAY) == []


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"statement": ""}, "no statement"),
        ({"statement": "not reachable"}, "reason is too short"),
        ({"owner": ""}, "no owner"),
        ({"owner": "two words"}, "not a GitHub user name"),
        ({"expired_at": ""}, "no expired_at"),
        ({"expired_at": "next quarter"}, "not a YYYY-MM-DD date"),
        ({"expired_at": "2026-10-25"}, "expired on 2026-10-25"),
        ({"expired_at": "2026-01-01"}, "expired on 2026-01-01"),
        ({"expired_at": "2027-06-01"}, "more than 180 days ahead"),
        ({"id": "fake finding"}, "not a CVE, GHSA, DSA or DLA identifier"),
        ({"id": ""}, "no id"),
        ({"reason": "an extra field"}, "unknown field reason"),
    ],
)
def test_each_way_an_entry_can_be_wrong_is_reported(change, expected):
    entry = {**GOOD, **change}
    assert any(expected in line for line in problems([entry], TODAY)), problems([entry], TODAY)


def test_an_entry_missing_its_review_date_altogether_is_reported():
    entry = {k: v for k, v in GOOD.items() if k != "expired_at"}
    assert problems([entry], TODAY) == [f"{GOOD['id']}: no expired_at"]


def test_a_duplicate_id_is_reported():
    assert "CVE-2026-0001: listed more than once" in problems([dict(GOOD), dict(GOOD)], TODAY)


def test_the_parser_reads_quoted_plain_and_folded_values():
    text = (
        "# comment\nvulnerabilities:\n  - id: CVE-2026-0001\n    statement: >-\n      first part\n      second part\n"
        '    owner: "someone"\n    expired_at: 2027-01-23\n'
    )
    assert parse_register(text) == [
        {"id": "CVE-2026-0001", "statement": "first part second part", "owner": "someone", "expired_at": "2027-01-23"}
    ]


@pytest.mark.parametrize(
    "text",
    [
        "- id: CVE-2026-0001\n",
        "vulnerabilities:\n    id: CVE-2026-0001\n",
        "vulnerabilities:\n  - id: CVE-2026-0001\n    id: CVE-2026-0002\n",
        "vulnerabilities:\n  - id: CVE-2026-0001\n  stray: line\n",
        "misconfigurations:\n  - id: AVD-1\n",
    ],
)
def test_a_register_the_parser_cannot_read_is_an_error_not_a_pass(text):
    with pytest.raises(ValueError):
        parse_register(text)


def test_an_empty_register_is_allowed():
    assert parse_register("vulnerabilities: []\n") == []


def _steps() -> list[dict]:
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return doc["jobs"]["build-scan-publish"]["steps"]


def _trivy_steps() -> list[tuple[int, dict]]:
    return [(i, s) for i, s in enumerate(_steps()) if str(s.get("uses", "")).startswith(TRIVY_ACTION)]


def test_the_register_is_not_empty_and_every_entry_is_owned_by_the_owner():
    entries = parse_register(REGISTER.read_text(encoding="utf-8"))
    assert entries, "the register holds the decided base-image findings"
    assert {entry["owner"] for entry in entries} == {"saulpatinojr"}


def test_the_gate_is_unchanged_fixable_high_and_critical_fail_and_it_never_reads_the_register():
    trivy = _trivy_steps()
    assert len(trivy) == 2, "one gate and one register pass"
    _, gate = trivy[0]
    assert gate["with"] == {
        "image-ref": "${{ env.IMAGE }}:scan",
        "exit-code": "1",
        "severity": "HIGH,CRITICAL",
        "ignore-unfixed": True,
        "version": PINNED_TRIVY,
    }, "the gate is exactly as it was; feeding it the register could hide a finding that has a fix"
    assert "continue-on-error" not in gate and "if" not in gate
    assert "env" not in gate, "the gate downloads and uses the current vulnerability database"


def test_the_register_pass_runs_after_the_gate_with_the_gates_database_and_does_not_fail_the_run():
    (gate_at, gate), (register_at, register) = _trivy_steps()
    assert register_at > gate_at
    assert register["uses"] == gate["uses"], "the same pinned Trivy action as the gate"
    options = register["with"]
    assert options["trivyignores"] == ".trivyignore.yaml"
    assert options["ignore-unfixed"] is False, "the register pass must see the unfixed findings"
    assert options["severity"] == "HIGH,CRITICAL"
    assert options["exit-code"] == "0"
    assert options["skip-setup-trivy"] is True, "reuse the Trivy binary the gate installed"
    assert options["cache"] == "false", "no cache restore: an older cached database could replace the gate's"
    assert register["env"] == {"TRIVY_SKIP_DB_UPDATE": "true", "TRIVY_SKIP_JAVA_DB_UPDATE": "true"}, (
        "no download: scan with exactly the database the gate used, and no network failure can stop the release"
    )
    assert register["continue-on-error"] is True, "advisory: a broken register pass must not block a release"
    assert "if" not in register, "it runs only when the gate passed (the default)"
    for _, step in _trivy_steps():
        assert "cache-dir" not in step["with"], "both Trivy steps use the same database folder"
    steps = _steps()
    report = steps[register_at + 1]
    # It runs even when the register pass broke or the gate failed, but only when the gate ran at all: after a run
    # that an earlier step stopped (a guard, the version check) nothing was scanned and there is nothing to report.
    assert gate["id"] == "scan"
    assert report["if"] == "always() && (steps.scan.outcome == 'success' || steps.scan.outcome == 'failure')"
    assert "continue-on-error" not in report
    assert options["output"].split("/")[-1] in report["env"]["REPORT"]
    run = report["run"]
    assert "::warning" in run and "GITHUB_STEP_SUMMARY" in run
    assert "exit 1" not in run and "::error" not in run
    assert '.SchemaVersion == 2 and (.Results | type == "array")' in run, "an unreadable report is not a pass"
    assert run.index("SchemaVersion") < run.index("rows="), "the report is checked before it is read"
    push = next(i for i, s in enumerate(steps) if "push=true" in str((s.get("with") or {}).get("outputs", "")))
    assert register_at < push, "the register pass runs before anything is pushed"


def test_the_scan_cannot_be_made_to_pass_by_ignoring_its_result():
    text = WORKFLOW.read_text(encoding="utf-8")
    register_at = _trivy_steps()[1][0]
    allowed = [i for i, s in enumerate(_steps()) if "continue-on-error" in s]
    assert allowed == [register_at], "only the advisory register pass may continue on error"
    assert text.count("continue-on-error:") == 1, "no continue-on-error outside the steps (job level included)"
    assert "pull_request_target" not in text


def test_nothing_outside_the_two_steps_changes_how_trivy_runs():
    """A TRIVY_ setting at workflow or job level, a trivy.yaml, or a plain .trivyignore at the root would reach the
    gate as well, where it could hide a finding that has a fix."""
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    for scope in [doc.get("env") or {}, *((job.get("env") or {}) for job in doc["jobs"].values())]:
        assert not [key for key in scope if str(key).upper().startswith("TRIVY_")], scope
    for name in ("trivy.yaml", "trivy.yml", ".trivyignore"):
        assert not (ROOT / name).exists(), f"{name} at the root would be read by the gate too"


def trivy_version_problem(steps: list[dict]) -> str:
    """Why the Trivy steps do not run a pinned Trivy of at least MIN_TRIVY; an empty string means they do.

    Only a step without skip-setup-trivy installs Trivy, so exactly one step (the first) may install it, and it must
    name an exact release; every later step must reuse that binary. Without `version` the action installs its own
    default, which for the pinned action release is v0.70.0, older than the fix."""
    trivy = [s for s in steps if str(s.get("uses", "")).startswith(TRIVY_ACTION)]
    if not trivy:
        return "no Trivy step"
    installers = [s for s in trivy if (s.get("with") or {}).get("skip-setup-trivy") is not True]
    if installers != trivy[:1]:
        return "only the first Trivy step may install Trivy; every later one must set skip-setup-trivy: true"
    raw = str((installers[0].get("with") or {}).get("version", ""))
    match = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", raw)
    if not match:
        return f"the installing step names no exact Trivy release (version: {raw!r})"
    if tuple(int(part) for part in match.groups()) < MIN_TRIVY:
        return f"Trivy {raw} is older than 0.72.0, the first release with the plugin path-traversal fix"
    return ""


def test_the_gate_installs_a_pinned_trivy_new_enough_and_the_register_pass_reuses_it():
    steps = _steps()
    assert trivy_version_problem(steps) == ""
    assert _trivy_steps()[0][1]["with"]["version"] == PINNED_TRIVY


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda gate, register: gate["with"].pop("version"), "names no exact Trivy release"),
        (lambda gate, register: gate["with"].update(version="latest"), "names no exact Trivy release"),
        (lambda gate, register: gate["with"].update(version="v0.70.0"), "older than 0.72.0"),
        (lambda gate, register: gate["with"].update(version="v0.71.9"), "older than 0.72.0"),
        (lambda gate, register: register["with"].pop("skip-setup-trivy"), "only the first Trivy step may install"),
        (lambda gate, register: gate["with"].update({"skip-setup-trivy": True}), "only the first Trivy step"),
    ],
)
def test_each_way_the_trivy_pin_can_be_lost_is_reported(change, expected):
    steps = copy.deepcopy(_steps())
    trivy = [s for s in steps if str(s.get("uses", "")).startswith(TRIVY_ACTION)]
    change(trivy[0], trivy[1])
    assert expected in trivy_version_problem(steps)


def test_a_trivy_release_at_or_above_the_fix_passes():
    for version in ("v0.72.0", "v0.80.3", "v1.0.0"):
        steps = copy.deepcopy(_steps())
        next(s for s in steps if str(s.get("uses", "")).startswith(TRIVY_ACTION))["with"]["version"] = version
        assert trivy_version_problem(steps) == "", version
