"""A version that is already published is not published again.

"Re-run jobs" on an old release run keeps the `push` event and the tag, so the guard against a run started by hand does
not stop it. Two scripts do: `scripts/refuse-published-release.py` (a GitHub Release, a draft included, exists for the
tag) and `scripts/refuse-published-tag.sh` (the version tag already exists on Docker Hub). Both
fail closed: not being able to tell is a failure, never "not published". The scripts run here against stand-ins for
`gh` and `curl`; nothing in this file talks to GitHub or Docker Hub, and no image or wheel is built. The stand-ins show
what the scripts do with an answer, not how GitHub or Docker Hub behave."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
WORKFLOWS = ROOT / ".github" / "workflows"
RELEASE_SCRIPT = SCRIPTS / "refuse-published-release.py"
IMAGE = "docker.io/hybridcloudworks/img-ca-appliance-app"
REPO = "owner/repo"
TAG = "v1.2.3"
WHEEL = "cloud_assessor_core-1.2.3-py3-none-any.whl"
SDIST = "cloud_assessor_core-1.2.3.tar.gz"
PROVENANCE = "cloud_assessor_core-1.2.3.intoto.jsonl"
ON_A_TAG = "github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')"
PUSHING = f"steps.gate.outputs.push == 'true' && {ON_A_TAG}"
TAG_FILTER = '  push:\n    tags: ["v[0-9]+.[0-9]+.[0-9]+"]\n'

# The full path, not the bare name: on Windows the bare name starts the WSL launcher in System32, not the bash on PATH.
BASH = shutil.which("bash")
needs_bash = pytest.mark.skipif(BASH is None, reason="bash not on PATH")
needs_jq = pytest.mark.skipif(shutil.which("jq") is None, reason="jq not on PATH")


def _load():
    spec = importlib.util.spec_from_file_location("refuse_published_release", RELEASE_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


guard = _load()


# --- scripts/refuse-published-release.py: a file on a release is never replaced ------------------------------------


def release(*names: str, tag: str = TAG, draft: bool = False, state: str = "uploaded") -> dict:
    return {"tag_name": tag, "draft": draft, "assets": [{"name": name, "state": state} for name in names]}


def answer(*pages: list[dict], code: int = 0, stderr: str = "") -> subprocess.CompletedProcess[str]:
    """What `gh api --paginate` prints: one JSON array per page, back to back."""
    return subprocess.CompletedProcess(["gh"], code, "".join(json.dumps(page) for page in pages), stderr)


@pytest.fixture
def github(monkeypatch):
    """Replace the script's `gh` with a stand-in that returns the answer a test sets, and records every call."""
    calls: list[tuple[str, ...]] = []
    state = {"answer": answer([])}

    def fake(*args: str) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        return state["answer"]

    monkeypatch.setattr(guard, "gh", fake)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    return state, calls


def test_a_version_with_no_release_yet_may_go_on(github):
    state, calls = github
    state["answer"] = answer([release(WHEEL, SDIST, PROVENANCE, tag="v1.2.2")])
    code, message = guard.check(REPO, TAG)
    assert code == 0 and message == f"ok: {TAG} has no release yet, so none of its files is attached"
    # One read-only question: the releases, drafts included (the tag's own endpoint does not list drafts).
    assert calls == [("api", "--paginate", f"repos/{REPO}/releases?per_page=100")]


@pytest.mark.parametrize("names", [(), (WHEEL,), (WHEEL, SDIST, PROVENANCE)])
def test_a_draft_left_by_an_earlier_run_is_refused_and_the_message_says_how_to_finish(github, names):
    """Nobody outside can see a draft, so it can be deleted and the version finished; a person does the deleting."""
    state, _ = github
    state["answer"] = answer([release(*names, draft=True)])
    code, message = guard.check(REPO, TAG)
    assert code == 1 and "an unfinished draft release exists for v1.2.3; nothing was changed" in message
    assert f"Delete the draft on https://github.com/{REPO}/releases (the tag stays)" in message
    assert "Re-run failed jobs" in message
    assert "already published" not in message and "next patch version" not in message


