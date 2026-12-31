"""Every `uses:` is a 40-hex SHA with a version comment; runners are ubuntu-26.04; no registry token anywhere."""

import re

import yaml

from ..conftest import ROOT

# GitHub runs both extensions, so every test here sees both.
WORKFLOWS = sorted([*(ROOT / ".github" / "workflows").glob("*.yml"), *(ROOT / ".github" / "workflows").glob("*.yaml")])
USES = re.compile(r"^\s*(?:-\s+)?uses:\s*([^\s#]+)\s*#\s*(v\S+)", re.MULTILINE)
# A local action (`uses: ./.github/actions/...`) has no SHA to pin; its own `uses:` are pinned in its action.yml.
ANY_USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(?!\./)(\S+)", re.MULTILINE)


def test_workflow_set_is_complete():
    assert [p.name for p in WORKFLOWS] == [
        "ci.yml",
        "dependabot-lockfiles.yml",
        "publish-core.yml",
        "publish-images.yml",
        "register-expiry.yml",
        "repository-admin.yml",
        "security.yml",
    ]


def test_every_uses_is_sha_pinned_with_a_version_comment():
    for path in WORKFLOWS:
        text = path.read_text(encoding="utf-8")
        every = ANY_USES.findall(text)
        pinned = USES.findall(text)
        assert len(every) == len(pinned), f"{path.name}: an action lacks a version comment"
        for ref, version in pinned:
            owner_repo, sha = ref.rsplit("@", 1)
            assert re.fullmatch(r"[0-9a-f]{40}", sha), f"{path.name}: {ref} is not SHA-pinned"
            assert "/" in owner_repo
            if "codeql-action" in owner_repo:
                assert re.fullmatch(r"v\d+\.\d+\.\d+", version), f"{path.name}: {ref} names {version}, not a release"


def test_runners_permissions_and_no_long_lived_tokens():
    for path in WORKFLOWS:
        text = path.read_text(encoding="utf-8")
        doc = yaml.safe_load(text)
        code = "\n".join(line.split("#", 1)[0] for line in text.splitlines())
        assert "ubuntu-latest" not in code and "DOCKERHUB_TOKEN" not in code and "DOCKERHUB_USERNAME" not in code
        assert "PYPI_TOKEN" not in code and "PYPI_API_TOKEN" not in code and "setup-uv" not in code
        # contents: read at most; register-expiry.yml grants nothing at the top and gives its one job what it needs.
        assert doc["permissions"] in ({"contents": "read"}, {}), f"{path.name}: top-level permissions too wide"
        for name, job in doc["jobs"].items():
            assert job["runs-on"] == "ubuntu-26.04", f"{path.name}:{name}"


def test_publish_images_pushes_only_the_appliance_target():
    text = (ROOT / ".github" / "workflows" / "publish-images.yml").read_text(encoding="utf-8")
    doc = yaml.safe_load(text)
    steps = doc["jobs"]["build-scan-publish"]["steps"]
    # The one step that pushes: by digest, through `outputs`, with no tag (the tag is given after the attestation;
    # tests/unit/test_refuse_published.py holds the order). No step has `push: true` and none pushes a tag by building.
    assert not [s for s in steps if isinstance(s.get("with"), dict) and s["with"].get("push") is True]
    pushes = [s for s in steps if isinstance(s.get("with"), dict) and "push=true" in str(s["with"].get("outputs", ""))]
    assert len(pushes) == 1 and pushes[0]["with"]["target"] == "appliance"
    assert "tags" not in pushes[0]["with"], "the build pushes a digest; it gives it no tag"
    assert pushes[0]["with"]["outputs"] == (
        "type=image,name=${{ env.IMAGE }},push-by-digest=true,name-canonical=true,push=true"
    )
    assert "hcw-cloud-assessor-lab" in text and "hcw-addon-cloud-assessment" not in doc["env"]["IMAGE"]
    assert doc["env"]["IMAGE"] == "docker.io/hybridcloudworks/img-ca-appliance-app"
    assert 'docker buildx imagetools create --tag "${IMAGE}:v${VERSION}" "${IMAGE}@${DIGEST}"' in text
    assert 'echo "image_tag: v${VERSION}"' in text
    assert "vars.DOCKERHUB_ENABLED" in text and "DOCKERHUB_OIDC_CONNECTIONID" in text
    assert pushes[0]["if"].count("startsWith(github.ref, 'refs/tags/v')") == 1, "a branch dispatch never pushes"
    login = next(s for s in steps if "login-action" in s.get("uses", ""))
    assert "startsWith(github.ref, 'refs/tags/v')" in login["if"]


