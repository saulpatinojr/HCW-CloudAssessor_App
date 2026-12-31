<p align="center">
  <img src=".github/assets/banner.svg" alt="Cloud Assessor banner in the app's own purple: the Hybrid Cloud Works logo and name, the product name and the words 'Score an Azure estate against FinOps, Well-Architected cost and Zero Trust criteria, read-only', beside three resources, each linked to a score bar. It has a light and a dark version." width="100%">
</p>

<p align="center">
  <a href="https://github.com/saulpatinojr/HCW-CloudAssessor_App/actions/workflows/ci.yml"><img alt="ci workflow status" src="https://github.com/saulpatinojr/HCW-CloudAssessor_App/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/saulpatinojr/HCW-CloudAssessor_App/actions/workflows/security.yml"><img alt="security workflow status" src="https://github.com/saulpatinojr/HCW-CloudAssessor_App/actions/workflows/security.yml/badge.svg"></a>
  <a href="https://github.com/saulpatinojr/HCW-CloudAssessor_App/releases"><img alt="latest release" src="https://img.shields.io/github/v/release/saulpatinojr/HCW-CloudAssessor_App?label=release&include_prereleases"></a>
  <a href="pyproject.toml"><img alt="Python 3.15" src="https://img.shields.io/badge/python-3.15-3776AB?logo=python&logoColor=white"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-blue"></a>
  <img alt="status: not production" src="https://img.shields.io/badge/status-not%20production-F59E0B">
  <a href="https://github.com/saulpatinojr/HCW-CloudAssessor_AddOn"><img alt="lab edition repository" src="https://img.shields.io/badge/lab%20edition-HCW--CloudAssessor__AddOn-733F83?logo=github"></a>
</p>

I'm an Azure architect, and I kept reviewing container estates by hand: AKS clusters, Container Apps and registries,
one setting at a time, against the Well-Architected cost pillar, the FinOps Framework and Zero Trust. So I wrote those
checks down as data and built an engine that runs them, shows the evidence for every finding and says plainly what it
could not see.