def test_a_version_that_is_already_published_is_refused_and_says_nothing_was_changed(github):
    state, _ = github
    state["answer"] = answer([release(WHEEL, SDIST, PROVENANCE)])
    code, message = guard.check(REPO, TAG)
    assert code == 1
    assert "this version is already published; nothing was changed" in message
    assert "a file on a release is never replaced" in message and "release the next version" in message
    for name in (WHEEL, SDIST, PROVENANCE):
        assert name in message


@pytest.mark.parametrize(
    ("present", "missing"),
    [
        ((), (WHEEL, SDIST, PROVENANCE)),  # a public release made by hand: it may be locked, so no file can follow
        ((WHEEL, SDIST), (PROVENANCE,)),
        ((WHEEL,), (SDIST, PROVENANCE)),
        ((SDIST,), (WHEEL, PROVENANCE)),
        ((PROVENANCE,), (WHEEL, SDIST)),
        ((WHEEL, PROVENANCE), (SDIST,)),
    ],
)
def test_a_release_that_stopped_half_way_is_refused_and_names_the_next_patch_version(github, present, missing):
    """The partial-publish rule: a re-run cannot finish a half-finished release, because it would build new files and
    a file on a release is never replaced. The message says what is there, what is not, and what to do."""
    state, _ = github
    state["answer"] = answer([release(*present, "notes.txt")])
    code, message = guard.check(REPO, TAG)
    assert code == 1
    assert "stopped half-way; nothing was changed" in message
    assert f"already holds {', '.join(present) or 'none of the files'} but not {', '.join(missing)}" in message
    assert "release the next patch version" in message and "If a release stops half-way" in message
    assert "already published" not in message and not message.startswith("ok")


def test_a_file_whose_upload_never_finished_still_counts_as_attached(github):
    """GitHub's states are `uploaded` and `open`; a file left `open` by a cut-off upload still holds its name."""
    state, _ = github
    state["answer"] = answer([release(WHEEL, state="open")])
    code, message = guard.check(REPO, TAG)
    assert code == 1 and "stopped half-way" in message


def without_draft_flag() -> dict:
    """A release whose answer does not say whether it is a draft: it must be treated as public."""
    entry = release()
    entry.pop("draft", None)
    return entry


@pytest.mark.parametrize(
    ("releases", "public"),
    [
        ([release(draft=True), release()], True),
        ([release(), release(draft=True)], True),
        ([release(draft=True), without_draft_flag()], True),
        ([release(), release()], True),
        ([release(draft=True), release(draft=True)], False),
    ],
)
def test_two_releases_for_one_tag_are_refused_and_only_a_draft_may_be_deleted(github, releases, public):
    """GitHub locks a published release, and the tag of a deleted one can never be used for a release again. So the
    advice may only ever be to delete a draft, and never to run the job again beside a public release."""
    state, _ = github
    state["answer"] = answer(releases)
    code, message = guard.check(REPO, TAG)
    assert code == 1
    assert "2 releases exist for v1.2.3" in message and "Nothing was built, attested or attached" in message
    assert "delete only an entry marked Draft (the tag stays)" in message
    assert "Never delete an entry that is not marked Draft" in message
    assert "should not be there" not in message
    assert ("One of them is already public, so do not run the job again" in message) is public
    assert ("All of them are marked Draft now" in message and "run the job again. If one" in message) is not public


def test_every_page_of_releases_is_read(github):
    state, _ = github
    older = [release(tag=f"v0.0.{n}") for n in range(100)]
    state["answer"] = answer(older, [release(WHEEL, SDIST, PROVENANCE)])
    code, message = guard.check(REPO, TAG)
    assert code == 1 and "already published" in message