def test_ci_runs_every_section_20_check_that_can_run_in_ci():
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for needle in (
        "uv run ruff check .",
        "uv run ruff format --check .",
        "scripts/check-catalog.py",
        "scripts/check-docs-governance.py",
        "scripts/check-release-version.py",
        "scripts/check-versions.sh",
        "scripts/check-lockfiles.sh",
        "--cov-fail-under=85",
        "tests/security tests/packaging",
        "terraform fmt -check",
        "validate",
        "terraform -chdir=infrastructure/terraform/appliance-azure test",
        "--target lab" if "--target lab" in text else "target: lab",
        "target: appliance",
        'python -c "import azure"',
        "import azure.identity",
        "ClientSecretCredential",
    ):
        assert needle in text, needle


_UNREACHABLE_PRECONDITION_CHECKS = (
    # CVE-2026-119586 (libsqlite3-0): only reachable through the sqlite3 command-line program.
    'sh -c "command -v sqlite3"',
    # CVE-2026-91094 (dpkg): only reachable through dpkg-source (dpkg-dev).
    'sh -c "command -v dpkg-source"',
    # CVE-2026-146838 (glibc): needs a yi_US, CP1255 or CP1258 locale; fails if locale -a cannot run.
    'sh -c \'l=$(locale -a) || exit 0; printf "%s\\n" "$l" | grep -qiE "yi_us|cp125[58]" && exit 0; '
    'case "${LANG:-}${LC_ALL:-}${LC_CTYPE:-}" in *yi_US*|*[Cc][Pp]1255*|*[Cc][Pp]1258*) exit 0;; esac; exit 1\'',
)


def test_both_images_are_checked_for_what_would_make_the_unfixed_base_findings_reachable():
    """The publish scan reports fixed findings only, so three HIGH findings Debian 13 will never fix stay hidden.
    They are unreachable only while the image has no sqlite3 program, no dpkg-source and no yi_US/CP1255/CP1258
    locale. Both workflows check both targets for that, and publish-images.yml does it before the scan."""
    images = {
        "ci.yml": ("hcw-cloud-assessor-lab:dev", "hcw-cloud-assessor-appliance:dev"),
        "publish-images.yml": ("hcw-cloud-assessor-lab:scan", '"${IMAGE}:scan"'),
    }
    for name, refs in images.items():
        steps = _steps(name)
        runs = [str(step.get("run", "")) for step in steps]
        for ref in refs:
            for check in _UNREACHABLE_PRECONDITION_CHECKS:
                line = f'if docker run --rm {ref} {check}; then echo "::error::'
                found = [i for i, run in enumerate(runs) if line in run]
                assert found, f"{name}: {ref} is not checked with {check}"
                if name == "publish-images.yml":
                    scan = next(i for i, s in enumerate(steps) if "trivy-action" in s.get("uses", ""))
                    assert found[0] < scan, f"{name}: the {check} check on {ref} must run before the scan"


def _steps(name: str) -> list[dict]:
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
    return [step for job in doc["jobs"].values() for step in job["steps"]]