**Cloud Assessor** reads an Azure scope you allow (a subscription or a resource group) through Azure Resource Graph,
under a user-assigned managed identity with read-only roles, and scores it against 25 paraphrased, attributed criteria.
This repository is the upstream product: the `cloud-assessor-core` engine and its criteria catalog, and the
**appliance edition** that runs in the client's own subscription. A free **lab edition** that needs no Azure access at
all lives in [HCW-CloudAssessor_AddOn](https://github.com/saulpatinojr/HCW-CloudAssessor_AddOn): it takes a Resource
Graph export instead, and you can try it at
[hybridcloudworks.com/tools/cloud-assessment](https://hybridcloudworks.com/tools/cloud-assessment).

> [!IMPORTANT]
> **Not production.** Results are classified "client confidential" (owner decision R-006, 2026-12-18), and the results
> routes stay closed behind the `CA_PUBLIC_RESULTS` release gate: they answer `403 results_not_public` until that
> setting is `true`, which is a separate owner step that has not been taken. Every criterion's reference link stays
> marked `[VERIFY]` until the owner confirms it. Decisions waiting on a person are in [REVIEW.md](REVIEW.md); queued
> work is in [TODO.md](TODO.md).

**Contents:** [What it assesses](#what-it-assesses) · [How it works](#how-it-works) · [Scoring](#scoring) ·
[Engine, appliance and lab edition](#engine-appliance-and-lab-edition) · [Permissions](#permissions) ·
[Quick start](#quick-start) · [Documentation](#documentation) · [Reference](#reference)

## What it assesses

The catalog is container-focused: most criteria read AKS clusters, Container Apps and their environments, and container
registries, and a few read the estate as a whole (tag coverage, budgets, alerting, role assignments).

| Framework | Criteria | Pillars (weight) | Examples |
|---|---:|---|---|
| FinOps Framework | 7 | Allocation (3), Budgeting (2), Workload optimization (2), Rate optimization (1), Anomaly management (1) | cost-allocation tags on container resources; estate tag coverage at or above 80 percent; budgets exist for the scope |
| Well-Architected cost optimization | 7 | Scaling (3), Monitoring (2), Waste (2), Data (1) | AKS node pools use the cluster autoscaler; container apps have a maximum replica count; no unattached managed disks or idle public IPs |
| Zero Trust | 11 | Network (3), Identity (3), Visibility (1) | AKS API server not reachable from the internet; local accounts disabled; registry admin user disabled; vaults and storage close public network access |

Each criterion is a paraphrase with its source credited (`text` is the one field to replace, owner decision R-005), a
Microsoft Learn link, a retrieval date and a remediation. The criteria themselves are in
[`packages/cloud-assessor-core/catalog/criteria.json`](packages/cloud-assessor-core/catalog/criteria.json), and the
full list is published as the
[criteria catalog page](https://docs.hybridcloudworks.com/addons/cloud-assessor/criteria-catalog/).

## How it works

1. **Read.** On a timer (`CA_REFRESH_MINUTES`, default 60), the appliance runs one paged Resource Graph query over the
   scopes in `CA_SCOPES` and nothing else: every returned resource id is checked against that allow-list. With
   `CA_COST_ENABLED` (on by default) it also reads actual cost, budgets and anomaly alerts from Cost Management.
2. **Normalise.** Rows become one typed `Resource` model, the same one the lab edition builds from an uploaded export.
3. **Evaluate.** Each criterion runs typed checks (`tag-present`, `property-equals`, `property-exists`, `sku-in`,
   `count-threshold`, `cross-resource`, `cost-evidence`). A check whose data is missing answers `unknown` with a reason
   instead of guessing.
4. **Score and report.** Scorecards per framework and pillar, a findings table with the evidence, and a bundle of
   `report.md`, `report.json`, `findings.csv` and `NOT-AN-AUDIT.md`.

The snapshot lives in memory and is swapped whole after each refresh; a failed read keeps the previous one and logs a
code, never content. The appliance has no upload route (`POST /api/assessments` answers `405 edition_readonly`), and
its logs carry counts and flags only.

## Scoring

| Severity | Weight |
|---|---:|
| critical | 4 |
| high | 3 |
| medium | 2 |
| low | 1 |

- A pillar's **score** is the severity-weighted share of observed checks that passed, from 0 to 100.
- A pillar's **coverage** is observed checks divided by observed plus unknown. **Unknown lowers coverage, never
  score**: what the engine could not see is reported as a gap, not counted as a failure or a pass.
- A framework's total is the pillar scores averaged by the pillar weights in
  [`scoring.json`](packages/cloud-assessor-core/catalog/scoring.json). The engine accepts per-request weight overrides
  and clamps each one to the range 0 to 10.

## Engine, appliance and lab edition

```mermaid
flowchart LR
  subgraph App["HCW-CloudAssessor_App (this repository)"]
    Engine["cloud-assessor-core<br/>engine + criteria catalog"]
    Appliance["Appliance edition<br/>Container App in the client's subscription"]
    Engine --> Appliance
  end
  Azure[("Client's Azure scope<br/>Resource Graph + Cost Management")]
  Appliance -- "read-only, managed identity" --> Azure
  Engine -- "wheel on every v* release" --> Lab
  subgraph AddOn["HCW-CloudAssessor_AddOn"]
    Lab["Lab edition<br/>upload only, no cloud connectivity"]
  end
  Upload["Visitor's Resource Graph export"] --> Lab
  Lab --> Site["hybridcloudworks.com<br/>/tools/cloud-assessment"]
```

The engine is pure Python over pydantic: no web framework, no cloud SDK, no network. Every `v*` tag publishes it as a
wheel (`cloud_assessor_core-X.Y.Z-py3-none-any.whl`) with a signed build provenance, and the lab edition pins that
wheel by URL and sha256. Its `core-update` workflow tests each new release and opens the adoption pull request. Engine
changes are made here, released, and adopted downstream; never the reverse. What reaches the lab edition is logged in
its [`UPSTREAM.md`](https://github.com/saulpatinojr/HCW-CloudAssessor_AddOn/blob/main/UPSTREAM.md).

| | Appliance (this repository) | Lab edition |
|---|---|---|
| Input | Live Resource Graph and Cost Management reads | An uploaded Resource Graph export (JSON or CSV) |
| Identity | User-assigned managed identity (`az login` locally) | None: it cannot construct an Azure credential |
| Results | In memory, refreshed on a timer, behind `CA_PUBLIC_RESULTS` and optional Entra ID sign-in | In memory, owner token only, expire after two hours |
| Cost criteria | Answered from Cost Management | `unknown`: an export carries no spend or budgets |
| Image | `docker.io/hybridcloudworks/img-ca-appliance-app` (by digest) | `docker.io/hybridcloudworks/img-ca-lab-addon` (by digest) |

## Permissions

The Terraform in [`infrastructure/terraform/appliance-azure`](infrastructure/terraform/appliance-azure) assigns two
built-in roles to the appliance's user-assigned managed identity, on each scope in `scope_ids` and nowhere else:

| Role | Why |
|---|---|
| [Reader](https://learn.microsoft.com/azure/role-based-access-control/built-in-roles#reader) | Resource Graph inventory of the allowed scope |
| [Cost Management Reader](https://learn.microsoft.com/azure/role-based-access-control/built-in-roles/management-and-governance#cost-management-reader) | Actual cost, budgets and anomaly alerts; Reader does not include cost data |

What it never has: write access, a client secret or a stored user token. `AZURE_CLIENT_SECRET`,
`AZURE_CLIENT_CERTIFICATE_PATH`, `AZURE_USERNAME`, `AZURE_PASSWORD` and `AZURE_TENANT_ID` make the appliance refuse to
start. The full list of what is read, and why, is the
[Azure access requirements](https://docs.hybridcloudworks.com/apps/cloud-assessor/azure-access-requirements/) page.

## Quick start

You need Python 3.15.2 or a later 3.15 release and [`uv`](https://docs.astral.sh/uv/) 0.13.6 or newer (CI uses
0.13.8). The `make` targets are bash; each one is a plain `uv` command you can also run from PowerShell (see the
[`Makefile`](Makefile)).

```bash
make setup           # pin Python 3.15 and install the workspace with the azure extra
make lint            # ruff, catalog schema, docs governance, release version, lockfiles
make test            # the whole suite with coverage
make test-security   # the edition boundary, no-secrets and packaging tests
```

Run the appliance on your machine against your own `az login` session (PowerShell; the scope is worked out from your
current subscription, never typed):

```powershell
$env:CA_SCOPES = "/subscriptions/" + (az account show -o json | ConvertFrom-Json).id; $env:PORT = "8080"; uv run --extra azure python -m cloud_assessor_appliance
```

Then, in a second window, `Invoke-RestMethod http://127.0.0.1:8080/api/health | Select-Object edition, azureConnectivity, scope`
prints `appliance`, `managed-identity` and the scope count. A `503 no_snapshot` from `/api/assessments/current` during
the first minute is the first refresh still running, not a failure; a `403 results_not_public` after it is the release
gate doing its job.

<details>
<summary><strong>Terraform and image-boundary checks</strong></summary>

Terraform (PowerShell; `validate` needs no variables; `plan` reads your current subscription; never `apply` from a session). `terraform test` runs the plan-only guard tests with mock providers and needs no login:

```powershell
terraform -chdir=infrastructure/terraform/appliance-azure init -backend=false; terraform -chdir=infrastructure/terraform/appliance-azure validate; terraform -chdir=infrastructure/terraform/appliance-azure test
```

```powershell
$sub = az account show --query id -o tsv; $env:TF_VAR_environment = 'dev'; $env:TF_VAR_scope_ids = '["/subscriptions/' + $sub + '"]'; $env:TF_VAR_budget_start_date = (Get-Date).ToUniversalTime().ToString('yyyy-MM-01') + 'T00:00:00Z'; $env:TF_VAR_image_ref = 'docker.io/hybridcloudworks/img-ca-appliance-app@sha256:0000000000000000000000000000000000000000000000000000000000000000'; $env:TF_VAR_alert_emails = '["' + (az account show --query user.name -o tsv) + '"]'; $env:TF_VAR_auth_enabled = 'true'; terraform -chdir=infrastructure/terraform/appliance-azure plan
```

`plan` needs `auth_enabled = true` (or `external_enabled = false`): an internet-reachable appliance without sign-in is refused by the plan itself. See [Sign-in](#sign-in-microsoft-entra-id) below.

Image boundary, both targets (bash; needs a Docker daemon):

```bash
docker build -f infrastructure/docker/Dockerfile --target lab -t hcw-cloud-assessor-lab:dev . && docker build -f infrastructure/docker/Dockerfile --target appliance -t hcw-cloud-assessor-appliance:dev .
docker run --rm hcw-cloud-assessor-lab:dev; echo "lab boundary-proof CMD exit code (expected 0): $?"
docker run --rm hcw-cloud-assessor-lab:dev python -c "import azure"; echo "lab import exit code (expected non-zero): $?"
docker run --rm hcw-cloud-assessor-appliance:dev python -c "import azure.identity"; echo "appliance import exit code (expected 0): $?"
```

</details>

## Documentation

Long-form documentation is on the HCW documentation site, not in this repository:

| Page | What it covers |
|---|---|
| [Cloud Assessor App](https://docs.hybridcloudworks.com/apps/cloud-assessor/) | Overview of the App section |
| [Assessment scope](https://docs.hybridcloudworks.com/apps/cloud-assessor/assessment-scope/) | What is assessed and what is out of scope |
| [Architecture overview](https://docs.hybridcloudworks.com/apps/cloud-assessor/architecture-overview/) | Engine, appliance, collectors and the refresh cycle |
| [Azure access requirements](https://docs.hybridcloudworks.com/apps/cloud-assessor/azure-access-requirements/) | Roles, scopes and the identity model |
| [Data handling](https://docs.hybridcloudworks.com/apps/cloud-assessor/data-handling/) | What is held, for how long, and how it is classified |
| [Development guide](https://docs.hybridcloudworks.com/apps/cloud-assessor/development-guide/) | Working on the engine and the appliance |
| [Decision log](https://docs.hybridcloudworks.com/apps/cloud-assessor/decision-log/) | The App's decision records |
| [Lab edition](https://docs.hybridcloudworks.com/addons/cloud-assessor/) | The upload-only edition on the website |

## Reference

The sections below are the operating detail: installing the engine on its own, releasing, configuration, sign-in and
its verification runbook. Each one is collapsed; open the one you need.

### Installing the engine on its own

<details>
<summary><strong>The engine wheel, and checking where it was built</strong></summary>

The appliance is deployed from `infrastructure/terraform/appliance-azure` into the client's subscription: one
Consumption Container App (`min_replicas = max_replicas = 1`), a user-assigned managed identity, `Reader` and
`Cost Management Reader` on each `scope_ids` entry, Log Analytics (30 days) and, when `alert_emails` lists at least one
address, a resource-group budget with 80 and 100 percent notifications to those addresses (Azure needs a recipient on
every budget notification, so the default empty `alert_emails` creates no budget; `terraform output budget_notifications`
states which applies; the plan is covered by `infrastructure/terraform/appliance-azure/tests/budget_notifications.tftest.hcl`). `image_ref` is the digest printed by the `publish-images` workflow; the plan never pulls a
floating tag. The plan refuses an internet-reachable appliance unless `auth_enabled = true` (Microsoft Entra ID sign-in, see Sign-in) or `external_enabled = false`. `terraform apply` is an owner step after human review.

Everything goes into one resource group that Terraform creates, named by the
[HCW naming convention](https://docs.hybridcloudworks.com/standards/naming-convention/) and carrying its seven tags:
for `environment = "dev"` in Central US, `rg-cont-ca-dev-cus` holds `id-`, `log-`, `cae-`, `ca-` and (when there is
one) `budget-ca-appliance-dev-cus-01`. `environment` has no default, because a name cannot be changed later
without re-creating the resource. Two kinds of item cannot live in a resource group: the role assignments, which sit on
the scopes being assessed, and the Entra registrations, which belong to the tenant.

**Removing it all.** `scripts/Remove-Appliance.ps1` removes everything Terraform created, those two kinds included. It
works only from Terraform's record of the deployment (`terraform.tfstate`, in the Terraform folder on the PC that
deployed), so it cannot touch anything else and cannot work without that file. In PowerShell 7, from the repository's
folder, signed in with `az login`, look first and then remove (`-VarFile` names the settings file you deployed with;
without it the tool uses `dev.tfvars` if there is one). `-List` also checks that Terraform accepts those settings:

```powershell
pwsh scripts/Remove-Appliance.ps1 -List -VarFile dev.tfvars
```

```powershell
pwsh scripts/Remove-Appliance.ps1 -VarFile dev.tfvars
```

It stops if the resource group holds something Terraform did not create, asks you to type the group's name, and says
`Done` only when Azure and Entra answer that each item is gone. Logs and registrations are deleted for good, not kept
for recovery. It does not unregister Azure services (resource providers), which cost nothing. If it is
interrupted, run it again: it kept the list and finishes it, and leaves a newer deployment for a run of its own. You need the rights you deployed with, plus Application
Administrator, Cloud Application Administrator or Global Administrator in Entra to empty the recycle bin. The Container
Apps environment took Azure 24 minutes to delete in the one real run, so allow half an hour.

The engine is installable on its own, with no cloud SDK, from the wheel attached to each release (the lab edition
pins the same file by URL and sha256, because a `git+https` pin cannot be hash-checked). Release 0.4.0 and later need
Python 3.15.2 or a later 3.15 release, 0.3.2 installs on Python 3.14.6 or newer, and 0.3.0 and earlier on Python 3.14
only (no 0.3.1 was published). The command is the same in bash and PowerShell:

```bash
python -m pip install https://github.com/saulpatinojr/HCW-CloudAssessor_App/releases/download/v0.6.0/cloud_assessor_core-0.6.0-py3-none-any.whl
```

Replace `v0.6.0` and `0.6.0` together to install another release; the list is on the
[releases page](https://github.com/saulpatinojr/HCW-CloudAssessor_App/releases).

**Checking where a wheel was built.** Every release build is attested: the workflow run signs a statement (its
provenance) that names the wheel, the sdist (the source archive beside it), their SHA256 and the workflow and commit
that built them. The signature comes from the run's own short-lived identity through
[Sigstore](https://docs.sigstore.dev/about/overview/), so there is no key to keep or leak. GitHub stores that proof
for every release so far, and the first command below reads it from there. Releases after 0.3.2 also attach it to the
release page as a third file, `cloud_assessor_core-X.Y.Z.intoto.jsonl` (one signed bundle per line), so the second
command can check a download without asking GitHub for the proof. Both need the
[GitHub CLI](https://cli.github.com/) (`gh`) and are the same in bash and PowerShell; run them in the folder that holds
the downloaded files:

```bash
gh attestation verify cloud_assessor_core-0.6.0-py3-none-any.whl --repo saulpatinojr/HCW-CloudAssessor_App
```

```bash
gh attestation verify cloud_assessor_core-X.Y.Z-py3-none-any.whl --repo saulpatinojr/HCW-CloudAssessor_App --bundle cloud_assessor_core-X.Y.Z.intoto.jsonl
```

In the second command, put the release's number in place of `X.Y.Z` in both file names (no release carries the file
yet, so there is no real number to write here). When the file is genuine the command ends without an error (exit code
0), and at a terminal it prints a line that starts `Loaded digest sha256:` and a line with `Verification succeeded!`.
Anything else, for example `Error: verifying with issuer "sigstore.dev"`, means the file is not the one that workflow
built: do not install it. The same commands work for the `.tar.gz`. GitHub explains the command in
[Verifying attestations offline](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/verify-attestations-offline).

</details>

### Releasing and versioning

<details>
<summary><strong>One version for the engine, the appliance and the image; how a release is cut</strong></summary>

**The policy (ticket [#33](https://github.com/saulpatinojr/HCW-CloudAssessor_App/issues/33); owner decision, recorded 2026-10-25).**
The engine, the appliance and the container image share **one version**, a plain `X.Y.Z` (no pre-release suffix). One
`vX.Y.Z` tag publishes all three: the engine wheel and the GitHub Release that carries it (`publish-core.yml`), and the
image (`publish-images.yml`). The tag is `v` plus that version, nothing else. The version is raised only in the pull request
that prepares a release, so between releases the tree carries the number of the last release.

Each artifact has one place where a person edits its version, and the other places that must repeat it are checked by
`scripts/check-release-version.py`, never edited on their own:

| Artifact | Edited in | Repeated in (checked, never edited alone) |
|----------|-----------|-------------------------------------------|
| Engine wheel `cloud_assessor_core-X.Y.Z-py3-none-any.whl` | `packages/cloud-assessor-core/pyproject.toml` | its `__version__`, its `uv.lock` entry, the built wheel's file name and its own `__version__` |
| Appliance, `/api/health`, the `x-addon-version` header, the image tag `vX.Y.Z` | `pyproject.toml` | its `__version__`, its `uv.lock` entry, the git tag |
| Release notes | `CHANGELOG.md`, section `## [X.Y.Z] - YYYY-MM-DD` | |

`/api/health` and the response header read the appliance's `__version__`, a literal in the source, because the image
copies the source trees without package metadata and so cannot look the version up. That is why the constant is a mirror
to check rather than something to derive. A build of `main` therefore reports the last release number.

**What the check does.** On every pull request (`ci.yml`, `make lint`) it fails unless both `pyproject.toml` files, both
`__version__` constants and both `uv.lock` entries name the same `X.Y.Z`. Each workflow that a tag starts
(`publish-core.yml`, `publish-images.yml`) runs it first, with the tag, before it builds, attests,
attaches or pushes anything. With a tag it also fails unless the tag is exactly `v` + that version, `CHANGELOG.md` has a
dated, non-empty `## [X.Y.Z] - YYYY-MM-DD` section, nothing is left under `## [Unreleased]`, and the tagged commit is
on `main`; `publish-core.yml` also checks that the build produced exactly the wheel and the sdist for the version and
that the wheel's own `__version__` matches its file name, and checks each of them against the provenance file (see
"Checking where a wheel was built" above) before a release exists. A tag cannot be moved or deleted once pushed (ruleset
"Protect release tags"), so these checks are the only chance to stop a wrong one. A manual run of `publish-core.yml`
or `publish-images.yml` (the dry run) passes `--rehearse` instead of a tag: the script takes the tag to be `v` plus
the package version and runs every one of those checks, and also fails if that tag already exists. So a green dry
run on a commit means the tag on that same commit will pass the check too; a dry run that skipped the changelog is
how `v0.3.1` came to be refused and burned (see `CHANGELOG.md` 0.3.2).

**Why one version, and the alternative that was not chosen.** The wheel, the image and the release already come from the
same tag, and the lab edition pins a release by that tag, so a single number is the one the tag, the wheel file name,
`/api/health` and the image all show. The alternative is two version lines with their own tag prefixes (for example
`core-vX.Y.Z` for the engine and `app-vX.Y.Z` for the appliance). It lets an application-only change skip an engine
release, but it needs new tag rules, changes the release asset URLs the lab edition already pins, and gives a support
engineer two numbers to compare. The owner chose one version, so the alternative is not adopted; revisit it only if
the engine starts to be released on its own schedule.

**To release a version** (the pull request is ordinary; the tag is an owner step, because it cannot be undone):

1. Open a pull request that changes the version in `packages/cloud-assessor-core/pyproject.toml`, `pyproject.toml` and
   both `__version__` constants, runs `make lock` (which updates `uv.lock`), moves everything under `## [Unreleased]` in
   `CHANGELOG.md` into a new `## [X.Y.Z] - YYYY-MM-DD` section, and leaves `## [Unreleased]` empty. Run `make lint`
   first (it runs the check without a tag), then `uv run python scripts/check-release-version.py --rehearse`, which
   runs every check the tag will run.
2. Merge it after review.
3. Dry-run both publish workflows on `main`: **Run workflow** on
   [publish-core.yml](https://github.com/saulpatinojr/HCW-CloudAssessor_App/actions/workflows/publish-core.yml) and on
   [publish-images.yml](https://github.com/saulpatinojr/HCW-CloudAssessor_App/actions/workflows/publish-images.yml),
   branch `main`. A manual run runs the same checks as the tag, builds, proves and scans, and publishes nothing. Both
   must be green on the exact commit you are about to tag; if one is red, the tag would fail the same way. Start them
   fresh, after the last merge: if anything was merged since a dry run, that dry run is about an older commit, so run
   both again. Each dry run also asks whether the version is already published (the step "This version is not already
   published"), the same question the tag will ask. Leave the **Use workflow from** box on `main`: a manual run on any
   other branch, or on a tag, stops at its first step and says so, because a manual run on a `v*` tag would otherwise
   publish that version a second time.
4. Tag the newest commit of `main`, the one both dry runs passed on, and push the tag. Only a tag of the form
   `vX.Y.Z` starts the two workflows; anything else (`vtest`, `v1.2.3-rc.1`) starts nothing. PowerShell, with the
   version you chose in place of `X.Y.Z`:

   ```powershell
   git switch main; git pull origin main; git tag -a vX.Y.Z -m "Cloud Assessor X.Y.Z"; git push origin vX.Y.Z
   ```

5. Open the Actions tab and wait for `publish-core` and `publish-images` to finish. If one stops at the version
   check, nothing was built or published: the message names the file that disagrees, and the version must move on,
   because the tag stays. If one stops anywhere else, read "If a release stops half-way" below before you press
   **Re-run jobs**.
6. Confirm the result: the [release page](https://github.com/saulpatinojr/HCW-CloudAssessor_App/releases) lists the
   release with the wheel, the sdist and the provenance file `cloud_assessor_core-X.Y.Z.intoto.jsonl`, and
   `GET /api/health` of a deployed appliance reports `X.Y.Z` in `version`.

**How the release becomes public.** `publish-core.yml` makes the GitHub Release in one step, after every check
(`scripts/release-publish.py`). It creates a **draft** (a release only people who can write to this repository can see)
with the wheel, the sdist and the provenance file, checks that the draft holds exactly those three files (GitHub must
report the same sha256 for each) and that the tag still points at the commit that was built, and only then publishes it. So a public release is always complete. This order is also what GitHub's **immutable releases** setting
needs: with that setting on, the files and the tag of a release are locked from the moment it is published, and nothing
can be added later ([GitHub Docs](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases)).

**If a release stops half-way, or someone presses Re-run jobs.** A published version never changes: the lab edition
pins the wheel by its sha256 (the fingerprint of the file), and deployments use the image by its digest. So before it
builds anything, each publish workflow asks whether its part of the version is already out, in a step named "This
version is not already published":

- `publish-core.yml` asks GitHub whether a release, a draft included, exists for the tag
  (`scripts/refuse-published-release.py`). It never changes a release that exists and never replaces a file.
- `publish-images.yml` asks Docker Hub whether the image tag `vX.Y.Z` already exists
  (`scripts/refuse-published-tag.sh`). The image is pushed without a tag first and gets its `vX.Y.Z` tag last, after
  the attestation, so a run that stops earlier leaves no version tag.

If the answer is yes, the step is red and says "this version is already published; nothing was changed". If it cannot
get an answer (GitHub or Docker Hub did not reply, or replied with an error), the step is also red and says "could not
tell": it never guesses.

The check protects versions released from the commit that added it onward. A re-run uses the workflow as it was
when the run first started, so the release runs of v0.4.0, v0.5.0 and v0.6.0 do not have it: do not press
**Re-run jobs** on those. GitHub allows a re-run for 30 days after a run started, so their button goes away by itself
at the end of January 2027.

| What happened | What a re-run does | What to do |
|---------------|--------------------|------------|
| The release finished, and someone pressed **Re-run jobs** | Both publish workflows stop at "This version is not already published". Nothing is rebuilt or replaced. | Nothing. If a change is needed, release the next version. |
| The step says "could not tell" | Nothing was built or published. | Press **Re-run failed jobs**. For Docker Hub, an answer of "HTTP 429" (too many requests) often means the tag exists, so look at the repository `hybridcloudworks/img-ca-appliance-app` on Docker Hub first. |
| `publish-core` failed before it made a draft (the build, a check, or the attest step) | It builds again and makes the release. | If the cause was outside the repository (an outage), press **Re-run failed jobs**. If the cause is in the code or a workflow, a re-run cannot pick up a fix, because it runs the tagged commit: release the next patch version. |
| `publish-core` made a draft and stopped before it published it | It stops: "an unfinished draft release exists". | Open the [releases page](https://github.com/saulpatinojr/HCW-CloudAssessor_App/releases), delete the entry marked **Draft** (the tag stays), then press **Re-run failed jobs**. Check the word **Draft** first: someone may have published it by hand, and a published release is never deleted. |
| The step says "2 releases exist" for the tag | It stops; nothing is built. | Open the [releases page](https://github.com/saulpatinojr/HCW-CloudAssessor_App/releases). Delete only an entry marked **Draft**, never one that is not. If one is already public, do not press **Re-run jobs**: the version is out. If all were drafts and none is left, press **Re-run failed jobs**. |
| `publish-core` says "the publish request was sent, so the release may be public", or timed out or was cancelled without a message, or a public release is missing a file | It stops for whatever it finds: a draft, a published version, or "the release stopped half-way". | Open the [releases page](https://github.com/saulpatinojr/HCW-CloudAssessor_App/releases). If the entry is marked **Draft**, nothing is public: do what the row above says. If it is not marked **Draft**, it is published, and it is never deleted. With all three files it is complete and there is nothing left to do. With a file missing, which should not happen because the files are checked first, leave it as it is and release the next patch version. |
| `publish-core` published the release, and a later step failed (publishing to PyPI, if that is ever switched on) | It stops: the version is published. | The release on GitHub is complete. To get a version onto PyPI, release the next patch version. |
| `publish-images` failed before the `vX.Y.Z` image tag was given (the build, the scan, the push or the attestation) | It builds a new image and finishes. | Press **Re-run failed jobs**. Docker Hub may keep the first image as a digest that no tag points at; nothing uses it. |
| `publish-images` failed after the `vX.Y.Z` image tag was given | It stops: the version is published. | Nothing: the image is out and attested. Only the extra `sha-<commit>` tag or the run's summary can be missing; the digest is on the repository's Tags page on Docker Hub. |

"Release the next patch version" means the release steps above with `X.Y.Z` raised by one in its last number (0.6.1
after 0.6.0): a tag cannot be moved or used twice. Do not delete a file from a public release, or a tag from Docker Hub, to
make a re-run pass: nothing checks that the rebuilt file is the same byte for byte, and something may already have
pinned the one that was there.

</details>

### Configuration

<details>
<summary><strong>Every setting the appliance reads</strong></summary>

Every setting is an environment variable listed in [`.env.example`](.env.example) with an empty value. The appliance
reads `CA_SCOPES` (required; `/subscriptions/<guid>` or `/subscriptions/<guid>/resourceGroups/<name>`, comma or space
separated), `AZURE_CLIENT_ID` (the managed identity; unset locally, where `az login` is used), `CA_REFRESH_MINUTES`,
`CA_COST_ENABLED`, `CA_PUBLIC_RESULTS` (the release gate: results routes answer `403 results_not_public` until it is
`true`), `CA_FRAME_ANCESTORS`, `CA_SITE_ORIGINS`, `CA_ALLOWED_ORIGINS`, `CA_TRUST_PROXY`, the human-verification pair
(`CA_TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET`, optional, on `POST /api/refresh` only), the per-client bucket and the
global refresh cooldown, `CA_PAGE_SIZE`, `CA_MAX_ROWS`, `PORT`. `AZURE_CLIENT_SECRET`, `AZURE_CLIENT_CERTIFICATE_PATH`,
`AZURE_USERNAME`, `AZURE_PASSWORD` and `AZURE_TENANT_ID` are refused at startup: managed identity only, never a client
secret.

</details>

### Sign-in (Microsoft Entra ID)

<details>
<summary><strong>Turning sign-in on, what is verified and what is NOT verified, and the Real-tenant verification runbook</strong></summary>

Results require a sign-in (owner decision, `REVIEW.md` R-009 option b). It is off by default; the `CA_PUBLIC_RESULTS` gate
is a separate lock and stays off by default whatever the sign-in setting. With `CA_AUTH_ENABLED=true`, every route except
`GET /api/health` (which stays open and content-free) needs `Authorization: Bearer <access token>` and otherwise answers
`401 unauthorized` with `WWW-Authenticate: Bearer`. The one exception is the page itself: when `CA_AUTH_CLIENT_ID` is set,
its five files and `GET /api/sign-in` (the tenant id, the page's client id, the sign-in addresses and the scope name; no
secret and no result) load without a token, because a browser needs the page before anyone can sign in. The page then
sends the person to the tenant's own Microsoft sign-in page (authorization code with
[PKCE](https://learn.microsoft.com/entra/identity-platform/v2-oauth2-auth-code-flow), a one-time proof that replaces a
secret) and keeps the token in memory only: reloading or closing the tab signs out of the page. Without
`CA_AUTH_CLIENT_ID` the page needs a token too, so only API callers can use the appliance. The appliance holds no secret for this: it checks tokens with
the tenant's public signing keys. Reference: [access tokens](https://learn.microsoft.com/en-us/entra/identity-platform/access-tokens)
and [claims validation](https://learn.microsoft.com/en-us/entra/identity-platform/claims-validation).

| Setting | Required when sign-in is on | Example shape (not real values) |
|---------|-----------------------------|---------------------------------|
| `CA_AUTH_ENABLED` | yes, `true` | `true` |
| `CA_AUTH_TENANT_ID` | yes: the tenant (directory) id | `00000000-0000-0000-0000-000000000000` |
| `CA_AUTH_AUDIENCE` | yes: the app registration's application (client) id and/or its `api://` URI, space or comma separated | `00000000-0000-0000-0000-000000000000 api://hcw-cloud-assessor` |
| `CA_AUTH_AUTHORITY_HOST` | yes: the sign-in host name only (builds the issuer and the key address) | `login.microsoftonline.com` |
| `CA_AUTH_CLIENT_ID` | no: the page's own application (client) id; set it to let people sign in from the browser | `00000000-0000-0000-0000-000000000000` |
| `CA_AUTH_REQUIRE_ROLE` | no, default `false`: `true` refuses a token that carries only the scope, so only people given the app role get in (Terraform sets `true`) | `true` |
| `CA_AUTH_JWKS_URL` | no: an `https` address for the signing keys instead of the built one | `https://login.microsoftonline.com/<tenant id>/discovery/v2.0/keys` |
| `CA_AUTH_CLOCK_SKEW_SECONDS` | no: 0 to 300, default 60 | `60` |
| `CA_AUTH_REQUIRED_ROLES` / `CA_AUTH_REQUIRED_SCOPES` | no: the app role (`roles`) or delegated scope (`scp`) a token must carry; the defaults are the role `Assessment.Read` and the scope `access_as_user` (two different values, because Entra needs them unique) | `Assessment.Read` / `access_as_user` |

The appliance refuses to start if sign-in is on and the tenant, audience or authority host is missing or malformed, and
if `CA_PUBLIC_RESULTS=true` is set without sign-in. What is checked on each request: RS256 signature (never `none` or
`HS*`; an unknown key id is refused), `iss` (the v2.0 and v1.0 forms for the tenant), `aud`, `exp`, `nbf`, `tid`, and the
required role or scope. Logs carry a status and a number, never a token or a claim. Validated only against locally
generated keys, not yet against a real tenant.

#### Supported exposure

The appliance may be reached from the internet only with sign-in on. Terraform enforces it: with the defaults
(`external_enabled = true`, `auth_enabled = false`) `terraform plan` stops with "Refusing to plan an externally
reachable appliance without caller authentication". There are exactly two supported ways to deploy, and one override
that is not supported:

| Posture | Terraform inputs | Supported |
|---------|------------------|-----------|
| Reachable from the internet, callers sign in with Microsoft Entra ID | `auth_enabled = true` | Yes |
| Private: only things inside the Container Apps environment can reach it | `external_enabled = false` | Yes |
| Reachable from the internet, nobody signs in | `dangerously_allow_unauthenticated_external_ingress = true` | No. It is an owner decision recorded in `REVIEW.md`, and `terraform output caller_authentication` then starts with `NONE` |

`public_results = true` (the `CA_PUBLIC_RESULTS` gate) also needs `auth_enabled = true`, in the plan as in the
appliance's own startup check. The override does not relax that.

#### Turning sign-in on with Terraform

`infrastructure/terraform/appliance-azure/auth.tf` wires every `CA_AUTH_*` setting the code reads (`CA_AUTH_JWKS_URL` is
left unset on purpose: the code builds the key address from the authority host and the tenant). Nothing in it is a
secret, and nothing creates one: no client secret, certificate or password, because the appliance only checks tokens
with the tenant's public keys. With `auth_enabled = true` Terraform creates, in the tenant of the signed-in user:

- an application registration (one tenant only, v2 access tokens) with an app role named `Assessment.Read`
  (`auth_role_value`, for applications, managed identities and assigned users) and a delegated scope named
  `access_as_user` (`auth_scope_value`, for a signed-in user's token), and the `api://<client id>` identifier URI. The
  two names must differ: Entra keeps app roles and scopes in one shared namespace, and the `azuread` provider refuses
  a plan that uses one value for both ([provider docs](https://registry.terraform.io/providers/hashicorp/azuread/latest/docs/resources/application)).
  `access_as_user` is the scope name Microsoft's own web API guide uses ([Microsoft Learn](https://learn.microsoft.com/entra/identity-platform/scenario-protected-web-api-expose-scopes));
- a service principal with `app_role_assignment_required = true`, so Entra issues a token for this API only to users,
  groups or managed identities you assigned (`auth_assigned_object_ids`). This is a second lock in front of the
  appliance's own checks;
- a second registration for the page (`Cloud Assessor pane (<environment>)`): a single-page application with no secret,
  whose only redirect address is the appliance's own (plus `custom_domain` when set). The API trusts it in advance, so
  an assigned person should not meet a consent prompt. `terraform output pane_sign_in` prints the address to open;
- optionally, client applications allowed to request the scope without a consent prompt (`auth_preauthorized_client_ids`,
  empty by default).

| Appliance setting | Terraform |
|-------------------|-----------|
| `CA_AUTH_ENABLED` | `auth_enabled` (default `false`) |
| `CA_AUTH_TENANT_ID` | the tenant of the created registration, or `auth_tenant_id` |
| `CA_AUTH_AUDIENCE` | the registration's client id and its `api://<client id>` URI, or `auth_audiences` |
| `CA_AUTH_CLIENT_ID` | the page registration's client id, or `auth_client_id`; not set when that is empty |
| `CA_AUTH_AUTHORITY_HOST` | `auth_authority_host` (default `login.microsoftonline.com`) |
| `CA_AUTH_CLOCK_SKEW_SECONDS` | `auth_clock_skew_seconds` (default 60) |
| `CA_AUTH_REQUIRED_ROLES` | `auth_role_value` (default `Assessment.Read`) |
| `CA_AUTH_REQUIRED_SCOPES` | `auth_scope_value` (default `access_as_user`; must differ from `auth_role_value`) |
| `CA_AUTH_REQUIRE_ROLE` | `auth_require_role` (default `true`) |
| `CA_AUTH_JWKS_URL` | not set |

The person who runs `terraform apply` needs the Azure roles they already need, plus the right to create applications
and assign app roles in Entra: the `Application Administrator` role is normally enough for a user (not tested here), and the provider's own
[authentication guide](https://registry.terraform.io/providers/hashicorp/azuread/latest/docs) lists the Microsoft Graph
permissions for a service principal. To use a registration that already exists, set `auth_create_app_registration =
false` with `auth_tenant_id` and `auth_audiences`; nothing is then created in Entra and the inputs are passed through.
On that registration, turn **Assignment required** on (Entra admin center, Enterprise applications, the application,
Properties) and give people the `Assessment.Read` role. Without both, `auth_require_role = false` would let any member
or guest of the tenant read the results.
`terraform.tfvars.example` shows both. `terraform plan` (PowerShell; reads your `az login` session and creates
nothing, and the all-zero digest is the usual plan-only placeholder):

```powershell
$sub = az account show --query id -o tsv; $env:TF_VAR_environment = 'dev'; $env:TF_VAR_scope_ids = '["/subscriptions/' + $sub + '"]'; $env:TF_VAR_budget_start_date = (Get-Date).ToUniversalTime().ToString('yyyy-MM-01') + 'T00:00:00Z'; $env:TF_VAR_image_ref = 'docker.io/hybridcloudworks/img-ca-appliance-app@sha256:0000000000000000000000000000000000000000000000000000000000000000'; $env:TF_VAR_alert_emails = '["' + (az account show --query user.name -o tsv) + '"]'; $env:TF_VAR_auth_assigned_object_ids = '["' + (az ad signed-in-user show --query id -o tsv) + '"]'; $env:TF_VAR_auth_enabled = 'true'; terraform -chdir=infrastructure/terraform/appliance-azure plan
```

`alert_emails` is set here so the plan includes the budget. It is optional: the budget needs at least one notification
recipient, so with the default empty list the plan succeeds and simply creates no budget (`terraform output
budget_notifications` says so).

#### What is verified, and what is NOT verified

Verified on a developer machine, with no tenant, subscription or credential (the exact commands and results are in the
pull request that added this section):

| What | How |
|------|-----|
| Token checks: missing, malformed, expired, not yet valid, wrong audience, wrong issuer, wrong tenant, another tenant's token, unknown key id, `alg: none`, HS256 signed with the public key, tampered payload, missing role | `tests/unit/test_entra.py`, with a key pair generated at test time and a local key set |
| Every route except `GET /api/health` answers `401` without a token | `tests/security/test_auth_boundary.py` |
| The plan refuses an internet-reachable appliance without sign-in, accepts the two supported postures, rejects the override combined with `public_results`, and wires each `CA_AUTH_*` value | `terraform test` with mock providers (plan-only runs); `tests/security/test_terraform_auth_guard.py` (static checks on the HCL, including that no secret resource exists and that no value is both an app role and a scope, which the mock providers cannot see) |
| The HCL is formatted, valid, and the misconfiguration scan has no HIGH or CRITICAL finding | `terraform fmt -check -recursive`, `terraform validate`, `trivy config` |

**NOT verified** (nothing below has been run against a real tenant, and the first four need your tenant):

- That Microsoft Entra ID issues a token with the claims the code expects (`aud`, `iss`, `tid`, `scp`, `roles`) for this
  registration, and that the appliance accepts it. The tests use tokens signed by a key generated at test time.
- That the appliance can fetch the tenant's real signing keys from `login.microsoftonline.com` from a Container App.
- That the `azuread` resources apply cleanly (permissions, the identifier URI, the role assignment, the pre-authorized
  client) and that `app_role_assignment_required` behaves as described. `terraform test` only plans against mock
  providers; no `apply` has ever run.
- That the Azure CLI can obtain a token for the scope, which the runbook below does.
- That the deployed Container App starts with these settings.
- That a person can sign in from the page against a real tenant. The page's sign-in was run in a real browser against a
  stand-in sign-in server only (it checked the PKCE proof, the redirect address and the origin). To check it after a
  deployment: open the address `terraform output pane_sign_in` prints, choose **Sign in with Microsoft**, and sign in
  with an account listed in `auth_assigned_object_ids`. You should come back to the page and see "Current assessment".
  An account that is not listed should be told it has not been given access (Global Administrators are let in by Entra).

#### Real-tenant verification runbook

Run this once, in a sandbox tenant and subscription, before trusting sign-in in a client deployment. It touches Entra
only (four objects), plus read-only calls to the sandbox subscription if you run the appliance on your machine. Nothing
here is run by CI or by an agent. The commands are PowerShell; the bash version follows. You need the Azure CLI, `uv`,
Terraform 1.9 or newer, and an account that can create applications in the sandbox tenant.

Every step below can be pasted into a PowerShell window you have just opened: a step that needs a value from an earlier
step works it out again on its first line. Two things a new window does not have are the folder and, for step 6, the
`TF_VAR_` values from step 1. A new window starts in your home folder, not in this repository, and `uv run` and
`terraform -chdir=infrastructure/...` both look for the repository in the current folder. So steps 1, 3 and 6 begin
from the folder you cloned this repository into (the one that holds `pyproject.toml`). To check you are in it,
`Test-Path pyproject.toml` should print `True`.

1. Sign in and create the Entra objects (owner step, sandbox only). The `-target` flags limit the apply to the Entra
   objects (Terraform will warn about targeting; that is expected here). It lets the Azure CLI request the scope and
   assigns the role to you, so only you can get a token:

   PowerShell splits an unquoted `-target=name.part` at the dot, so every `-target` in the PowerShell commands is in
   double quotes. Without the quotes Terraform answers `Too many command line arguments` and `Invalid target`.

```powershell
az login; $sub = az account show --query id -o tsv; $env:TF_VAR_environment = 'sbx'; $env:TF_VAR_scope_ids = '["/subscriptions/' + $sub + '"]'; $env:TF_VAR_budget_start_date = (Get-Date).ToUniversalTime().ToString('yyyy-MM-01') + 'T00:00:00Z'; $env:TF_VAR_image_ref = 'docker.io/hybridcloudworks/img-ca-appliance-app@sha256:0000000000000000000000000000000000000000000000000000000000000000'; $env:TF_VAR_alert_emails = '["' + (az account show --query user.name -o tsv) + '"]'; $env:TF_VAR_auth_enabled = 'true'; $env:TF_VAR_auth_assigned_object_ids = '["' + (az ad signed-in-user show --query id -o tsv) + '"]'; $env:TF_VAR_auth_preauthorized_client_ids = '["04b07795-8ddb-461a-bbee-02f9e1bf7b46"]'
terraform -chdir=infrastructure/terraform/appliance-azure init -input=false -backend=false; terraform -chdir=infrastructure/terraform/appliance-azure apply "-target=azuread_service_principal.api" "-target=azuread_application_identifier_uri.api" "-target=azuread_app_role_assignment.assigned" "-target=azuread_application_pre_authorized.client"
```

   Check the plan lists only `azuread_*` objects, then type `yes`. `04b07795-8ddb-461a-bbee-02f9e1bf7b46` is the Azure
   CLI's public application id ([Microsoft Learn](https://learn.microsoft.com/azure/azure-sovereign-clouds/private/foundry-local/how-to-configure-authentication#step-4-authorize-azure-cli)); never pre-authorize it outside a sandbox.
   The state is a local `terraform.tfstate` file (git-ignored).

2. Read back what Entra now holds, and check the role and scope exist:

```powershell
$tenant = az account show --query tenantId -o tsv; $app = az ad app list --display-name 'Cloud Assessor appliance (sbx)' --query '[0].appId' -o tsv; az ad app show --id $app --query '{appRoles: appRoles[].value, scopes: api.oauth2PermissionScopes[].value, tokenVersion: api.requestedAccessTokenVersion, identifierUris: identifierUris}' -o json
```

   Expect `appRoles` to be `["Assessment.Read"]` and `scopes` to be `["access_as_user"]` (two different names), `tokenVersion` `2`,
   and `identifierUris` `["api://<the app id>"]`.

3. Start the appliance on your machine with the same settings Terraform gives the Container App (a second PowerShell
   window; it reads your `az login` session for the sandbox subscription, read-only). Leave it running.

   Open the second window **in the repository's folder**. A new window starts in your home folder, where `uv run`
   finds no project and stops with `No module named cloud_assessor_appliance` (after the warning
   "`--extra azure` has no effect when used outside of a project"). The easiest way is to open it from the first
   window, which is already in the right folder (it opens the same kind of PowerShell as the one you are in):

```powershell
Start-Process (Get-Process -Id $PID).Path -WorkingDirectory (Get-Location).Path
```

   Or open any PowerShell window and `cd` into the folder you cloned the repository into. Either way, in the new window
   `Test-Path pyproject.toml` should print `True` before you go on. Then paste:

```powershell
$tenant = az account show --query tenantId -o tsv; $app = az ad app list --display-name 'Cloud Assessor appliance (sbx)' --query '[0].appId' -o tsv; $env:CA_SCOPES = '/subscriptions/' + (az account show --query id -o tsv); $env:CA_AUTH_ENABLED = 'true'; $env:CA_AUTH_TENANT_ID = $tenant; $env:CA_AUTH_AUDIENCE = "$app api://$app"; $env:CA_AUTH_AUTHORITY_HOST = 'login.microsoftonline.com'; $env:PORT = '8080'; uv run --extra azure python -m cloud_assessor_appliance
```

   The first `uv run --extra azure ...` installs the Azure packages into a `.venv` folder in the repository before it
   starts, so it can sit for a minute with nothing printed. Later runs start in a couple of seconds.

   **What success looks like.** The appliance prints no "listening on port" line (its web server is set to log
   warnings only, so that nothing but counts and flags ever reaches the log). The sign that it is up is its own log
   lines, one JSON object each, and a prompt that does not come back:

   ```text
   {"ts":...,"event":"startup","catalogCriteria":25,"scopes":1,"turnstileRequired":false,"publicResults":false,"authEnabled":true,"costEnabled":true}
   {"ts":...,"event":"refresh_started","scopes":1}
   ```

   `"authEnabled":true` is the proof that sign-in is on. When the first read of your subscription finishes, a third
   line, `"event":"refresh_completed"`, says it worked (not yet seen against a real subscription);
   `"event":"refresh_failed"` there means the read did not work, and its `"code"` says why: `collector_error` (Azure
   refused or could not be reached: check that `az login` still works and that you have read access to the
   subscription), `timeout` (it ran past the time limit) or `internal_error` (a fault in the appliance; report it). None of
   them stops the sign-in checks in step 4. If the window instead prints
   `{"event": "startup_refused", "reason": ...}` and the prompt returns, a setting is missing or wrong, and the reason
   names it (for example `CA_AUTH_TENANT_ID must be set to the tenant (directory) id, a GUID`). If it ends with
   `error while attempting to bind on address ('0.0.0.0', 8080)`, something else is already listening on port 8080 (often an earlier run of this step that is still open): close that window, or set
   `$env:PORT = '8081'` in this window and use `http://127.0.0.1:8081` for `$base` in step 4.

   To test a deployed appliance instead, skip this step and set `$base` in step 4 to `https://` plus
   `terraform output -raw app_fqdn`.

4. Sign in for the scope, then call it. Back in the first window (the token stays in a variable; never paste it anywhere).
   First, sign in once with the scope named, so the Azure CLI has your consent for it before it asks Entra for a token
   (without this, `az account get-access-token --scope ...` can stop with a message that the sign-in needs a new
   scope, or a consent error). The command opens your browser once: choose the sandbox account, and if the terminal
   then asks you to select a subscription, press Enter to keep the default (this check does not depend on it). When it
   is done it returns to the prompt:

```powershell
$tenant = az account show --query tenantId -o tsv; $app = az ad app list --display-name 'Cloud Assessor appliance (sbx)' --query '[0].appId' -o tsv; az login --tenant $tenant --scope "api://$app/access_as_user"
```

   Then the calls. Paste this as a second block, so a sign-in problem shows up before any call:

```powershell
$base = 'http://127.0.0.1:8080'; $tenant = az account show --query tenantId -o tsv; $app = az ad app list --display-name 'Cloud Assessor appliance (sbx)' --query '[0].appId' -o tsv
$good = az account get-access-token --tenant $tenant --scope "api://$app/access_as_user" --query accessToken -o tsv
$wrong = az account get-access-token --tenant $tenant --resource-type arm --query accessToken -o tsv
"1 health, no token      (expect 200): " + (curl.exe -s -o NUL -w '%{http_code}' "$base/api/health")
"2 catalog, no token     (expect 401): " + (curl.exe -s -o NUL -w '%{http_code}' "$base/api/catalog")
"3 catalog, junk token   (expect 401): " + (curl.exe -s -o NUL -w '%{http_code}' -H 'Authorization: Bearer not-a-token' "$base/api/catalog")
"4 catalog, wrong audience (expect 401): " + (curl.exe -s -o NUL -w '%{http_code}' -H "Authorization: Bearer $wrong" "$base/api/catalog")
"5 catalog, valid token  (expect 200): " + (curl.exe -s -o NUL -w '%{http_code}' -H "Authorization: Bearer $good" "$base/api/catalog")
"6 results, valid token  (expect 403 results_not_public, or 503 no_snapshot in the first minute): " + (curl.exe -s -H "Authorization: Bearer $good" "$base/api/assessments/current")
"7 results, no token     (expect 401): " + (curl.exe -s -o NUL -w '%{http_code}' "$base/api/assessments/current")
```

   `$good` is a signed-in user's token, so you ask for the delegated scope by name: `access_as_user`. Entra puts it in the
   token's `scp` claim, and because step 1 also assigned the app role to you, the token's `roles` claim should list
   `Assessment.Read` as well ([claims reference](https://learn.microsoft.com/entra/identity-platform/access-token-claims-reference)). The appliance accepts a token with either one, so
   line 5 passes on the scope alone. Do not ask for `api://$app/Assessment.Read` here: that name is the app role, not a
   scope, so Entra should refuse a user-token request for it with an invalid-scope error (not tried; the expected
   behaviour, not a verified one).

   Line 4 uses an Azure Resource Manager token, which is valid but for a different audience. If `az` still says the
   sign-in needs a new scope, run the `az login --scope ...` command it prints, then repeat. If line 5 prints `401`
   instead of `200`, check that `$good` is a long text (`$good.Length` is well over 1000; never print the token itself).
   Lines 1, 2, 3 and 7 use no real token, so the appliance answers them alone; lines 4, 5 and 6 need the tokens above.
   The first `401` should also carry
   `WWW-Authenticate: Bearer` (add `-i` to a call to see headers). A `403 results_not_public` on line 6 is correct and is
   the proof the token passed: the separate `CA_PUBLIC_RESULTS` gate is still closed.

5. Optional, expiry: keep `$good` for the rest of its life (about an hour; the exact time is the `exp` claim), then repeat
   line 5. Expect `401`. A stricter alternative is the unit tests, which cover expiry with a fixed clock.

6. Clean up. Stop the appliance with Ctrl+C in the second window, then remove the Entra objects (they are the only
   things in the state) and the variables. Run this in the first window, the one that ran step 1: Terraform needs the
   `TF_VAR_` values that step set there, and the state file sits in the repository's folder:

```powershell
terraform -chdir=infrastructure/terraform/appliance-azure destroy "-target=azuread_application.api"; Remove-Item Env:TF_VAR_*
```

   Type `yes` after checking the plan lists only the `azuread_*` objects.

The same in bash (Git Bash or Linux; needs `curl`, which Git Bash has). Steps 1, 3, 4 and 6 in one block, run from the
folder you cloned the repository into; step 2 is the PowerShell one with `$x = ...` written as `x=$(...)`. If the
appliance does not answer in time the block stops the appliance and ends your bash window:

```bash
az login
sub=$(az account show --query id -o tsv)
export TF_VAR_environment=sbx TF_VAR_auth_enabled=true TF_VAR_scope_ids="[\"/subscriptions/$sub\"]" \
  TF_VAR_budget_start_date="$(date -u +%Y-%m-01)T00:00:00Z" \
  TF_VAR_image_ref=docker.io/hybridcloudworks/img-ca-appliance-app@sha256:0000000000000000000000000000000000000000000000000000000000000000 \
  TF_VAR_alert_emails="[\"$(az account show --query user.name -o tsv)\"]" \
  TF_VAR_auth_assigned_object_ids="[\"$(az ad signed-in-user show --query id -o tsv)\"]" \
  TF_VAR_auth_preauthorized_client_ids='["04b07795-8ddb-461a-bbee-02f9e1bf7b46"]'
terraform -chdir=infrastructure/terraform/appliance-azure init -input=false -backend=false
terraform -chdir=infrastructure/terraform/appliance-azure apply -target=azuread_service_principal.api -target=azuread_application_identifier_uri.api -target=azuread_app_role_assignment.assigned -target=azuread_application_pre_authorized.client
tenant=$(az account show --query tenantId -o tsv); app=$(az ad app list --display-name 'Cloud Assessor appliance (sbx)' --query '[0].appId' -o tsv)
CA_SCOPES="/subscriptions/$sub" CA_AUTH_ENABLED=true CA_AUTH_TENANT_ID=$tenant CA_AUTH_AUDIENCE="$app api://$app" CA_AUTH_AUTHORITY_HOST=login.microsoftonline.com PORT=8080 uv run --extra azure python -m cloud_assessor_appliance &
base=http://127.0.0.1:8080
ready=0
for _ in {1..120}; do
  if curl -fsS "$base/api/health" >/dev/null 2>&1; then ready=1; break; fi
  sleep 1
done
if [ "$ready" -ne 1 ]; then echo "The appliance did not answer within 120 seconds; read its log lines above." >&2; kill %1; exit 1; fi
az login --tenant "$tenant" --scope "api://$app/access_as_user"
good=$(az account get-access-token --tenant "$tenant" --scope "api://$app/access_as_user" --query accessToken -o tsv)
wrong=$(az account get-access-token --tenant "$tenant" --resource-type arm --query accessToken -o tsv)
for pair in "no-token:" "junk-token:not-a-token" "wrong-audience:$wrong" "valid-token:$good"; do
  name=${pair%%:*}; tok=${pair#*:}; printf "catalog, $name: "
  if [ -z "$tok" ]; then curl -s -o /dev/null -w '%{http_code}\n' "$base/api/catalog"
  else curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $tok" "$base/api/catalog"; fi
done
curl -s -o /dev/null -w 'health: %{http_code}\n' "$base/api/health"
curl -s -H "Authorization: Bearer $good" "$base/api/assessments/current"; echo
kill %1; terraform -chdir=infrastructure/terraform/appliance-azure destroy -target=azuread_application.api
```

   Expected, in order: `401`, `401`, `401`, `200`, `health: 200`, then `403 results_not_public` (or `503 no_snapshot` in the
   first minute).

If any line differs, do not turn sign-in on for a client. Open an issue with the line number and the status code only;
never paste a token, a tenant id or an application id.

#### Known gaps

- The `azuread` resources have never been applied; see the NOT verified list. The first real-tenant `plan` found that the
  app role and the scope shared the value `Assessment.Read` (the provider refuses that); they now differ and a static
  test guards it, but the runbook has not been completed since, so the next real-tenant error is still possible.
- The budget is created only when `alert_emails` has an address (ticket
  [#60](https://github.com/saulpatinojr/HCW-CloudAssessor_App/issues/60)): `azurerm_consumption_budget_resource_group`
  needs a recipient on every notification, and the mock-provider tests showed that the default empty list made the plan
  fail. Verified with mock providers only (`terraform test`); a plan or apply against a real subscription has not been run.
- The page cannot sign people in while it is shown inside another website's frame (Microsoft's sign-in page refuses to
  be framed); it asks the person to open it in its own tab.

</details>

### Repository layout

<details>
<summary><strong>Folders and what they hold</strong></summary>

```text
.
├── README.md  CHANGELOG.md  REVIEW.md  TODO.md  REFACTOR_APP.md   the five root documents (see Documentation)
├── LICENSE  NOTICE                                                 MIT (R-003 decided); framework attribution
├── pyproject.toml  uv.lock  requirements*.lock.txt  ruff.toml      uv workspace, hash-pinned locks, lint
├── .python-version  Makefile  .env.example  .pre-commit-config.yaml
├── packages/cloud-assessor-core/        the engine (pydantic only): model, ingestion, catalog, evaluators, score, reports
├── src/cloud_assessor_appliance/        the appliance: edition guard, identity, scope allow-list, collectors, API, pane
├── samples/                             fictional Resource Graph exports (subscription 00000000-0000-0000-0000-000000000001)
├── scripts/                             check-catalog.py, check-docs-governance.py, check-release-version.py, check-versions.sh, check-lockfiles.sh
├── infrastructure/docker/               one Dockerfile, two targets (appliance; lab boundary proof), versions.env
├── infrastructure/terraform/appliance-azure/   Container Apps, identity, role assignments, budget
├── tests/                               unit, security (boundary, no secrets), packaging (wheel, lockfiles)
└── .github/                             CODEOWNERS, CONTRIBUTING, CODE_OF_CONDUCT, SECURITY, issue forms, PR template, Dependabot, workflows
```

</details>

### Documentation model

<details>
<summary><strong>Which Markdown files live here, and where everything else goes</strong></summary>

This repository uses a deliberately small documentation model. Five markdown files live at the root, each with a
single purpose:

| Document | Contains |
|----------|----------|
| [README.md](README.md) | Repository purpose, overview, setup, and navigation |
| [CHANGELOG.md](CHANGELOG.md) | Completed work only |
| [REVIEW.md](REVIEW.md) | Blockers that require a human decision or external input |
| [TODO.md](TODO.md) | The authoritative engineering backlog |
| [REFACTOR_APP.md](REFACTOR_APP.md) | The implementation plan, superseded section by section as work lands in `CHANGELOG.md`; kept as the record of the plan, while its decisions are on the documentation site's Decision log page |

All other documentation (architecture, design, decision records, roadmaps, runbooks, troubleshooting guides,
research, and knowledge transfer material) goes on the HCW documentation site, in its Cloud Assessor App section:
**<https://docs.hybridcloudworks.com/apps/cloud-assessor/>**. That site is built from the `docs/` folder of the website
repository, [`saulpatinojr/HCW-HybridCloudWorks`](https://github.com/saulpatinojr/HCW-HybridCloudWorks), so a change
to those pages is a pull request there (folder `docs/apps/cloud-assessor/`), never a `docs/` folder here. The section
has these pages: Overview, Assessment scope, Architecture overview, Azure access requirements, Data handling,
Development guide and Decision log. The GitHub Wiki is retired (owner decision 2026-12-20, `REVIEW.md` R-007).
`scripts/check-docs-governance.py` enforces the model in CI (T-019). It allow-lists these exceptions: `CLAUDE.md`, the working agreement for AI coding
agents; the community files GitHub reads from `.github/` (`SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, the
pull request template); and `packages/cloud-assessor-core/README.md`, which the engine's wheel metadata requires and
which is adopted verbatim from the lab edition.

- **Documentation destination is determined by content, not filename.** Repository purpose goes in `README.md`;
  completed work in `CHANGELOG.md`; human-resolvable blockers in `REVIEW.md`; all actionable engineering work in
  `TODO.md`; the plan in `REFACTOR_APP.md`; everything else on the documentation site
  (<https://docs.hybridcloudworks.com/apps/cloud-assessor/>).
- **No documentation in dot-prefixed folders.** `.github/`, `.vscode/`, and similar directories hold tool and
  platform configuration only. The sole exceptions are markdown files the platform itself requires, such as the pull
  request template, `SECURITY.md`, `CONTRIBUTING.md` and `CODE_OF_CONDUCT.md`. Issue templates are YAML forms.
- **No non-root README files.** A `README.md` outside the repository root is documentation and belongs on the
  documentation site (the engine package's README is the allow-listed exception above).
- **There must never be competing sources of truth.** Before adding a document, check whether an existing one already
  owns that content.
- **Issues** are opened with the forms in `.github/ISSUE_TEMPLATE` and are used for bugs, feature and integration
  proposals and tracked work items. Work accepted from an issue should be reflected in
  `TODO.md` so an engineer can resume without rediscovering it.
- **Engine changes are published changes.** A change to any `packages/cloud-assessor-core` public surface, evaluator
  kind or catalog entry reaches the lab edition at the next release; say so in the pull request. Evaluator kinds are
  only added, never renamed; `MODEL_VERSION` changes only when `Resource` changes.
- **Pull requests open ready for review** and follow `.github/PULL_REQUEST_TEMPLATE.md`.

</details>

## Contributing and reporting

New here? Read [.github/CONTRIBUTING.md](.github/CONTRIBUTING.md) (how a change reaches `main`) and
[.github/CODE_OF_CONDUCT.md](.github/CODE_OF_CONDUCT.md). Report a problem or propose a feature with one of the forms on
the [New issue page](https://github.com/saulpatinojr/HCW-CloudAssessor_App/issues/new/choose) (the forms live in
[.github/ISSUE_TEMPLATE](.github/ISSUE_TEMPLATE)). Report a vulnerability privately, as
[.github/SECURITY.md](.github/SECURITY.md) describes; never in a public issue.

Optional: the pre-commit hooks (small checks git runs before each commit) run the same ruff, ruff-format and gitleaks
checks as CI on your own machine. Install them once per clone: `uv tool install pre-commit; pre-commit install` in
PowerShell, or `uv tool install pre-commit && pre-commit install` in bash.