@pytest.mark.parametrize(
    ("given", "words"),
    [
        (answer(code=1, stderr="HTTP 503: Service Unavailable"), "could not be listed: HTTP 503: Service Unavailable"),
        (answer(code=1, stderr="HTTP 403: rate limit exceeded"), "could not be listed: HTTP 403: rate limit exceeded"),
        (answer(code=124, stderr="gh did not answer within 120 seconds"), "gh did not answer within 120 seconds"),
        (answer(code=127, stderr="gh could not be started: missing"), "gh could not be started"),
        (answer(code=1), "could not be listed: gh failed"),
        (subprocess.CompletedProcess(["gh"], 0, "", ""), "did not come back as a list of releases"),
        (subprocess.CompletedProcess(["gh"], 0, "<html>busy</html>", ""), "could not be read"),
        (subprocess.CompletedProcess(["gh"], 0, '{"message": "Not Found"}', ""), "did not come back as a list"),
        (subprocess.CompletedProcess(["gh"], 0, '["v1.2.3"]', ""), "did not come back as a list"),
        (subprocess.CompletedProcess(["gh"], 0, '[{"tag_name": "v1.2.3"}]', ""), "files of the release"),
        (
            subprocess.CompletedProcess(["gh"], 0, '[{"tag_name": "v1.2.3", "assets": [{}]}]', ""),
            "files of the release",
        ),
        (subprocess.CompletedProcess(["gh"], 0, '[{"tag_name": "v1.2.3", "assets": {}}]', ""), "files of the release"),
    ],
)
def test_not_being_able_to_tell_is_a_failure_and_never_reads_as_not_published(github, given, words):
    state, _ = github
    state["answer"] = given
    code, message = guard.check(REPO, TAG)
    assert code == 1, message
    assert f"could not tell whether {TAG} is already published" in message and words in message
    assert "Nothing was built, attested or attached" in message and "run the job again" in message
    assert not message.startswith("ok"), "fail closed"


@pytest.mark.parametrize(
    ("error", "code", "words"),
    [
        (subprocess.TimeoutExpired(["gh"], 120), 124, "did not answer within 120 seconds"),
        (FileNotFoundError("gh"), 127, "could not be started"),
    ],
)
def test_a_gh_that_hangs_or_is_missing_is_a_failed_call_not_a_crash(monkeypatch, error, code, words):
    seen: dict = {}

    def run(command, **options):
        seen.update(command=command, options=options)
        raise error

    monkeypatch.setattr(guard.subprocess, "run", run)
    result = guard.gh("api", "x")
    assert result.returncode == code and words in result.stderr
    # gh by name, arguments as a list, no shell, a time limit, and a failure is read from the exit code.
    assert seen["command"] == ["gh", "api", "x"] and "shell" not in seen["options"]
    assert seen["options"]["timeout"] == guard.GH_TIMEOUT_SECONDS and seen["options"]["check"] is False


def test_the_three_files_are_the_ones_the_workflow_attaches():
    assert guard.expected_names(TAG) == [WHEEL, SDIST, PROVENANCE]
    text = (WORKFLOWS / "publish-core.yml").read_text(encoding="utf-8")
    assert 'provenance="provenance/cloud_assessor_core-${tag#v}.intoto.jsonl"' in text
    assert "--package cloud-assessor-core" in text


@pytest.mark.parametrize(
    "tag", ["", "1.2.3", "v1.2", "vtest", "v1.2.3-rc.1", "v01.2.3", "refs/tags/v1.2.3", "v1.2.3\n"]
)
def test_only_a_plain_version_tag_is_asked_about(github, capsys, tag):
    _, calls = github
    assert guard.main(["--repo", REPO, "--tag", tag]) == 2
    assert not calls, "nothing was asked of GitHub"
    assert "ERROR:" in capsys.readouterr().err


def test_the_repository_name_must_be_owner_and_name(github, capsys):
    _, calls = github
    assert guard.main(["--repo", "owner/repo/releases?x=1", "--tag", TAG]) == 2
    assert not calls and "expects --repo OWNER/NAME" in capsys.readouterr().err