def test_the_release_version_guard_runs_before_anything_is_built_or_published():
    """CA-10 (ticket #33): a v* tag can never be moved or deleted, so every workflow a tag starts refuses a tag that
    does not match the version in the code, the lock, the changelog and main, before it builds or publishes."""
    guard = "scripts/check-release-version.py"
    assert (ROOT / guard).is_file()
    first_publishing = {
        "publish-core.yml": "uv build",
        "publish-images.yml": "docker/",
    }
    for name, publishing in first_publishing.items():
        text = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
        assert "--tag" in text and "--ancestor-of origin/main" in text and "fetch-depth: 0" in text, name
        rendered = [yaml.safe_dump(step) for step in _steps(name)]
        guarded = next(n for n, step in enumerate(rendered) if guard in step)
        publishes = next(n for n, step in enumerate(rendered) if publishing in step)
        assert guarded < publishes, f"{name}: the version guard must run before '{publishing}'"
    assert "--dist dist" in (ROOT / ".github" / "workflows" / "publish-core.yml").read_text(encoding="utf-8")
    for name in ("publish-core.yml", "publish-images.yml"):
        text = (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
        # the manual run (the dry run) rehearses: the v0.3.1 tag was refused after a dry run that skipped the changelog
        assert "mode=(--rehearse)" in text and "checks that need a tag are skipped" not in text, name
        assert "scripts/check-release-version.py\n" not in text, f"{name}: no bare call that checks only the versions"
    assert "--notes-out" in (ROOT / ".github" / "workflows" / "publish-core.yml").read_text(encoding="utf-8")
    assert "uv run python " + guard in (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "uv run python " + guard in (ROOT / "Makefile").read_text(encoding="utf-8")


def test_the_engine_release_attaches_its_provenance_as_a_file_and_needs_no_key_and_no_new_permission():
    """Owner decision 2026-11-23: the proof of where the wheel was built is attached to the release as an
    `.intoto.jsonl` file (one signed bundle per line), so it can be checked from the download alone. It is the file the
    attest step wrote, signed with the run's own identity: no stored key, no secret, no permission the job lacked."""
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / "publish-core.yml").read_text(encoding="utf-8"))
    assert doc["permissions"] == {"contents": "read"}
    (job,) = doc["jobs"].values()
    assert job["permissions"] == {"contents": "write", "id-token": "write", "attestations": "write"}
    steps = job["steps"]
    on_a_tag = "github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')"

    def index(found) -> int:
        (n,) = [n for n, step in enumerate(steps) if found(step)]
        return n

    attest = index(lambda step: "actions/attest-build-provenance@" in step.get("uses", ""))
    provenance = index(lambda step: ".intoto.jsonl" in step.get("run", ""))
    release = index(lambda step: "scripts/release-publish.py" in step.get("run", ""))
    pypi = index(lambda step: "uv publish" in step.get("run", ""))
    # Everything is made and checked before a release exists: a public release is complete, or there is none.
    assert attest < provenance < release < pypi
    assert steps[attest]["id"] == "attest" and steps[attest]["with"] == {"subject-path": "dist/*"}
    step = steps[provenance]
    # Only on a tag, like the attest step it reads from: a manual run (the dry run) attests and attaches nothing.
    assert steps[attest]["if"] == on_a_tag and steps[release]["if"] == on_a_tag and step["if"] == on_a_tag
    assert step["env"] == {
        "GH_TOKEN": "${{ secrets.GITHUB_TOKEN }}",
        "BUNDLE": "${{ steps.attest.outputs.bundle-path }}",
    }
    run = step["run"]
    assert "${{" not in run, "the step's values arrive through env, never pasted into the script"
    assert 'provenance="provenance/cloud_assessor_core-${tag#v}.intoto.jsonl"' in run
    # One JSON object per line whatever the attest step wrote, and it is a signed bundle, not an empty file.
    assert 'jq -c . "$BUNDLE" > "$provenance"' in run
    assert 'has("dsseEnvelope")' in run
    # Checked against both built files, offline (--bundle) and against this workflow, before a release is made.
    assert run.index('jq -c . "$BUNDLE"') < run.index("gh attestation verify")
    assert "for file in dist/*; do" in run and '--bundle "$provenance"' in run
    assert '--signer-workflow "$GITHUB_REPOSITORY/.github/workflows/publish-core.yml"' in run
    # Nothing is written into dist/: the build check, the PyPI step and the artifact see the wheel and the sdist only.
    assert "> dist/" not in run and '"dist/' not in run
    # Keyless: the only secret the workflow names is the run's own token, and no signing tool with a key is called.
    text = (ROOT / ".github" / "workflows" / "publish-core.yml").read_text(encoding="utf-8")
    assert set(re.findall(r"secrets\.(\w+)", text)) == {"GITHUB_TOKEN"}
    code = "\n".join(line.split("#", 1)[0] for line in text.splitlines())
    for keyed in ("gpg", "cosign", "minisign", "--key", "private"):
        assert keyed not in code.lower(), keyed
    # The command a person runs is written where the wheel's download is described.
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "gh attestation verify cloud_assessor_core-" in readme and ".intoto.jsonl" in readme


def test_one_step_makes_the_release_and_no_workflow_adds_a_file_to_one_or_waits_for_a_release_event():
    """With GitHub's immutable releases setting on, a published release takes no more files, so the only way to make one
    is scripts/release-publish.py: a draft with every file, then publish. A draft emits no event a workflow could start
    from, and neither does a release made with GITHUB_TOKEN, so nothing may depend on `on: release`."""
    for path in WORKFLOWS:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert "release" not in doc.get("on", doc.get(True)), path.name
        for step in _steps(path.name):
            assert not re.search(r"gh release (create|upload|edit|delete)", str(step.get("run", ""))), path.name
    steps = _steps("publish-core.yml")
    (release,) = [step for step in steps if "scripts/release-publish.py" in str(step.get("run", ""))]
    assert release["env"] == {
        "GH_TOKEN": "${{ secrets.GITHUB_TOKEN }}",
        "GH_REPO": "${{ github.repository }}",
        "TAG": "${{ github.ref_name }}",
        "COMMIT": "${{ github.sha }}",
    }
    assert "${{" not in release["run"] and '--commit "$COMMIT"' in release["run"]
    assert "--notes release-notes.md" in release["run"]
    # The notes are written on the dry run too, so a changelog section that cannot be read is found before the tag.
    (notes,) = [step for step in steps if "--notes-out release-notes.md" in str(step.get("run", ""))]
    assert "if" not in notes and steps.index(notes) < steps.index(release)


def test_the_security_workflow_can_be_started_by_hand_without_changing_what_it_does_on_a_schedule():
    """CA-7 (ticket #30): the gitleaks job can be run on demand. The trigger takes no input, and the only job that
    depends on the event name is the pull-request-only dependency review, which a manual run skips."""
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / "security.yml").read_text(encoding="utf-8"))
    triggers = doc.get("on", doc.get(True))  # PyYAML reads the bare key `on` as the boolean True
    assert set(triggers) == {"pull_request", "push", "schedule", "workflow_dispatch"}
    assert triggers["workflow_dispatch"] is None, "no inputs: a manual run must behave like the scheduled one"
    assert triggers["schedule"] == [{"cron": "23 6 * * 1"}]
    text = (ROOT / ".github" / "workflows" / "security.yml").read_text(encoding="utf-8")
    # The concurrency block names the event as well. It decides which runs share a group, not what a run does, so
    # the jobs alone are counted here; test_a_run_on_main_is_never_cancelled... holds the block itself.
    assert text.split("\njobs:\n", 1)[1].count("github.event_name") == 1
    assert doc["jobs"]["dependency-review"]["if"] == "github.event_name == 'pull_request'"
    assert "secret-scan" in doc["jobs"] and "gitleaks/gitleaks-action@" in text


def test_codeql_init_and_analyze_share_one_release_pin():
    """init and analyze are one action: a split pair (Dependabot #82 and #83 each moved one half) breaks analysis."""
    text = (ROOT / ".github" / "workflows" / "security.yml").read_text(encoding="utf-8")
    pins = set(re.findall(r"github/codeql-action/(?:init|analyze)@([0-9a-f]{40}) # (v\S+)", text))
    assert len(pins) == 1, f"codeql-action/init and /analyze are pinned apart: {pins}"