def test_the_dry_run_asks_about_v_plus_the_engines_version(github, tmp_path, capsys):
    state, calls = github
    package = tmp_path / "packages" / "cloud-assessor-core"
    package.mkdir(parents=True)
    (package / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "1.2.3"\n', encoding="utf-8")
    assert guard.main(["--repo", REPO, "--rehearse", "--root", str(tmp_path)]) == 0
    assert "ok: v1.2.3 has no release yet" in capsys.readouterr().out and len(calls) == 1
    state["answer"] = answer([release(WHEEL, SDIST, PROVENANCE)])
    assert guard.main(["--repo", REPO, "--rehearse", "--root", str(tmp_path)]) == 1
    # A version that cannot be read is a wrong call, and nothing is asked.
    (package / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    calls.clear()
    assert guard.main(["--repo", REPO, "--rehearse", "--root", str(tmp_path)]) == 2 and not calls


def test_the_dry_run_reads_the_same_version_as_the_release_check():
    """`--rehearse` must name the tag that scripts/check-release-version.py rehearses: v + the engine's version."""
    tag, reason = guard.rehearsed_tag(ROOT)
    assert reason is None and guard.TAG.fullmatch(tag)
    release_check = (SCRIPTS / "check-release-version.py").read_text(encoding="utf-8")
    assert 'ENGINE = "packages/cloud-assessor-core"' in release_check
    assert guard.ENGINE_PYPROJECT == "packages/cloud-assessor-core/pyproject.toml"


def test_a_refusal_is_an_annotation_and_a_summary_line_under_actions(github, tmp_path, monkeypatch, capsys):
    state, _ = github
    state["answer"] = answer([release(WHEEL, SDIST, PROVENANCE)])
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert guard.main(["--repo", REPO, "--tag", TAG]) == 1
    printed = capsys.readouterr()
    assert "::error::this version is already published; nothing was changed" in printed.out
    assert "ERROR: this version is already published" in printed.err
    assert "### The release was not touched" in summary.read_text(encoding="utf-8")
    # Going on is one plain line and writes nothing to the summary.
    summary.unlink()
    state["answer"] = answer([])
    assert guard.main(["--repo", REPO, "--tag", TAG]) == 0
    assert capsys.readouterr().out.startswith("ok: ") and not summary.exists()


FAKE_GH = r"""#!/usr/bin/env bash
echo "gh $*" >> "$FAKE_LOG"
printf '%s' "${FAKE_RELEASES-[]}"
exit "${FAKE_EXIT:-0}"
"""


@pytest.mark.skipif(os.name == "nt", reason="a stand-in `gh` is a shell script, which Windows cannot start by name")
@pytest.mark.parametrize(
    ("answers", "code", "words"),
    [
        ({}, 0, "ok: v1.2.3 has no release yet"),
        ({"FAKE_RELEASES": json.dumps([release(WHEEL, SDIST, PROVENANCE)])}, 1, "already published"),
        ({"FAKE_RELEASES": json.dumps([release(WHEEL, SDIST)])}, 1, "stopped half-way"),
        ({"FAKE_EXIT": "1"}, 1, "could not tell whether v1.2.3 is already published"),
        ({"FAKE_RELEASES": ""}, 1, "could not tell whether v1.2.3 is already published"),
    ],
)
def test_the_script_as_the_workflow_runs_it_against_a_stand_in_gh(tmp_path, answers, code, words):
    stand_in = tmp_path / "gh"
    stand_in.write_text(FAKE_GH, encoding="utf-8")
    stand_in.chmod(0o755)
    env = {"PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", "FAKE_LOG": str(tmp_path / "gh.log"), **answers}
    result = subprocess.run(
        [sys.executable, "-I", str(RELEASE_SCRIPT), "--repo", REPO, "--tag", TAG],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=120,
    )  # fmt: skip
    assert result.returncode == code, result.stdout + result.stderr
    assert words in result.stdout + result.stderr
    asked = (tmp_path / "gh.log").read_text(encoding="utf-8")
    assert asked == f"gh api --paginate repos/{REPO}/releases?per_page=100\n", "one read-only question"


def test_the_release_script_is_stdlib_only_and_only_reads():
    text = RELEASE_SCRIPT.read_text(encoding="utf-8")
    imports = set(re.findall(r"(?m)^(?:import|from) (\w+)", text))
    assert imports <= {"__future__", "argparse", "json", "os", "re", "subprocess", "sys", "tomllib", "pathlib"}
    code = "\n".join(line.split("#", 1)[0] for line in text.split('"""', 2)[2].splitlines())
    # Its one call to GitHub is a GET of the releases; it never uploads, creates, edits or deletes.
    assert code.count("gh(") == 2, "the wrapper and one call"
    for word in ("--method", "-X", "release upload", "release create", "release delete", "release edit", "shell=True"):
        assert word not in code, word


# --- scripts/refuse-published-tag.sh: a published image tag is never rebuilt or moved -----------------------------

FAKE_REGISTRY_CURL = r"""#!/usr/bin/env bash
echo "curl $*" >> "$FAKE_LOG"
args=" $* "
if [[ "$args" == *"auth.docker.io/token"* ]]; then
  [ "${FAKE_TOKEN_EXIT:-0}" = 0 ] || exit "$FAKE_TOKEN_EXIT"
  printf '%s' "${FAKE_TOKEN_JSON-{\"token\":\"hcw-sample-read-token\"\}}"
  exit 0
fi
if [[ "$args" == *"registry-1.docker.io/v2/"* ]]; then
  [ "${FAKE_REGISTRY_EXIT:-0}" = 0 ] || exit "$FAKE_REGISTRY_EXIT"
  printf '%s' "${FAKE_STATUS:-404}"
  exit 0
fi
exit 64
"""


def run_script(name: str, *args: str, env: dict[str, str], path: Path | None = None):
    full = {"PATH": f"{path}{os.pathsep}{os.environ['PATH']}" if path else os.environ["PATH"], **env}
    return subprocess.run(
        [BASH, str(SCRIPTS / name), *args], cwd=ROOT, env=full, capture_output=True, text=True, timeout=120
    )


@pytest.fixture
def registry(tmp_path):
    script = tmp_path / "curl"
    script.write_text(FAKE_REGISTRY_CURL, encoding="utf-8", newline="\n")
    script.chmod(0o755)
    return tmp_path, tmp_path / "curl.log"


def published(registry, ref=f"{IMAGE}:v0.1.2", image=IMAGE, **answers: str):
    path, log = registry
    env = {"FAKE_LOG": str(log), **answers}
    if image is not None:
        env["IMAGE"] = image
    return run_script("refuse-published-tag.sh", ref, env=env, path=path), log


@needs_bash
@needs_jq
def test_an_image_version_that_is_not_published_yet_may_go_on(registry):
    result, log = published(registry, FAKE_STATUS="404")
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"ok: {IMAGE}:v0.1.2 is not published yet" in result.stdout
    calls = log.read_text(encoding="utf-8")
    assert "scope=repository:hybridcloudworks/img-ca-appliance-app:pull" in calls, "a read-only token for this image"
    assert "https://registry-1.docker.io/v2/hybridcloudworks/img-ca-appliance-app/manifests/v0.1.2" in calls
    assert "--head" in calls, "a HEAD request: nothing is downloaded"
    assert "hcw-sample-read-token" not in result.stdout + result.stderr, "the token is never printed"


@needs_bash
@needs_jq
def test_an_image_version_that_is_already_published_is_refused_and_says_nothing_was_changed(registry):
    result, _ = published(registry, FAKE_STATUS="200")
    assert result.returncode == 1
    assert "this version is already published; nothing was changed" in result.stderr
    assert "is not published yet" not in result.stdout


@needs_bash
@needs_jq
@pytest.mark.parametrize(
    ("answers", "words"),
    [
        ({"FAKE_STATUS": "401"}, "the registry answered HTTP 401"),
        ({"FAKE_STATUS": "403"}, "the registry answered HTTP 403"),
        ({"FAKE_STATUS": "429"}, "the registry answered HTTP 429"),
        ({"FAKE_STATUS": "500"}, "the registry answered HTTP 500"),
        ({"FAKE_STATUS": "503"}, "the registry answered HTTP 503"),
        ({"FAKE_STATUS": "301"}, "the registry answered HTTP 301"),
        ({"FAKE_STATUS": "000"}, "the registry answered HTTP 000"),
        ({"FAKE_STATUS": " "}, "the registry answered HTTP"),
        ({"FAKE_REGISTRY_EXIT": "6"}, "the registry did not answer"),
        ({"FAKE_REGISTRY_EXIT": "28"}, "the registry did not answer"),
        ({"FAKE_TOKEN_EXIT": "22"}, "Docker Hub gave no read token"),
        ({"FAKE_TOKEN_JSON": "{}"}, "the read token answer held no token"),
        ({"FAKE_TOKEN_JSON": '{"token":""}'}, "the read token answer held no token"),
        ({"FAKE_TOKEN_JSON": "<html>busy</html>"}, "the read token answer"),
    ],
)
def test_not_being_able_to_ask_the_registry_is_a_failure_and_never_reads_as_not_published(registry, answers, words):
    result, _ = published(registry, **answers)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "could not tell whether" in result.stderr and words in result.stderr
    assert "Nothing was built, pushed or changed" in result.stderr
    assert "is not published yet" not in result.stdout, "fail closed"


@needs_bash
@pytest.mark.parametrize(
    "ref",
    [
        "",
        IMAGE,
        f"{IMAGE}:latest",
        f"{IMAGE}:vtest",
        f"{IMAGE}:v0.1",
        f"{IMAGE}:v0.1.2-rc.1",
        f"{IMAGE}:v0.1.2-dev",
        f"{IMAGE}@sha256:{'0' * 64}",
        "docker.io/hcw-sample/other:v0.1.2",
        f"{IMAGE}-other:v0.1.2",
        f"{IMAGE}:v0.1.2/../../x",
    ],
)
def test_the_registry_guard_only_looks_at_a_version_tag_of_the_one_image(registry, ref):
    result, log = published(registry, ref=ref)
    assert result.returncode == 2 and "expects" in result.stderr
    assert not log.exists(), "nothing was asked of Docker Hub"


@needs_bash
def test_the_registry_guard_needs_the_image_name_from_the_workflow(registry):
    result, log = published(registry, image=None)
    assert result.returncode == 2 and "usage:" in result.stderr and not log.exists()
    result, log = published(registry, image="ghcr.io/hybridcloudworks/img-ca-appliance-app")
    assert result.returncode == 2 and not log.exists()


def test_only_two_status_codes_decide_and_everything_else_fails_closed():
    script = (SCRIPTS / "refuse-published-tag.sh").read_text(encoding="utf-8")
    assert script.startswith("#!/usr/bin/env bash\n") and "\nset -euo pipefail\n" in script
    assert "curl -k" not in script and "--insecure" not in script
    cases = script.split('case "$status" in', 1)[1].split("esac", 1)[0]
    assert re.findall(r"(?m)^  (\S+)\)\r?$", cases) == ["404", "200", "429", "*"], (
        "404 goes on, 200 refuses, 429 and the rest cannot tell"
    )
    too_many = cases.split("  429)", 1)[1].split("  *)", 1)[0]
    assert too_many.count("cannot_tell ") == 1 and "the registry answered HTTP 429" in too_many, (
        "429 cannot tell either; it only says where to look"
    )
    go_on = cases.split("  200)", 1)[0]
    assert go_on.count("exit") == 0 and "is not published yet" in go_on, "only 404 goes on"
    code = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith("#"))
    assert "exit 0" not in code, "the only way to exit 0 is to reach the end after a 404"


# --- the workflows: where the two checks run, and what a publishing step needs ---------------------------------------


def workflow(name: str) -> tuple[str, dict, list[dict]]:
    text = (WORKFLOWS / name).read_text(encoding="utf-8").replace("\r\n", "\n")
    doc = yaml.safe_load(text)
    (job,) = doc["jobs"].values()
    return text, doc, job["steps"]


def at(steps: list[dict], found) -> int:
    (position,) = [n for n, step in enumerate(steps) if found(step)]
    return position


def words(step: dict) -> str:
    return "\n".join([str(step.get("name", "")), str(step.get("uses", "")), str(step.get("run", ""))])


def test_a_tag_starts_the_two_workflows_only_when_it_is_a_plain_version():
    """`v*` also matched `vtest` and `v1.2.3-rc.1`. The versioning policy is a plain X.Y.Z, every tag this repository
    has is one, and the release check refuses anything else, so the stricter filter stops no tag the owner uses."""
    for name in ("publish-core.yml", "publish-images.yml"):
        text, doc, _ = workflow(name)
        assert TAG_FILTER in text, name
        assert doc[True]["push"] == {"tags": ["v[0-9]+.[0-9]+.[0-9]+"]}, name
        assert '"v*"' not in text, name
    # The two scripts accept the same shape and nothing looser.
    for tag in ("v0.2.0", "v0.3.2", "v0.6.0", "v10.20.30"):
        assert guard.TAG.fullmatch(tag), tag
    for tag in ("vtest", "v1.2.3-rc.1", "v1.2", "v1.2.3.4"):
        assert not guard.TAG.fullmatch(tag), tag
    assert "^v[0-9]+\\.[0-9]+\\.[0-9]+$" in (SCRIPTS / "refuse-published-tag.sh").read_text(encoding="utf-8")


def test_the_engine_release_asks_before_it_builds_and_publishes_in_one_step_after_every_check():
    text, _, steps = workflow("publish-core.yml")
    guard_at = at(steps, lambda s: "refuse-published-release.py" in words(s))
    step = steps[guard_at]
    assert step["name"] == "This version is not already published (a file on a release is never replaced)"
    # On a tag and on the dry run alike, and nothing softens it.
    assert set(step) == {"name", "env", "run"}
    assert step["env"] == {
        "GH_TOKEN": "${{ secrets.GITHUB_TOKEN }}",
        "GH_REPO": "${{ github.repository }}",
        "REF_TYPE": "${{ github.ref_type }}",
        "REF_NAME": "${{ github.ref_name }}",
    }
    assert step["run"].splitlines() == [
        "set -euo pipefail",
        'if [ "$REF_TYPE" = "tag" ]; then mode=(--tag "$REF_NAME"); else mode=(--rehearse); fi',
        'python -I scripts/refuse-published-release.py --repo "$GH_REPO" "${mode[@]}"',
    ]
    version_check = at(steps, lambda s: "--ancestor-of origin/main" in words(s))
    build = at(steps, lambda s: "uv build" in words(s))
    attest = at(steps, lambda s: "actions/attest-build-provenance@" in words(s))
    provenance = at(steps, lambda s: "gh attestation verify" in words(s))
    published = at(steps, lambda s: "scripts/release-publish.py" in words(s))
    pypi = at(steps, lambda s: "uv publish" in words(s))
    assert steps[0]["name"] == "A manual run is only allowed on main", "the guard of #160 is still first"
    assert 0 < version_check < guard_at < build < attest < provenance < published < pypi
    # No upload can overwrite, and no step outside the script touches a release.
    assert "--clobber" not in text and "gh release" not in text
    for position in (attest, provenance, published):
        assert steps[position]["if"] == ON_A_TAG
    assert steps[pypi]["if"] == f"{ON_A_TAG} && vars.PYPI_ENABLED == 'true'"
    assert "continue-on-error" not in text


def test_the_image_release_asks_before_it_builds_and_tags_the_digest_last():
    text, doc, steps = workflow("publish-images.yml")
    guard_at = at(steps, lambda s: "refuse-published-tag.sh" in words(s))
    step = steps[guard_at]
    assert step == {
        "name": "This version is not already published (a published image tag is never moved)",
        "if": "vars.DOCKERHUB_ENABLED == 'true'",
        "env": {"VERSION": "${{ steps.version.outputs.version }}"},
        "run": 'bash scripts/refuse-published-tag.sh "${IMAGE}:v${VERSION%-dev}"',
    }
    assert doc["env"]["IMAGE"] == IMAGE
    version = at(steps, lambda s: s.get("id") == "version")
    first_build = min(n for n, s in enumerate(steps) if "docker/" in str(s.get("uses", "")))
    login = at(steps, lambda s: "docker/login-action@" in words(s))
    push = at(steps, lambda s: "push=true" in str((s.get("with") or {}).get("outputs", "")))
    attest = at(steps, lambda s: "actions/attest-build-provenance@" in words(s))
    tag = at(steps, lambda s: "docker buildx imagetools create --tag" in words(s))
    record = at(steps, lambda s: "## Published" in words(s))
    assert steps[0]["name"] == "A manual run is only allowed on main", "the guard of #160 is still first"
    # Asked before anything is built, with no login: the question is an anonymous read.
    assert 0 < version < guard_at < first_build < login < push < attest < tag < record
    for position in (login, push, attest, tag, record):
        assert steps[position]["if"] == PUSHING
    # The image is pushed by digest with no tag; only the tag step gives a tag, the version tag first.
    assert steps[push]["id"] == "build" and "tags" not in steps[push]["with"]
    run = steps[tag]["run"]
    assert steps[tag]["env"] == {
        "DIGEST": "${{ steps.build.outputs.digest }}",
        "VERSION": "${{ steps.version.outputs.version }}",
    }
    assert "${{" not in run and "=~ ^sha256:[0-9a-f]{64}$" in run
    version_tag = 'docker buildx imagetools create --tag "${IMAGE}:v${VERSION}" "${IMAGE}@${DIGEST}"'
    commit_tag = 'docker buildx imagetools create --tag "${IMAGE}:sha-${GITHUB_SHA}" "${IMAGE}@${DIGEST}"'
    assert run.index("exit 1") < run.index(version_tag) < run.index(commit_tag)
    assert run.count("imagetools create") == 2 and text.count("imagetools create") == 2
    # Nothing else can reach Docker Hub: every other build keeps the image on the runner.
    for n, s in enumerate(steps):
        if "docker/build-push-action@" in str(s.get("uses", "")) and n != push:
            assert s["with"]["push"] is False and s["with"]["load"] is True, s.get("name")
    assert "docker push" not in text and "docker tag" not in text


def test_the_publishing_switch_needs_a_pushed_tag_in_the_shell_too():
    """The `gate` step decides `push`; it says no unless the event is a push and the ref is a v* tag."""
    _, _, steps = workflow("publish-images.yml")
    gate = steps[at(steps, lambda s: s.get("id") == "gate")]
    first = gate["run"].splitlines()[1]
    assert first == 'if [ "${GITHUB_EVENT_NAME}" != "push" ] || [[ "${GITHUB_REF}" != refs/tags/v* ]]; then'
    assert gate["run"].index('echo "push=false"') < gate["run"].index('echo "push=true"')


def test_the_readme_says_what_to_do_before_a_release_on_a_re_run_and_after_one_that_stopped_half_way():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "**If a release stops half-way" in readme, "the scripts' messages point at this heading"
    section = readme.split("**If a release stops half-way", 1)[1].split("</details>", 1)[0]
    for needle in ("next patch version", "Re-run", "sha256", "refuse-published-release.py", "refuse-published-tag.sh"):
        assert needle in section, needle
    assert "re-run the failed job)" not in readme, "the old advice rebuilt the wheel over the one already attached"
    for script in ("refuse-published-release.py", "refuse-published-tag.sh"):
        assert (SCRIPTS / script).is_file()