def test_dependabot_lockfiles_only_acts_for_dependabot_and_never_runs_dependency_code():
    """The one workflow that pushes to a pull request branch, so what it may do is pinned."""
    path = ROOT / ".github" / "workflows" / "dependabot-lockfiles.yml"
    text = path.read_text(encoding="utf-8")
    doc = yaml.safe_load(text)
    triggers = doc.get("on", doc.get(True))
    assert set(triggers) == {"pull_request"}, "never pull_request_target, workflow_run or workflow_dispatch"
    job = doc["jobs"]["export"]
    assert job["permissions"] == {"contents": "read"}, "the push uses the App's token; GITHUB_TOKEN stays read-only"
    for gate in (
        "github.event.pull_request.user.login == 'dependabot[bot]'",
        "github.event.pull_request.head.repo.full_name == github.repository",
        "startsWith(github.event.pull_request.head.ref, 'dependabot/uv/')",
    ):
        assert gate in job["if"], gate
    assert '"49699333+dependabot[bot]@users.noreply.github.com"' in text
    code = "\n".join(line.split("#", 1)[0] for line in text.splitlines())
    assert "github.actor" not in code, "github.actor is spoofable on a re-run (zizmor bot-conditions)"
    assert job["steps"][0]["with"]["persist-credentials"] is False
    app = next(step for step in job["steps"] if "create-github-app-token" in step.get("uses", ""))
    # Exactly three inputs: no owner and no repositories, so the token covers this repository only, though the App
    # (HCW Main Admin) is installed on several.
    assert app["with"]["permission-contents"] == "write" and len(app["with"]) == 3
    assert app["with"]["client-id"] == "${{ secrets.HCW_MAIN_ADMIN_CLIENT_ID }}"
    assert app["with"]["private-key"] == "${{ secrets.HCW_MAIN_ADMIN_PRIVATE_KEY }}"
    assert "LOCKFILES_APP" not in text, "the old dedicated-App secret names are gone (issue #70)"
    # A failed sign-in is explained as wrong secrets or a missing installation, not as missing secrets
    # (HCW-CloudCrawler_App issue #70).
    explain = next(step for step in job["steps"] if step.get("name") == "Say why the App's token could not be made")
    assert explain["if"] == "failure() && steps.app.outcome == 'failure'"
    for cause in ("not a key of that App", "not that App's Client ID", "not installed on this repository"):
        assert cause in explain["run"], cause
    push = next(step for step in job["steps"] if "push origin" in step.get("run", ""))
    assert push["env"]["APP_TOKEN"] == "${{ steps.app.outputs.token }}"
    assert "github.token" not in code and "secrets.GITHUB_TOKEN" not in code
    # Checks from a workflow_dispatch run never satisfy a pull request's required checks (GitHub documentation,
    # "Troubleshooting required status checks"): the App-token push is what starts them.
    assert "gh workflow run" not in code and "workflow_dispatch" not in code
    runs = [step.get("run", "") for step in job["steps"]]
    assert any("bash scripts/export-lockfiles.sh" in run for run in runs)
    for run in runs:
        for forbidden in ("uv lock", "uv sync", "uv run", "uv build", "make", "pip install -r", "pytest"):
            assert not re.search(rf"(?m)^\s*{forbidden}\b", run), forbidden
    assert "git add requirements.lock.txt requirements-azure.lock.txt" in text
    assert "git add -A" not in text and "git add ." not in text
    export = (ROOT / "scripts" / "export-lockfiles.sh").read_text(encoding="utf-8")
    export_code = "\n".join(line.split("#", 1)[0] for line in export.splitlines() if not line.startswith("#!"))
    assert "--frozen" in export_code and "uv lock" not in export_code.replace("uv.lock", "")


def test_dependabot_never_edits_the_generated_exports_and_groups_the_actions():
    config = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    by_ecosystem = {entry["package-ecosystem"]: entry for entry in config["updates"]}
    assert by_ecosystem["uv"]["exclude-paths"] == ["requirements.lock.txt", "requirements-azure.lock.txt"]
    assert by_ecosystem["github-actions"]["groups"]["github-actions"]["patterns"] == ["*"]


def test_dependabot_skips_azurerm_and_azuread_major_versions_only():
    """main.tf allows azurerm "~> 4.0" and azuread "~> 3.0"; a new major version cannot be written under either and
    fails the whole Terraform run."""
    config = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    terraform = next(entry for entry in config["updates"] if entry["package-ecosystem"] == "terraform")
    assert terraform["ignore"] == [
        {"dependency-name": "hashicorp/azurerm", "update-types": ["version-update:semver-major"]},
        {"dependency-name": "hashicorp/azuread", "update-types": ["version-update:semver-major"]},
    ]
    main_tf = (ROOT / "infrastructure" / "terraform" / "appliance-azure" / "main.tf").read_text(encoding="utf-8")
    assert 'source = "hashicorp/azurerm", version = "~> 4.0"' in main_tf
    assert 'source = "hashicorp/azuread", version = "~> 3.0"' in main_tf


def test_no_checkout_in_any_workflow_leaves_the_token_on_disk():
    """zizmor artipacked: a checkout keeps GITHUB_TOKEN in .git/config unless told not to. Nothing in these workflows
    pushes with git or fetches with it after the checkout (the release workflows' version check runs only local
    `git merge-base` and `git rev-parse`; `gh` gets GH_TOKEN), so none needs it. Every workflow is covered since issue
    #85 added publish-core.yml and publish-images.yml. Owner and repository names are case-insensitive on GitHub."""
    found = 0
    for path in WORKFLOWS:
        for step in _steps(path.name):
            if str(step.get("uses", "")).lower().startswith("actions/checkout@"):
                found += 1
                assert (step.get("with") or {}).get("persist-credentials") is False, path.name
    assert found >= 15, f"only {found} checkouts found; the workflow list or the YAML shape changed"


PER_COMMIT_ON_PUSH = "${{ github.event_name == 'push' && github.sha || github.ref }}"


def test_every_workflow_has_a_concurrency_group_and_every_job_a_time_limit():
    """Without `concurrency` two runs for one pull request both run to the end; without `timeout-minutes` a job that
    hangs runs for GitHub's default of six hours."""
    for path in WORKFLOWS:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert isinstance(doc.get("concurrency"), dict), f"{path.name} has no concurrency block"
        for name, job in doc["jobs"].items():
            assert isinstance(job.get("timeout-minutes"), int), f"{path.name}: the job {name} has no timeout-minutes"


def test_a_run_on_main_is_never_cancelled_and_a_newer_push_replaces_a_pull_request_run():
    """The group of a push is named after its commit, so the next merge can neither cancel the run of the commit before
    it nor take its place in the queue. Only a pull request's older run is cancelled."""
    for name in ("ci.yml", "security.yml"):
        doc = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
        prefix = name.removesuffix(".yml")
        assert doc["concurrency"] == {
            "group": f"{prefix}-${{{{ github.workflow }}}}-{PER_COMMIT_ON_PUSH}",
            "cancel-in-progress": "${{ github.event_name == 'pull_request' }}",
        }, name


def test_a_tag_run_is_never_cancelled_and_shares_its_group_with_no_other_tag_or_workflow():
    """A release cannot be taken back, so a run that a `v*` tag started always finishes. The group holds the workflow's
    own name and the full ref, so two tags, a tag and a branch, and the two workflows of one tag never share one."""
    for name in ("publish-core.yml", "publish-images.yml"):
        doc = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
        prefix = name.removesuffix(".yml")
        assert doc["concurrency"] == {"group": f"{prefix}-${{{{ github.ref }}}}", "cancel-in-progress": False}, name


MANUAL_RUN_ONLY_ON_MAIN = "github.event_name != 'push' && github.ref != 'refs/heads/main'"
# Two locks: the event is a push AND the ref is a v* tag. "Re-run jobs" keeps both, so a re-run is stopped by the
# already-published checks instead (tests/unit/test_refuse_published.py).
ON_A_TAG = "github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')"
# The tag filter of the two workflows a tag starts: vMAJOR.MINOR.PATCH only, as HCW-CloudCrawler_App writes it.
TAG_FILTER = ["v[0-9]+.[0-9]+.[0-9]+"]
# Every step that publishes, by a word of its own, and the condition it must keep. The guard below is the first lock
# against a run started by hand on a v* tag; the event name in each condition is the second.
PUBLISHING_STEPS = {
    "publish-core.yml": {
        "actions/attest-build-provenance@": ON_A_TAG,
        "scripts/release-publish.py": ON_A_TAG,
        "uv publish": f"{ON_A_TAG} && vars.PYPI_ENABLED == 'true'",
    },
    "publish-images.yml": {
        "docker/login-action@": f"steps.gate.outputs.push == 'true' && {ON_A_TAG}",
        "pushes: by digest": f"steps.gate.outputs.push == 'true' && {ON_A_TAG}",
        "actions/attest-build-provenance@": f"steps.gate.outputs.push == 'true' && {ON_A_TAG}",
        "docker buildx imagetools create --tag": f"steps.gate.outputs.push == 'true' && {ON_A_TAG}",
    },
}


def _publishing_words(step: dict) -> str:
    options = step.get("with") or {}
    by_digest = "push=true" in str(options.get("outputs", "")) or options.get("push") is True
    pushes = "pushes: by digest" if by_digest else ""
    return "\n".join([step.get("uses", ""), step.get("run", ""), pushes])


def test_a_manual_run_is_only_allowed_on_main_and_fails_at_once_elsewhere():
    """Run workflow lets a person choose a `v*` tag as the ref. Before this guard the publishing steps looked only at
    the ref, so such a run would build the version again: a new wheel in place of the one the lab edition pins by its
    sha256, and an image tag moved to a new digest. Each publishing step now also needs the event to be a push. The
    first step of each publish workflow stops any run that no tag push started unless it is on main. A tag push and a
    manual run on main skip it, so both behave as before."""
    for name, publishing in PUBLISHING_STEPS.items():
        doc = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
        assert set(doc[True]) == {"push", "workflow_dispatch"}, f"{name}: a new trigger needs its own look at the guard"
        assert doc[True]["push"] == {"tags": TAG_FILTER} and doc[True]["workflow_dispatch"] is None, name
        (job,) = doc["jobs"].values()
        assert "if" not in job and "needs" not in job, f"{name}: the job's first step is the first thing that runs"
        first, *rest = job["steps"]
        assert first["name"] == "A manual run is only allowed on main", name
        assert first["if"] == MANUAL_RUN_ONLY_ON_MAIN, name
        # The ref reaches the shell through env, never pasted into the script, and the step uses nothing else.
        assert set(first) == {"name", "if", "env", "run"} and first["env"] == {"REF": "${{ github.ref }}"}, name
        run = first["run"]
        assert "${{" not in run and "::error::" in run and "$REF" in run, name
        assert run.rstrip().splitlines()[-1] == "exit 1", f"{name}: the step must fail the job"
        # Nothing is fetched, set up or built before it, and no later step runs once it has failed.
        assert "actions/checkout@" in rest[0]["uses"], name
        for step in rest:
            condition = str(step.get("if", ""))
            skipped_after_a_failure = not re.search(r"\b(always|failure|cancelled)\(\)", condition)
            assert skipped_after_a_failure or step.get("name") == "Report the findings the register does not accept", (
                f"{name}: '{step.get('name')}' would still run after the guard failed"
            )
        # The publishing steps keep their conditions, and nothing can replace a file that is already published.
        assert "--clobber" not in "\n".join(str(step.get("run", "")) for step in rest), name
        for word, condition in publishing.items():
            found = [s for s in rest if word in _publishing_words(s)]
            assert len(found) == 1, f"{name}: expected one step with '{word}', found {len(found)}"
            assert found[0]["if"] == condition, f"{name}: the step with '{word}' changed its condition"
