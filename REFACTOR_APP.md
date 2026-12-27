# REFACTOR_APP.md: Cloud Assessor App implementation plan

| Field | Value |
|---|---|
| Date | 2026-10-10 |
| Program | HCW App-to-AddOn initiative |
| Repository | `saulpatinojr/HCW-CloudAssessor_App` (head `44bc95b`) |
| Repository role | Upstream product (currently pre-implementation), read-only during the program |
| Downstream | `saulpatinojr/HCW-CloudAssessor_AddOn` (id `cloud-assessment`, origin `https://cloud-assessment.lab.hybridcloudworks.com`, site route `/tools/cloud-assessment`) |
| Governing documents | `CONTRACT-DECISIONS.md` (binding), the HCW AddOn Integration Standard, `PLAN.md` Pair 2 |

**Update (2026-12-20, owner decision): the wiki is retired.** Where this plan sends something to the GitHub Wiki (the `Implementation-Plan` and `Decision-Log` pages, the T-029 and T-030 page set), read the HCW documentation site instead: <https://docs.hybridcloudworks.com/apps/cloud-assessor/>, written in the `docs/apps/cloud-assessor/` folder of `saulpatinojr/HCW-HybridCloudWorks`. Its Decision log page carries the decisions; this file stays as the record of the plan. The rest of this plan is left as written on 2026-10-10.

**Governance conflict and its resolution.** `README.md` ("Documentation") sanctions exactly four root markdown files (`README.md`, `CHANGELOG.md`, `REVIEW.md`, `TODO.md`) and directs everything else to the GitHub Wiki, which is enabled but empty and not writable by automation (`REVIEW.md` R-007). This file is a fifth root file by owner decision: it is the implementation plan for the work `TODO.md` queues. Today it is unlisted; `README.md` still names four files and the T-019 check does not exist. Resolution, as proposed edits scheduled in 7.14 (this program changes no other file here): (a) when the plan is executed, `README.md`'s documentation table gains a `REFACTOR_APP.md` row reading "the implementation plan, superseded section by section as work lands in `CHANGELOG.md`" and the T-019 governance check allow-lists the file by name; (b) at the first release (`v0.1.0`), move the content to the wiki page `Implementation-Plan` and delete this file. No `docs/` directory is created in this repository; ADRs go to the wiki `Decision-Log` page, and the AddOn keeps copies of the ones that shape its edition.

**Owner's Azure target decision (2026-10-09, quoted from `PLAN.md`):** "*App* = Azure Container Apps + user-assigned managed identity (Reader; + Cost Management Reader for Cloud Assessor) on a client subscription/RG, clients clone the repo, anonymous live results, no visitor credential. *AddOn* = the **same Docker image** in a `lab` edition on the Hostinger VPS: visitors upload an **Azure Resource Graph export** (JSON/CSV, 5 MB / 5,000 rows, Turnstile-gated, in-memory, TTL), mirroring the Azure Migrate lab model; restart erases everything." Read "same Docker image" as one Dockerfile and one engine with two build targets (`lab`, `appliance`) and two published images, the lab a strict subset `[REVIEW REQUIRED]`.

**Upstream/downstream model.** The AddOn seeds `packages/cloud-assessor-core` now (Phase 5) because this repository has no code to inherit from. This App adopts that package verbatim at the AddOn's tag `v0.1.0`, adds the appliance edition, and becomes the publisher: App releases are semver tags `v*` carrying the core wheel and the appliance image. The AddOn's `core-update.yml` then pins the App's releases (`cloud-assessor-core @ git+https://github.com/saulpatinojr/HCW-CloudAssessor_App@v0.1.0#subdirectory=packages/cloud-assessor-core`) and deletes its seed. From that point engine changes are made here, released, and adopted downstream; never the reverse.

## 1 Purpose

This document is the only file added to this repository by the program. It turns the owner's decision into file-by-file instructions an engineer can execute without rediscovering the program's reasoning, maps every `TODO.md` item (T-001..T-031) and every `REVIEW.md` blocker (R-001..R-008) to an action, and gives the validation commands that prove each step. It does not change engine behaviour, which is defined by the adopted core, and it does not loosen any boundary the AddOn enforces.

## 2 Current-state summary

> **Historical snapshot.** This section and the backlog table in section 18 describe the repository as it was on
> 2026-10-10 (head `44bc95b`). For the current status of each item read `TODO.md` and `REVIEW.md`, which are kept
> up to date (last checked 2026-12-20).

Evidence is the tree at `44bc95b`: eight files and no code.

| Path | What it is | Finding |
|---|---|---|
| `README.md` | Purpose, "pre-implementation stage", four-file governance, layout | Deliverable format "has not been decided yet"; Python intent stated as non-authoritative |
| `TODO.md` | T-001..T-031 in six phases | Every item is `Blocked` or `Not started`; no item is in progress or done |
| `REVIEW.md` | R-001..R-008, "Open blockers: 8" | All open; R-001 deliverable format, R-002 Azure access, R-003 license, R-004 third-party tools, R-005 framework content rights, R-006 data classification, R-007 wiki, R-008 `qlty check` red |
| `CHANGELOG.md` | `[Unreleased]` governance model and Azure-only narrowing; `2026-06-05` init | No release, no tag |
| `.gitignore` | GitHub Python template plus `.ruff_cache/` | Only stack signal; T-004 extends it |
| `.qlty/qlty.toml` | Generated by `qlty init` | One plugin, `trufflehog`; `smells.mode = "comment"`; the Cloud-side check still errors (R-008) |
| `.github/ISSUE_TEMPLATE/feature_request.md` | Stock template | Only template; T-017 completes the set |
| `.git` history | Three commits | `241ce37` init, `047dcfa` templates, `44bc95b` governance |

Absent: source, dependency manifest, lockfile, tests, workflows, `LICENSE`, `CODEOWNERS`, `SECURITY.md`, PR template, Dependabot. Nothing is runnable.

## 3 Target-state summary

Python 3.15 line (floor 3.15.2 since 2026-11-14; 3.15.0 from HCW-HybridCloudWorks#1707, and 3.14 with floor 3.14.6 before that), `uv`, FastAPI + uvicorn (no extras) + pydantic, hash-pinned `uv.lock`; the engine in a separate installable package; the appliance as a thin FastAPI layer over live collectors; one Dockerfile with two targets.

```
HCW-CloudAssessor_App
├── README.md  CHANGELOG.md  REVIEW.md  TODO.md  REFACTOR_APP.md  LICENSE  NOTICE
├── pyproject.toml  uv.lock  .python-version  ruff.toml  Makefile  .env.example  .gitignore  .dockerignore
├── packages/cloud-assessor-core/            # adopted verbatim from the AddOn tag v0.1.0
│   ├── pyproject.toml  catalog/{criteria,schema,scoring}.json
│   └── src/cloud_assessor_core/{model,paths,redaction,score}.py
│       ingestion/{arg_json,arg_csv,normalize}.py  catalog/{loader,schema}.py
│       evaluate/{evaluators,engine}.py  report/{markdown,jsonreport,csvout,bundle}.py
├── src/cloud_assessor_appliance/
│   ├── __init__.py  __main__.py  api.py  identity.py  edition.py
│   ├── collectors/{__init__,resource_graph,cost_management,scope}.py
│   └── web/{index.html,app.js,styles.css,theme.css}   # pane UI copied from the AddOn at the same version
├── infrastructure/docker/{Dockerfile,versions.env}      # targets: appliance (published), lab (boundary-proof build only, never deployed)
├── infrastructure/terraform/appliance-azure/{main,variables,outputs}.tf  terraform.tfvars.example
├── samples/                                             # the AddOn's fictional fixtures, copied
├── scripts/{check-catalog.py,check-versions.sh,check-docs-governance.py}
├── tests/{unit/,security/test_appliance_boundary.py,security/test_no_secrets.py,packaging/}
└── .github/{CODEOWNERS,dependabot.yml,SECURITY.md,PULL_REQUEST_TEMPLATE.md,ISSUE_TEMPLATE/}
    .github/workflows/{ci,security,publish-core,publish-images,release}.yml
```

Published artefacts per `v*` tag: the `cloud-assessor-core` wheel (GitHub Release asset; PyPI later `[REVIEW REQUIRED]`), the appliance image `docker.io/hybridcloudworks/hcw-cloud-assessor-appliance` by digest. The `lab` target in this repository is a boundary-proof build only: it installs the core without the `azure` extra and asserts the SDK is absent; it contains no lab application, is never pushed and is never deployed. The deployed lab image, `docker.io/hybridcloudworks/hcw-addon-cloud-assessment` (CONTRACT-DECISIONS item 2), is built by `HCW-CloudAssessor_AddOn` from its own `src/cloud_assessment_lab` source on the published core, and that is the only lab image the website pins.

## 4 Constraints

| Constraint | Source |
|---|---|
| This repository is read-only during the program except for this file | `PLAN.md` Context table |
| Four-file documentation governance; no `docs/`, no non-root README, no documentation in dot-folders beyond platform templates | `README.md` "Repository conventions" |
| The core is adopted verbatim at the AddOn tag; evaluator kinds are only added, never renamed; `MODEL_VERSION` and catalog `version` appear in every `report.json` | Target architecture 2.2 |
| Managed identity only; no client secrets anywhere; no visitor credential path in either edition | Owner decision 2; T-011 |
| The core must be installable with no Azure SDK, so the AddOn's lab image stays technically unable to construct an Azure credential; this repository's `lab` build target proves it on every CI run | Standard section 19 |
| Python base image `python:3.14.7-slim-trixie@sha256:51dafde81dbdb6ebde285137a295cf18a47ca95234fe388a343719cb97305b3d`, recorded in `infrastructure/docker/versions.env` with a CI check (the 2026-10-10 pin, historical; the current one is under "Python line" in [section 16](#16-compatibility-considerations)) | CONTRACT-DECISIONS item 20 |
| Container hardening: digest-pinned non-root image everywhere; read-only root, `tmpfs /tmp`, `cap_drop ALL`, `no-new-privileges` where the runtime offers them (the lab host); probes, TLS and a fixed replica count on Container Apps | CONTRACT-DECISIONS item 19 |
| Appliance: one Consumption Container App, `min_replicas 1`, `max_replicas 1`, image by digest; scale-to-zero is a documented owner option | CONTRACT-DECISIONS item 21 |
| Workflows: `runs-on: ubuntu-26.04`, every `uses:` SHA-pinned with a version comment; no `astral-sh/setup-uv`; Docker Hub through the OIDC connection, no long-lived registry token | `conventions-actions.md`, `conventions-publishing.md` |
| `/api/health` is flat (`id`, `version` at top level); error envelope `{ error: { code, message, details? } }` | CONTRACT-DECISIONS items 10, 16 |
| No secrets, tokens, customer inventories or real tenant/subscription ids anywhere, including fixtures | Org policy; R-006 |
| Terraform is planned and validated here; `apply` is an owner step after human review | Org production-access standard |

## 5 Architectural issues

1. **No deliverable, no stack (R-001, T-001).** Everything downstream was blocked on a decision the owner has now made. The plan makes the decision concrete rather than re-opening it.
2. **Engine ownership is inverted at the start.** The AddOn writes the engine first because this repository is empty, which is the opposite of ADR-0028's model. Left alone, two engines with one name would drift (risk CA-RK-3). The adoption step in section 15 closes the inversion within one release.
3. **Three permission planes, one identity.** ARM reads (`Reader`), cost (`Cost Management Reader`) and directory reads (Microsoft Graph) are separate grants (`TODO.md` T-011 note). The appliance takes the first two on one user-assigned identity; Graph is deferred, so the identity-posture criteria stay `unknown` in the appliance as they do in the lab.
4. **The same pane for two editions.** The appliance serves the AddOn's pane UI, which expects an upload route. The appliance removes the upload path and the UI must render the "current assessment" mode from `/api/health` without a code fork (section 7.9).
5. **Scale-to-zero versus an in-memory snapshot.** A Consumption app that scales to zero loses the cached assessment and the first visitor waits for a cold collection. `min_replicas 1` is the default; the trade is documented, not chosen silently.
6. **Governance versus documentation volume.** The four-file model has no destination for ADRs, runbooks or an API contract while the wiki is not writable (R-007). The wiki workaround in the header block is the only sanctioned path; nothing in this plan creates `docs/`.
7. **A permanently red check (R-008).** `qlty check` cannot be a required status until the Cloud-side fault is read. Branch protection (T-006) is sequenced after it, not around it.

## 6 Required refactoring

There is no code to refactor; the work is adoption plus construction, in this order:

| # | Change set | Outcome |
|---|---|---|
| A | Adopt `packages/cloud-assessor-core` from the AddOn tag `v0.1.0` (history preserved with `git subtree add --prefix packages/cloud-assessor-core https://github.com/saulpatinojr/HCW-CloudAssessor_AddOn v0.1.0 --squash` or `git format-patch` on the directory) | One engine, owned here |
| B | Skeleton: `pyproject.toml` (uv workspace), `uv.lock`, `ruff.toml`, `.python-version`, `LICENSE`, `NOTICE`, `CODEOWNERS`, `SECURITY.md`, templates, Dependabot, `ci.yml`, `security.yml` | T-001..T-010, T-013..T-019 closed |
| C | Appliance edition `src/cloud_assessor_appliance/` with collectors, scope allow-list, identity, API, copied pane | T-025, T-026, T-027 (scope half), T-028 (format) |
| D | Core addition: `CostEvidence` model and a `cost-evidence` evaluator kind (additive) so the appliance flips CA-FIN-003/007 and allocation criteria to `observed`; released as core `0.2.0` | First upstream change; the lab passes `evidence=None` and is unaffected |
| E | Dockerfile with the `appliance` target and a `lab` boundary-proof target, `versions.env`, `publish-images.yml`, `publish-core.yml`, `release.yml` | One published image and one wheel per tag; the lab proof built but never pushed |
| F | Terraform `infrastructure/terraform/appliance-azure` | Client-deployable appliance |
| G | `tests/security/test_appliance_boundary.py`, `tests/packaging/` | Boundary proved in both directions |
| H | Governance reconciliation: README table, T-019 allow-list, CHANGELOG entries, TODO/REVIEW status updates | The four-file model survives |

## 7 File-by-file implementation instructions

Each subsection carries the same labelled fields. "Current behavior" is the tree at `44bc95b` unless stated.

### 7.1 `packages/cloud-assessor-core/` (adopted)

- **Current behavior:** absent.
- **Required behavior:** identical to the AddOn's seed at tag `v0.1.0`: `model.py` (`MODEL_VERSION = 1`, frozen pydantic `Resource`, `Criterion`, `Check`, `Finding`, `Scorecard`, `Assessment`), `paths.py`, `ingestion/*`, `catalog/*` with `catalog/{criteria,schema,scoring}.json`, `evaluate/*` (six kinds: `tag-present`, `property-equals`, `property-exists`, `sku-in`, `count-threshold`, `cross-resource`), `score.py`, `report/*`, `redaction.py`. Runtime dependency `pydantic` only; no FastAPI import; no Azure import.
- **Exact code-level change:** none at adoption. After adoption (change set D) add `class CostEvidence(BaseModel)` to `model.py`, `evaluate_cost_evidence(resource, estate, check, evidence)` to `evaluators.py` registered as kind `cost-evidence`, and widen `evaluate(resources, catalog, *, evidence: CostEvidence | None = None) -> list[Finding]` in `engine.py`. Bump the package to `0.2.0`; `MODEL_VERSION` stays `1` because `Resource` is unchanged.
- **Tests:** the seed's unit tests come with it; add `tests/unit/test_cost_evidence.py` (criteria return `unknown` with `evidence=None`, `observed` with evidence; a `pass`/`fail` pair per flipped criterion).
- **Acceptance criteria:** `uv run pytest packages -q` green; `uv run python scripts/check-catalog.py` clean; `tests/packaging` proves the built wheel imports nothing under `azure` and contains no `management.azure.com` string.
- **Priority:** P0. **Dependencies:** AddOn tag `v0.1.0` exists. **Rollback:** `git revert` of the adoption commit; the AddOn keeps its seed until the App releases.

### 7.2 `pyproject.toml`, `uv.lock`, `.python-version`, `ruff.toml`, `Makefile`, `.env.example`

**Historical plan (note added 2026-11-12).** This section is the plan of 2026-10-10, kept as written. Its Python 3.14 settings (`requires-python = ">=3.14.6,<3.15"` and `.python-version` = `3.14.7` below, and the 3.14.7 image the code comment names) are no longer the requirement: since HCW-HybridCloudWorks#1707 the current settings are in "Python line" under [16 Compatibility considerations](#16-compatibility-considerations) (`requires-python = ">=3.15.2,<3.16"`, `.python-version` = `3.15`, the `python:3.15.2-slim-trixie` image by digest).

- **Current behavior:** absent.
- **Required behavior:** uv workspace with two members; appliance package `cloud-assessor-appliance` depending on `cloud-assessor-core` (workspace), `fastapi`, `uvicorn`, `pydantic`; optional extra `azure`; dev group `pytest`, `pytest-cov`, `ruff`, `httpx`, `pip-audit`. Both `pyproject.toml` files declare `requires-python = ">=3.14.6,<3.15"`; `.python-version` = `3.14.7`. `.env.example` lists every `CA_*` key with empty values.
- **Exact code-level change:**

```toml
[project]
name = "cloud-assessor-appliance"
version = "0.1.0"
requires-python = ">=3.14.6,<3.15"   # floor 3.14.6; the image pins 3.14.7; the core's pyproject carries the same range
dependencies = ["cloud-assessor-core", "fastapi==<pin>", "uvicorn==<pin>", "pydantic==<pin>"]  # exact pins at uv add time [VERIFY]
[project.optional-dependencies]
azure = ["azure-identity==<pin>", "azure-mgmt-resourcegraph==<pin>", "azure-mgmt-costmanagement==<pin>"]  # [VERIFY] pins; never in the core
[tool.uv]
workspace = { members = ["packages/cloud-assessor-core"] }
[tool.uv.sources]
cloud-assessor-core = { workspace = true }
```

  The `<pin>` tokens above are a schema, not a pasteable line; the engineer writes the exact versions `uv add` resolves and commits `uv.lock`.

  Two hash-preserving exports of `uv.lock` are committed beside it, because the Docker build (7.10) installs with `pip install --require-hashes` and `uv sync --frozen` reads only `uv.lock`. The AddOn already commits the first of them the same way:

  ```bash
  uv export --format requirements-txt --no-dev --no-emit-project --no-emit-workspace --no-header -o requirements.lock.txt
  uv export --format requirements-txt --no-dev --no-emit-project --no-emit-workspace --no-header --extra azure -o requirements-azure.lock.txt
  ```

  `make lock` runs both; `scripts/check-lockfiles.sh` re-exports to a temporary directory and `diff`s, and CI fails on drift.
- **Tests:** `tests/packaging/test_lockfile.py` asserts no `azure-*`/`msal*` package is reachable from the default dependency set (only from the `azure` extra).
- **Acceptance criteria:** `uv sync` and `uv sync --extra azure` both succeed; `requirements.lock.txt` and `requirements-azure.lock.txt` are committed and `scripts/check-lockfiles.sh` passes; `uv run ruff check .` clean.
- **Priority:** P0. **Dependencies:** 7.1. **Rollback:** delete the files; nothing else references them yet.

### 7.3 `src/cloud_assessor_appliance/edition.py`

- **Current behavior:** absent.
- **Required behavior:** declares the edition and its capabilities; refuses to start as `appliance` unless the Azure extra is importable and `CA_SCOPES` parses. The lab edition's guard (refusal under an identity endpoint) lives in the AddOn's `src/cloud_assessment_lab/edition.py`, not here; this repository ships no lab application.
- **Exact code-level change:**

```python
EDITION = "appliance"
CAPABILITIES = ["scorecard", "findings", "report-markdown", "report-json", "bundle-zip", "live-resource-graph", "live-cost"]
def assert_appliance_ready(env: Mapping[str, str]) -> None:
    if importlib.util.find_spec("azure.identity") is None: raise EditionError("azure extra not installed")
    ScopeAllowlist.from_env(env)  # reads env["CA_SCOPES"]; raises ScopeError on missing, empty or malformed
```

- **Tests:** `tests/unit/test_edition.py`: raises without the extra (monkeypatched `find_spec`), raises on empty `CA_SCOPES`.
- **Acceptance criteria:** `uv run pytest tests/unit/test_edition.py -q` green.
- **Priority:** P1. **Dependencies:** 7.5. **Rollback:** module deletion; `api.py` imports it, so revert together.

### 7.4 `src/cloud_assessor_appliance/identity.py`

- **Current behavior:** absent; T-011 undecided.
- **Required behavior:** one credential factory; managed identity only; any client-secret shaped environment is a startup error, not a fallback.
- **Exact code-level change:**

```python
FORBIDDEN_ENV = ("AZURE_CLIENT_SECRET", "AZURE_CLIENT_CERTIFICATE_PATH", "AZURE_USERNAME", "AZURE_PASSWORD", "AZURE_TENANT_ID")
# AZURE_TENANT_ID is refused on purpose: ManagedIdentityCredential needs only the client id, and a tenant id in the
# environment is the signature of a service-principal login. Section 10 states the same rule.
def build_credential(env: Mapping[str, str]) -> TokenCredential:
    present = [k for k in FORBIDDEN_ENV if env.get(k)]
    if present: raise IdentityError(f"client-secret style variables are refused: {','.join(present)}")
    client_id = env.get("AZURE_CLIENT_ID") or None
    return ManagedIdentityCredential(client_id=client_id) if client_id else DefaultAzureCredential(exclude_interactive_browser_credential=True, exclude_environment_credential=True)
```

  `DefaultAzureCredential` is kept only for local runs under `az login`; `ManagedIdentityCredential` is the production path. Credential objects are never logged; `redaction.scrub()` wraps every exception message that leaves this module.
- **Tests:** `tests/unit/test_identity.py` (forbidden variables raise; `AZURE_CLIENT_ID` selects managed identity; no network).
- **Acceptance criteria:** test green; `grep -r "ClientSecretCredential" src` returns nothing.
- **Priority:** P1. **Dependencies:** 7.2 extra. **Rollback:** module deletion.

### 7.5 `src/cloud_assessor_appliance/collectors/scope.py`

- **Current behavior:** absent (T-027 scope half).
- **Required behavior:** a parsed allow-list of `/subscriptions/<guid>` and `/subscriptions/<guid>/resourceGroups/<name>` entries from `CA_SCOPES` (comma or space separated), enforced before any query; anything outside raises `ScopeError`; no management-group traversal in v1.
- **Exact code-level change:**

```python
@dataclass(frozen=True)
class Scope: subscription_id: str; resource_group: str | None
class ScopeAllowlist:
    @classmethod
    def parse(cls, value: str) -> "ScopeAllowlist": ...   # parses the raw value, e.g. "/subscriptions/<guid>,/subscriptions/<guid>/resourceGroups/rg-app"
    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "ScopeAllowlist":
        return cls.parse(env.get("CA_SCOPES", ""))        # the only place the key name CA_SCOPES is spelled
    def subscriptions(self) -> list[str]
    def kql_filter(self) -> str   # "subscriptionId in ('...')" plus per-RG "resourceGroup =~ '...'" clauses
    def assert_contains(self, resource_id: str) -> None   # ScopeError otherwise
```

- **Tests:** `tests/unit/test_scope.py`: parse both shapes, reject malformed, `kql_filter` output pinned, `assert_contains` rejects a foreign subscription.
- **Acceptance criteria:** every collector calls `assert_contains` or `kql_filter`; a test monkeypatches the ARG client and proves no query runs with an empty allow-list.
- **Priority:** P1. **Dependencies:** none. **Rollback:** module deletion.

### 7.6 `src/cloud_assessor_appliance/collectors/resource_graph.py`

- **Current behavior:** absent (T-025).
- **Required behavior:** one ARG query per refresh, paged, throttling-aware, producing the same row shape the lab parses so the engine sees one `Resource` model.
- **Exact code-level change:**

```python
KQL = ("resources | where subscriptionId in ({subs}) {rg_clause} "
       "| project id,name,type,location,resourceGroup,subscriptionId,tags,properties,sku,identity,kind")
class ResourceGraphCollector:
    def __init__(self, credential, allowlist: ScopeAllowlist, *, page_size: int = 1000, max_rows: int = 50_000): ...
    def collect(self) -> list[Resource]:
        # No per-call scope argument: the query is built from self._allowlist only, so no caller can widen the scope.
        # QueryRequest(subscriptions=self._allowlist.subscriptions, query=KQL, options=QueryRequestOptions(top=page_size, skip_token=token))
        # loop while response.skip_token; on HttpResponseError 429 read Retry-After, sleep min(cap, value), retry up to 5 times
        # rows -> cloud_assessor_core.ingestion.normalize.normalize(rows, "arg-live")
```

  Backoff: exponential with jitter, base 2 s, cap 60 s, five attempts, then `CollectorError` and the previous snapshot stays current. `max_rows` guards memory; exceeding it is a warning in `ingestionWarnings`, not a failure.
- **Tests:** `tests/unit/test_resource_graph.py` with a fake client: two pages joined, `skip_token` honoured, 429 then success, scope filter present in the query text; `collect(scopes=...)` raises `TypeError` (the signature has no scope parameter); the `subscriptions` passed to `QueryRequest` equal the constructor allow-list's.
- **Acceptance criteria:** fake-client tests green; `kql_filter` appears verbatim in the issued query; the only scope source is the constructor's `ScopeAllowlist`, so no code path accepts a subscription outside it.
- **Priority:** P1. **Dependencies:** 7.4, 7.5, R-002 for live validation. **Rollback:** module deletion; the API falls back to `503 no_snapshot`.

### 7.7 `src/cloud_assessor_appliance/collectors/cost_management.py`

- **Current behavior:** absent (T-026).
- **Required behavior:** asynchronous cost input (hourly cache; Cost Management lags by up to a day and throttles aggressively) producing `CostEvidence`, which flips CA-FIN-003 (budgets), CA-FIN-007 (anomaly alerting) and the allocation criteria (CA-FIN-001/002 spend-weighted) from `unknown` to `observed`.
- **Exact code-level change:**

```python
class CostEvidence(BaseModel):   # lives in the core (7.1, change set D)
    scope: str; period_start: date; period_end: date; currency: str; total: float
    by_resource_group: dict[str, float]; by_cost_center_tag: dict[str, float]; untagged_share: float
    budgets: list[BudgetEvidence]; anomaly_alerts: list[str]; as_of: datetime
class CostManagementCollector:
    def __init__(self, credential, allowlist: ScopeAllowlist, *, cache_minutes: int = 60): ...
    async def collect(self) -> CostEvidence | None   # None on throttling or missing role; criteria then stay unknown
```

  Queries: `QueryDefinition(type="ActualCost", timeframe="MonthToDate", dataset grouping by ResourceGroup and by tag costCenter)`; budgets read through the Cost Management alerts list (`alertType == "Budget"`) `[VERIFY]` whether `azure-mgmt-consumption` must be added for budget definitions; anomaly alerts from `alertType == "General"` with `AnomalyDetection` category `[VERIFY]` field names at authoring.
- **Tests:** `tests/unit/test_cost_management.py` with a fake client: query shape pinned, `None` on 429, cache hit within the window.
- **Acceptance criteria:** with evidence, CA-FIN-003/007 report `state: observed`; without, `unknown` with the lab's reason text.
- **Priority:** P1. **Dependencies:** 7.1 change set D, 7.4, `Cost Management Reader`. **Rollback:** feature flag `CA_COST_ENABLED=0` disables the collector; the engine receives `evidence=None`.

### 7.8 `src/cloud_assessor_appliance/api.py` and `__main__.py`

- **Current behavior:** absent.
- **Required behavior:** FastAPI app serving the appliance routes of section 8, a refresh timer every `CA_REFRESH_MINUTES`, the standard headers, the error envelope, and the pane static files; no upload route; no owner tokens (results are public for the scope by owner decision).
- **Exact code-level change:**

```python
def create_app(settings: Settings) -> FastAPI:
    allowlist = ScopeAllowlist.parse(settings.ca_scopes)   # Settings loaded CA_SCOPES from os.environ; equivalent to ScopeAllowlist.from_env(os.environ)
    state = Snapshot()   # assessment, files, as_of, errors; guarded by asyncio.Lock
    @app.get("/api/health")      -> {"ok": True, "id": "cloud-assessment", "version": VERSION, "edition": "appliance",
                                     "capabilities": CAPABILITIES, "asOf": now_iso(), "siteOrigins": settings.site_origins,
                                     "turnstile": {"required": settings.turnstile_required, "siteKey": settings.turnstile_site_key},
                                     "azureConnectivity": "managed-identity", "scope": {"count": len(allowlist.subscriptions())},
                                     "catalog": {"version": catalog.version, "count": len(catalog.criteria)}, "lastRun": state.as_of,
                                     "publicResults": settings.public_results}
    # Release gate: every results route runs require_public_results() first; while CA_PUBLIC_RESULTS is not "true"
    # it answers 403 {"error": {"code": "results_not_public", "message": "Results are not published for this deployment."}}
    @app.get("/api/assessments/current")                       -> 200 assessment document | 403 results_not_public | 503 no_snapshot
    @app.get("/api/assessments/current/report.md")             -> text/markdown, attachment
    @app.get("/api/assessments/current/report.json")           -> application/json
    @app.get("/api/assessments/current/bundle.zip")            -> application/zip, attachment
    @app.post("/api/refresh")                                  -> 202 {"queued": True} | 429 rate_limited | 403 turnstile_failed
    @app.api_route("/api/assessments", methods=["POST"])       -> 405 {"error": {"code": "edition_readonly", "message": "This edition reads its own scope; nothing is uploaded."}}
```

  Headers on every response: `X-Addon-Id: cloud-assessment`, `X-Addon-Version`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on `/api/*`; CSP with `frame-ancestors` from `CA_FRAME_ANCESTORS` (default `'none'`, `X-Frame-Options: DENY` only then). `POST /api/refresh` is bounded globally before it is bounded per client: a global cooldown `CA_REFRESH_COOLDOWN_MINUTES` (default `10`) shared by every client address, checked first (inside the cooldown, which starts when this route queues a run, the route answers `429 rate_limited` with `Retry-After`, whether or not that run is still in progress) and a single-flight lock (a refresh requested while a timer-started collection runs answers `202 {"queued": false, "running": true}` and starts nothing), so callers spread across many addresses can trigger at most one live Resource Graph and cost collection per cooldown. On top of that, the per-client token bucket allows one request per ten minutes per client address (socket peer, or the last `X-Forwarded-For` entry, the one the trusted proxy appended, when `CA_TRUST_PROXY=1`), and Turnstile is verified when `TURNSTILE_SECRET` is set. `__main__.py` runs uvicorn on `0.0.0.0:$PORT`, `proxy_headers=False`, no access log, SIGTERM graceful. Logging goes through the core's `assert_no_visitor_data` writer only.
- **Tests:** `tests/unit/test_api.py` (`httpx` TestClient, collectors faked): health shape and headers, `405 edition_readonly`, `403 results_not_public` on all four results routes with `CA_PUBLIC_RESULTS` unset and `publicResults:false` in health, `200` on them with `CA_PUBLIC_RESULTS=true` once a snapshot exists, `503 no_snapshot` before the first run (regardless of `CA_PUBLIC_RESULTS`), bundle content types, per-client rate limit, global cooldown held across two different client addresses, single-flight `202 running` while a collection is in progress, Turnstile path with a mocked siteverify.
- **Acceptance criteria:** every route in section 8 answers as tabled; `/api/health` under one second with collectors stubbed to hang.
- **Priority:** P1. **Dependencies:** 7.3 to 7.7. **Rollback:** module deletion.

### 7.9 `src/cloud_assessor_appliance/web/`

- **Current behavior:** absent.
- **Required behavior:** the AddOn's `web/{index.html,app.js,styles.css,theme.css}` copied at the same version with a provenance comment (`copied from HCW-CloudAssessor_AddOn v0.1.0 on <date>`), unchanged except for an edition switch: when `/api/health` reports `edition: "appliance"`, the upload section and "Delete my data now" are hidden, the "current assessment" header shows `lastRun` and `scope.count`, and a "Refresh" button posts `/api/refresh`. The `hcw-addon` message bridge stays; the appliance is never framed by the site, but one pane means one test suite.
- **Exact code-level change:** in `app.js`, `const mode = health.edition === "appliance" ? "current" : "upload";` selects which section renders; `fetch("/api/assessments/current")` replaces the upload flow in `current` mode. No vendor names in copy; "Not production" label stays on the lab target only.
- **Tests:** `tests/unit/test_static.py` serves the files and checks no `<input type="password">`; Playwright is CI-only and optional for the appliance.
- **Acceptance criteria:** the appliance renders the current flow from this copy; the AddOn's lab image renders the upload flow from the same file set at the same version; a `git diff --no-index` between the two `web/` directories shows only the edition switch.
- **Priority:** P2. **Dependencies:** 7.8; AddOn `v0.1.0`. **Rollback:** re-copy from the AddOn tag.

### 7.10 `infrastructure/docker/Dockerfile` and `versions.env`

**Historical plan (note added 2026-11-12).** This section is the plan of 2026-10-10, kept as written. Its `python:3.14.7-slim-trixie` base image and the `versions.env` values below are no longer the requirement: since HCW-HybridCloudWorks#1707 the current settings are in "Python line" under [16 Compatibility considerations](#16-compatibility-considerations) (`requires-python = ">=3.15.2,<3.16"`, `.python-version` = `3.15`, the `python:3.15.2-slim-trixie` image by digest).

- **Current behavior:** absent.
- **Required behavior:** one Dockerfile, three stages. `deps` installs `pip install --require-hashes --no-deps -r requirements.lock.txt --prefix /install` plus the two local wheels. `appliance` is the deployed image: adds `requirements-azure.lock.txt`, copies `src/cloud_assessor_appliance` and its `web/`, `CMD ["python","-m","cloud_assessor_appliance"]`, `HEALTHCHECK CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=3).status==200 else 1)"`. `lab` is a boundary-proof build only: it installs the core wheel without the `azure` extra, copies no application, has no HEALTHCHECK, is never pushed and never deployed, and its `CMD` is `["python","-c","import cloud_assessor_core; import importlib.util as u; assert u.find_spec('azure') is None"]`, so running the image at all is the proof. The deployed lab image is `docker.io/hybridcloudworks/hcw-addon-cloud-assessment`, built by `HCW-CloudAssessor_AddOn` from its own `src/cloud_assessment_lab` on the published core; this repository contains no `cloud_assessment_lab` package. Both final stages: base `python:3.14.7-slim-trixie@sha256:51dafde81dbdb6ebde285137a295cf18a47ca95234fe388a343719cb97305b3d`, `apt-get upgrade`, remove `pip`/`ensurepip`/`setuptools`, `USER 10001:10001`, `ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080`. `versions.env` records `PYTHON_IMAGE=python:3.14.7-slim-trixie` and `PYTHON_IMAGE_DIGEST=sha256:51dafde8...`; `scripts/check-versions.sh` fails CI when the Dockerfile and `versions.env` disagree.
- **Tests:** CI image job: build both targets; `docker run --rm hcw-cloud-assessor-lab:dev` must exit zero (the `CMD` assertion passed: the core imports, the SDK is absent); `docker run --rm hcw-cloud-assessor-lab:dev python -c "import azure"` must exit non-zero; `docker run --rm hcw-cloud-assessor-appliance:dev python -c "import azure.identity"` must exit zero; `pip` absent in both; `publish-images.yml` pushes only the `appliance` target.
- **Acceptance criteria:** both builds succeed in CI; the three import checks hold; only the appliance image reaches Docker Hub; Trivy HIGH/CRITICAL (fixed only) clean on the appliance image.
- **Priority:** P1. **Dependencies:** 7.2. **Rollback:** previous digest.

### 7.11 `infrastructure/terraform/appliance-azure/`

- **Current behavior:** absent.
- **Required behavior:** the Container Apps shape of `/home/user/HCW-AzMigrateOrchestrator_App/infrastructure/terraform/appliance-azure/main.tf` and `variables.tf`, copied as the pattern and reduced: keep `azurerm_resource_group`, `azurerm_user_assigned_identity`, `azurerm_role_assignment` (for_each over `var.scope_ids`), `azurerm_log_analytics_workspace` (30 days), `azurerm_container_app_environment`, `azurerm_container_app`; drop the VNet, subnets, private DNS, PostgreSQL, Entra application and worker app. Add a second role assignment for `Cost Management Reader`, a consumption budget with 80 and 100 percent notifications, and an optional custom domain.
- **Exact code-level change:** see section 12 for the resource table and variables.
- **Tests:** `terraform fmt -check`, `terraform validate` in `ci.yml` (`hashicorp/setup-terraform@dfe3c3f87815947d99a8997f908cb6525fc44e9e # v4.0.1`); `tflint` optional.
- **Acceptance criteria:** `terraform -chdir=infrastructure/terraform/appliance-azure validate` clean; a plan with one subscription scope shows two role assignments whose `principal_id` is the user-assigned identity's, one app whose `identity_ids` holds that identity and whose `AZURE_CLIENT_ID` env equals its `client_id`, both probes on `/api/health`, and `min_replicas = 1`, `max_replicas = 1`.
- **Priority:** P2. **Dependencies:** published appliance digest. **Rollback:** previous `image_ref`; `terraform destroy` of the one resource group as the last resort.

### 7.12 `tests/`

- **Current behavior:** absent (T-014).
- **Required behavior:** `tests/unit/` per module above; `tests/security/test_appliance_boundary.py`; `tests/security/test_no_secrets.py` (the AddOn's pattern list over `git ls-files`; `.env.example` has no values; fixtures use only `00000000-0000-0000-0000-000000000001`); `tests/packaging/test_core_wheel.py` (build the wheel, unzip, assert no `azure` import, no Azure endpoint strings, `catalog/*.json` included).
- **Exact code-level change:** `test_appliance_boundary.py` asserts: the core's `pyproject.toml` and the default lockfile set have no `azure-*`/`msal*`; an AST walk of `packages/` finds no `import azure`; `create_app` registers no `POST /api/assessments` handler other than the 405; `build_credential` refuses the forbidden variables; the Dockerfile's `lab` stage does not reference `requirements-azure.lock.txt`.
- **Acceptance criteria:** `uv run pytest -q` green with coverage at or above 85 percent on `src` and `packages`.
- **Priority:** P0 for security and packaging, P1 for the rest. **Dependencies:** each module. **Rollback:** none needed.

### 7.13 `.github/workflows/` and repository files

**Historical plan (note added 2026-11-12).** This section is the plan of 2026-10-10, kept as written except for its version numbers: the Python version and the uv pin in "Exact code-level change" below are kept current (they read `'3.14'` and `uv==0.11.32` in the original plan). The original `python-version: '3.14'` is no longer the requirement: since HCW-HybridCloudWorks#1707 the current settings are in "Python line" under [16 Compatibility considerations](#16-compatibility-considerations) (`requires-python = ">=3.15.2,<3.16"`, `.python-version` = `3.15`, the `python:3.15.2-slim-trixie` image by digest).

- **Current behavior:** no workflows; one issue template.
- **Required behavior:** `ci.yml` (ruff, pytest with coverage, `check-catalog.py`, `check-versions.sh`, `check-docs-governance.py`, packaging test, terraform fmt and validate, image build with the two import checks); `security.yml` (dependency-review, CodeQL `python`, gitleaks, `pip-audit`); `publish-core.yml` (on `v*`: build the wheel, attach to the GitHub Release; PyPI trusted publishing gated on `vars.PYPI_ENABLED == 'true'` `[REVIEW REQUIRED]`); `publish-images.yml` (on `v*`: build both targets, Trivy before push, push the appliance image to Docker Hub through the OIDC connection, attest, print the digest); `release.yml` (creates the Release from the tag and the CHANGELOG section). Plus `dependabot.yml` (pip grouped `azure-*`, github-actions, docker), `CODEOWNERS`, `SECURITY.md`, `PULL_REQUEST_TEMPLATE.md`, `ISSUE_TEMPLATE/{bug_report.md,config.yml}`.
- **Exact code-level change:** every job `runs-on: ubuntu-26.04`; `permissions: contents: read` at the top, elevated per job; Python via `actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0` with `python-version: '3.15'` then `python -m pip install "uv==0.13.8"` and `uv sync --frozen`; Docker steps `docker/setup-buildx-action@f87e5991a6d7451dcb8d9637bfbc97413f497069 # v4.4.1`, `docker/build-push-action@c3c9e263c25d99ce0380d002d59b67737d91b0dc # v7.4.0`, `docker/login-action@dbcb813823bdd20940b903addbd779551569679f # v4.6.0` with `registry: docker.io`, `username: hybridcloudworks`, env `DOCKERHUB_OIDC_CONNECTIONID: ${{ vars.DOCKERHUB_CONNECTION }}`, `DOCKERHUB_OIDC_EXPIREIN: '900'` and no `password` input (from v4.5.0 the action, given `registry: docker.io`, a username and that connection id, requests the job's GitHub ID token itself and exchanges it for a short-lived Docker token, which is why the job needs `id-token: write`; the website's `publish-lab-image.yml` publishes this way today), gated by `if: vars.DOCKERHUB_ENABLED == 'true'`; `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7`; `actions/attest-build-provenance@4d101475d8b20a2381f78447822ac1eab6504dd8 # v4.2.2`; `github/codeql-action/init@4c0873ef8656cb3c50b3f42fb63bc1ade0cfa827 # v4` and `github/codeql-action/analyze@4c0873ef8656cb3c50b3f42fb63bc1ade0cfa827 # v4`, listed separately because Actions expands no wildcard (this is the pin the website's `codeql.yml` runs green with on `main`); `actions/dependency-review-action@a1d282b36b6f3519aa1f3fc636f609c47dddb294 # v5.0.0`. Any other pin is re-verified with `gh api repos/<owner>/<repo>/git/ref/tags/<tag>` before use.
- **Tests:** `tests/unit/test_workflows.py` parses the YAML: every `uses:` has a 40-hex SHA and a version comment; no `ubuntu-latest`; no `DOCKERHUB_TOKEN`.
- **Acceptance criteria:** CI green on the adoption PR; publish workflows skip cleanly while `DOCKERHUB_ENABLED` is unset.
- **Priority:** P0 for `ci.yml`, P1 for the rest. **Dependencies:** 7.2. **Rollback:** workflow deletion.

### 7.14 Governance files: `README.md`, `CHANGELOG.md`, `TODO.md`, `REVIEW.md`, `.gitignore`, `.qlty/qlty.toml`, `LICENSE`, `NOTICE`

- **Current behavior:** as in section 2.
- **Required behavior:** `README.md` documentation table gains the `REFACTOR_APP.md` row and the quick start becomes the commands of section 20; `CHANGELOG.md` `[Unreleased]` records each change set as it lands and the T-006/T-008 settings changes; `TODO.md` statuses move per section 18; `REVIEW.md` records R-001 resolved by owner decision and R-006's proposed classification; `.gitignore` gains `*.pem`, `*.pfx`, `*.publishsettings`, `.azure/`, `assessment-output/`, `.terraform/`, `*.tfstate*`, `*.tfvars` (keep `terraform.tfvars.example`); `.qlty/qlty.toml` enables `ruff` and `bandit` beside `trufflehog`; `LICENSE` is MIT to match the AddOn `[REVIEW REQUIRED]` (R-003); `NOTICE` carries the FinOps Foundation and Microsoft attribution with "not affiliated" `[REVIEW REQUIRED]` (R-005).
- **Tests:** `scripts/check-docs-governance.py` in CI: markdown allowed at the root only for the five named files plus `.github/` platform templates.
- **Acceptance criteria:** governance check green; `README.md` quick start runs as written.
- **Priority:** P1. **Dependencies:** R-003 (decided 2026-10-25: MIT, public), R-005 (decided 2026-12-18: paraphrase and credit, never copy) for the license and notice text. **Rollback:** git revert.

### 7.15 `scripts/`

- **Current behavior:** absent.
- **Required behavior:** `check-catalog.py` (adopted from the AddOn: schema drift and `learnUrl` host allow-list `learn.microsoft.com`, `www.finops.org`), `check-versions.sh` (Dockerfile digest equals `versions.env`), `check-docs-governance.py` (7.14).
- **Acceptance criteria:** each exits non-zero on a deliberately broken input in a unit test.
- **Priority:** P1. **Dependencies:** none. **Rollback:** script deletion.

## 8 Required API changes

The appliance HTTP surface. Error envelope `{ error: { code, message, details? } }` on every failure; headers of section 7.8 on every response.

| Method and path | Auth | Success | Errors |
|---|---|---|---|
| `GET /api/health` | none | 200 flat envelope: `ok, id:"cloud-assessment", version, edition:"appliance", capabilities[], asOf, siteOrigins[], turnstile:{required, siteKey|null}, azureConnectivity:"managed-identity", scope:{count, configured, observed}, catalog:{version,count}, lastRun, lastError, snapshotAgeSeconds, publicResults` | 503 `ok:false` when the catalog failed to load |
| `GET /api/assessments/current` | none; gated by `CA_PUBLIC_RESULTS` | 200 `{assessment, files[], asOf, scope:{count, configured, observed}}` | 403 `results_not_public` while the gate is closed; 503 `no_snapshot` before the first successful run |
| `GET /api/assessments/current/report.md` | none; gated by `CA_PUBLIC_RESULTS` | 200 `text/markdown`, attachment | 403 `results_not_public`; 503 `no_snapshot` |
| `GET /api/assessments/current/report.json` | none; gated by `CA_PUBLIC_RESULTS` | 200 `application/json` | 403 `results_not_public`; 503 `no_snapshot` |
| `GET /api/assessments/current/bundle.zip` | none; gated by `CA_PUBLIC_RESULTS` | 200 `application/zip`, attachment | 403 `results_not_public`; 503 `no_snapshot` |
| `POST /api/refresh` | Turnstile when `TURNSTILE_SECRET` set | 202 `{queued:true, lastRun}`; 202 `{queued:false, running:true, lastRun}` when a timer-started run is in progress (nothing started) | 403 `turnstile_failed`, 429 `rate_limited` (+ `Retry-After`) inside the global cooldown, which starts when this route queues a run and so covers that run while it is in progress, and from the per-client bucket |
| `POST /api/assessments` | n/a | absent | 405 `edition_readonly` |
| `GET /api/catalog` | none | 200 `{version, retrievedOn, count, criteria[]}` (same as the lab) | |
| `OPTIONS *` | none | 204 for an allowed origin | 403 |
| any other `/api/*` | | | 404 `not_found`, 405 `method_not_allowed` |

Differences from the lab API, stated so the shared pane can branch on `edition`: no `POST /api/assessments`, no `DELETE`, no `{id}` paths, no owner tokens, no `GET /api/sample.*`, `azureConnectivity` is `managed-identity` instead of `disabled-by-design`.

## 9 Required data contract changes

Shared contracts live in the core and are versioned there.

| Contract | Version carrier | Shape | Change in this plan |
|---|---|---|---|
| `Resource` | `MODEL_VERSION = 1` | `model_version, id, name, type (lower-cased), location, resource_group, subscription_id, tags, properties, sku, identity, kind, source: SourceRef(format, row)` | None; the live collector emits `source.format = "arg-live"` (a new enum value, additive) |
| `Finding` | catalog `version` | `criterionId, framework, pillar, severity, resourceId, resourceName, resourceType, state: observed|unknown|not-applicable, result: pass|fail|null, evidence:{path, observed, expected}, reason, remediation, learnUrl` | None |
| `Scorecard` | `scoring.json` version | `framework, pillar, weight, observed, pass, fail, unknown, notApplicable, score, coverage`; unknown lowers coverage, never score | None |
| `CostEvidence` | core `0.2.0` | as in 7.7 | New, optional input to `evaluate()`; absent in the lab |
| Check kind `cost-evidence` | catalog `version` | `{kind:"cost-evidence", metric: budgets-present|anomaly-alerts-present|untagged-share, op, value}` | New kind, additive; criteria CA-FIN-003, CA-FIN-007 gain a second check with `anyPass`; CA-FIN-002 gains a spend-weighted variant |
| `Assessment` | `MODEL_VERSION`, `catalog_version` | `id, created_at, model_version, catalog_version, summary, scorecards, findings, unknown_by_design, ingestion_warnings` | Gains `edition` and `scope: {count, subscriptions: [hashed]}`; subscription ids in `report.json` are the client's own data and are not redacted in the report, only in logs (T-012) |

Every `report.json` carries `model_version`, `catalog_version` and the core package version so results can be compared across releases.

## 10 Configuration changes

All values are environment variables; none is a secret except `TURNSTILE_SECRET`, which is optional in the appliance and, when used, comes from a Container Apps secret reference, never a plain value.

| Variable | Edition | Default | Meaning |
|---|---|---|---|
| `CA_SCOPES` | appliance | none (startup refusal) | Allow-list of `/subscriptions/<guid>` or `/subscriptions/<guid>/resourceGroups/<name>`; comma or space separated |
| `AZURE_CLIENT_ID` | appliance | none | Client id of the user-assigned managed identity; Terraform sets it |
| `CA_REFRESH_MINUTES` | appliance | `60` | Timer interval for collection |
| `CA_COST_ENABLED` | appliance | `1` | `0` disables the cost collector; cost criteria stay `unknown` |
| `CA_PUBLIC_RESULTS` | appliance | `false` | Release gate. While not `true`, `/api/assessments/current` and its `report.md`, `report.json` and `bundle.zip` routes answer `403 results_not_public` and `/api/health` reports `publicResults:false`; collection still runs. The owner sets `true` (in the Container App env, through Terraform `var.public_results`) only as a separate owner step, which has not been taken; R-006 (decided 2026-12-18) and the access decision (R-009, decided 2026-10-24) are both recorded in `REVIEW.md`, and that alone does not open results |
| `CA_FRAME_ANCESTORS` | both | `'none'` | CSP `frame-ancestors`; `X-Frame-Options: DENY` only when `'none'` |
| `CA_SITE_ORIGINS` | both | empty | Space-separated origins the pane posts `hcw-addon` messages to; published in `/api/health.siteOrigins` |
| `CA_ALLOWED_ORIGINS` | both | empty | Exact-origin CORS list |
| `CA_TRUST_PROXY` | both | `0` | `1` reads the last `X-Forwarded-For` value (the one the trusted proxy appended) as the client address; never `CF-Connecting-IP` |
| `CA_COLLECT_TIMEOUT_SECONDS` | appliance | `900` | Wall-clock bound on one collection (both collectors); a run past it is abandoned, the previous snapshot stays current, `/api/health` reports `lastError: "timeout"` |
| `CA_TURNSTILE_SITE_KEY` | both | empty | Public widget key, published by health |
| `TURNSTILE_SECRET` | both | empty | Lab: required unless `CA_ALLOW_NO_TURNSTILE=1`; appliance: enables verification on `POST /api/refresh` |
| `CA_RATE_LIMIT_POSTS`, `CA_RATE_LIMIT_WINDOW_MINUTES` | both | `1` / `10` (appliance), `10` / `10` (lab) | Token bucket on anonymous mutating routes |
| `CA_REFRESH_COOLDOWN_MINUTES` | appliance | `10` | Global cooldown on `POST /api/refresh` shared by all client addresses, with a single-flight lock while a collection runs (7.8) |
| `CA_ALLOW_NO_TURNSTILE` | lab | `0` | `1` lets uploads proceed without human verification. Local and test use only (`make dev`, the unit suite); the hosted lab never sets it: the website's `addons` Ansible role passes only the keys in this table's hosted set, and the AddOn logs a `turnstile_disabled` warning at startup when it is on |
| `PORT` | both | `8080` | Listen port |

`.env.example` lists every key with an empty value. No `AZURE_CLIENT_SECRET`, `AZURE_TENANT_ID`, `AZURE_USERNAME`, `AZURE_PASSWORD` or certificate path is read; each is in `FORBIDDEN_ENV` (7.4) and its presence is a startup error. The managed identity needs only `AZURE_CLIENT_ID`.

## 11 Dependency changes

| Package | Where | Version | Note |
|---|---|---|---|
| `pydantic` | core runtime | `>=2.14,<3` (2026-10-18, #15; was an exact pin through `v0.2.0`) | The core's only runtime dependency. A library's exact pin and the adopting app's exact pin can only move in lockstep, so the engine declares a range and the appliance and the AddOn keep their exact pins and hash-locked `uv.lock` |
| `fastapi`, `uvicorn` (no extras), `pydantic` | appliance runtime | exact pins `[VERIFY]` | Same set as the AddOn |
| `azure-identity`, `azure-mgmt-resourcegraph`, `azure-mgmt-costmanagement` | appliance extra `azure` only | exact pins `[VERIFY]` | Never in the core; `azure-mgmt-consumption` added only if budget definitions need it `[VERIFY]` |
| `pytest`, `pytest-cov`, `ruff`, `httpx`, `pip-audit` | dev | exact pins `[VERIFY]` | `httpx` for the test client only |
| `uv` | toolchain | `0.13.8` (since HCW-HybridCloudWorks#1707, 2026-11-13; was `0.13.7`, and `0.11.32` before that) | Installed with `python -m pip install "uv==0.13.8"` in CI |
| Terraform providers | `azurerm ~> 4.0` | `[VERIFY]` at authoring | Copy the constraint from the AzMigrate root; `azuread` is not needed here |

Every dependency is checked against known CVEs by `pip-audit` and `dependency-review` before merge; a finding with a fix available blocks the PR. Dependabot groups `azure-*` into one weekly PR (T-009 note).

## 12 Infrastructure changes

Root `infrastructure/terraform/appliance-azure/`, copied from `/home/user/HCW-AzMigrateOrchestrator_App/infrastructure/terraform/appliance-azure/main.tf` and `variables.tf` and reduced to the resources below. Naming follows the HCW naming convention (`local.group_name` and `local.name` in `main.tf`) with `workload = "ca"` (the names began `hcwca` until 2026-12-26), `environment` set per deployment (`prod` in the examples below), `location = "centralus"`, `location_short = "cus"` `[REVIEW REQUIRED]` region.

| Resource | Name | Settings |
|---|---|---|
| `azurerm_resource_group.app` | `rg-cont-ca-prod-cus` | the seven standard tags, plus `application = "cloud-assessor"` and `component = "appliance"` |
| `azurerm_user_assigned_identity.app` | `id-ca-appliance-prod-cus-01` | |
| `azurerm_role_assignment.reader` | for_each `var.scope_ids` | `role_definition_name = "Reader"`, `principal_id = azurerm_user_assigned_identity.app.principal_id`, `principal_type = "ServicePrincipal"` |
| `azurerm_role_assignment.cost_reader` | for_each `var.scope_ids` | `role_definition_name = "Cost Management Reader"`, same `principal_id` and `principal_type` |
| `azurerm_log_analytics_workspace.app` | `log-ca-appliance-prod-cus-01` | `sku = "PerGB2018"`, `retention_in_days = 30` |
| `azurerm_container_app_environment.app` | `cae-ca-appliance-prod-cus-01` | Consumption (no `infrastructure_subnet_id`; only the "Consumption" profile Azure adds itself) |
| `azurerm_container_app.api` | `ca-ca-appliance-prod-cus-01` | `revision_mode = "Single"`; `identity { type = "UserAssigned", identity_ids = [azurerm_user_assigned_identity.app.id] }`; `ingress { external_enabled = true, target_port = 8080, transport = "http" }` (TLS terminated by the platform); `template { min_replicas = 1, max_replicas = 1 }`; `container { image = var.image_ref, cpu = 0.5, memory = "1Gi" }` with `liveness_probe { transport = "HTTP", path = "/api/health", port = 8080, interval_seconds = 30 }` and `readiness_probe { transport = "HTTP", path = "/api/health", port = 8080 }` (Container Apps ignores the Dockerfile `HEALTHCHECK`); env `CA_SCOPES = join(",", var.scope_ids)`, `AZURE_CLIENT_ID = azurerm_user_assigned_identity.app.client_id`, `CA_REFRESH_MINUTES`, `CA_PUBLIC_RESULTS = tostring(var.public_results)` (default `"false"`), `CA_FRAME_ANCESTORS = "'none'"`, `PORT = "8080"` |
| `azurerm_consumption_budget_resource_group.app` | `budget-ca-appliance-prod-cus-01` | `amount = var.monthly_budget`, `time_grain = "Monthly"`, notifications at 80 and 100 percent `Actual`, `dynamic "notification"` only when `var.alert_emails` is non-empty |
| `azurerm_container_app_custom_domain.app` | optional | created only when `var.custom_domain != ""`; managed certificate `[VERIFY]` provider support at authoring |

Variables: `workload`, `environment`, `location`, `location_short`, `image_ref` (digest form `docker.io/hybridcloudworks/hcw-cloud-assessor-appliance@sha256:...`, no default, so a plan never pulls a floating tag), `scope_ids` (list, no default), `refresh_minutes` (default `60`), `public_results` (bool, default `false`; the owner sets `true` only as a separate step, not yet taken; R-006 and the access decision are both recorded), `monthly_budget` (default `50`), `alert_emails` (list, default `[]`), `custom_domain` (default `""`), `tags`. Outputs: `app_fqdn`, `identity_client_id`, `identity_principal_id`, `resource_group_name`.

Scale-to-zero note (owner option, not the default): setting `min_replicas = 0` saves the idle cost but drops the in-memory snapshot; the first visitor after idle waits for a cold collection (10 to 30 s, longer with cost) `[VERIFY cost]`.

Image publishing: this repository publishes one image. `publish-images.yml` builds both Dockerfile targets, runs the `lab` boundary-proof image as a check, and pushes only `docker.io/hybridcloudworks/hcw-cloud-assessor-appliance:<version>` through the Docker OIDC connection (`conventions-publishing.md`): job permissions `contents: read, id-token: write, attestations: write`; gate `vars.DOCKERHUB_ENABLED == 'true'`; assert `vars.DOCKERHUB_CONNECTION` is a UUID; build, Trivy, push with provenance and SBOM, attest, print the digest in the step summary. Owner steps before the first publish: create the Docker Hub OIDC connection trusting this repository's tag refs, then set `DOCKERHUB_CONNECTION` and `DOCKERHUB_ENABLED` as repository variables. No `DOCKERHUB_USERNAME`/`DOCKERHUB_TOKEN` secrets.

## 13 Security changes

| Control | Implementation | Proof |
|---|---|---|
| Managed identity only | `identity.py` builds `ManagedIdentityCredential(client_id=AZURE_CLIENT_ID)`; forbidden variables refuse startup; no `ClientSecretCredential` import exists | `test_identity.py`; `grep` in CI for `ClientSecretCredential` |
| No client secrets anywhere | `.env.example` empty values; Terraform passes no secret env; `test_no_secrets.py` over `git ls-files`; gitleaks and `trufflehog` in CI; push protection enabled (T-008, recorded in CHANGELOG) | CI |
| Least privilege | `Reader` + `Cost Management Reader` on `var.scope_ids` only; no write SDK packages installed | `test_appliance_boundary.py` package list |
| Scope enforcement | `ScopeAllowlist` applied before any query; `assert_contains` on every resource id returned | `test_scope.py`, `test_resource_graph.py` |
| Redaction at the serialization boundary (T-012) | The core's `assert_no_visitor_data` is the only log writer; `scrub()` on every exception; no uvicorn access log; CI fails if a file matching `assessment-output/` or `*.report.json` is committed | `test_logging_content_free.py` |
| No upload route | `POST /api/assessments` answers `405 edition_readonly`; no multipart or body parsing path exists in the appliance | `test_api.py`, boundary test |
| Appliance boundary | `tests/security/test_appliance_boundary.py` (7.12); image-level: the `lab` boundary-proof target runs its `CMD` assertion and `import azure` fails in it, while `import azure.identity` succeeds in the appliance | CI image job |
| Container hardening | Image (both targets): digest-pinned base, `pip` removed, `USER 10001:10001`, no volumes, `/tmp` the only path the process writes. Lab host (the AddOn's lab image, run by the website's `addons` Ansible role): read-only root, `tmpfs /tmp`, `cap_drop ALL`, `no-new-privileges`, 512m / 256 pids. Container Apps (this appliance): the platform runs the container as the image's non-root user and exposes no security context for a read-only root, capability drops or `no-new-privileges` `[VERIFY]`; the controls it does provide are configured in section 12: HTTP liveness and readiness probes on `/api/health` (the Dockerfile `HEALTHCHECK` is ignored there and kept for local `docker run`), platform-terminated TLS, `min_replicas = max_replicas = 1`, no volumes, no secrets | Dockerfile; `terraform plan` shows the probes, the identity and no volume; the Ansible role for the lab image |
| Results exposure gate | Anonymous live results for the scope are the owner's target state, but the report carries the client's resource ids, so exposure is gated: `CA_PUBLIC_RESULTS` defaults to `false`, the four results routes answer `403 results_not_public` and health reports `publicResults:false` until the owner flips it, a separate step not yet taken (R-006 and the access decision are both recorded); Terraform defaults `var.public_results = false`; `CA_FRAME_ANCESTORS` default `'none'` so nobody else frames the pane | `test_api.py` gate tests; `terraform plan` shows `CA_PUBLIC_RESULTS = "false"` |
| Entra token validation | **Deferred.** The appliance has no authenticated route in v1; adding bearer validation on `/api/refresh` and the report routes is a follow-up this plan proposes as a new `TODO.md` item (T-032) and a new `REVIEW.md` entry (whether results stay anonymous). Neither exists yet; both are added to those files when the plan is executed (7.14) | This section |
| Supply chain | SHA-pinned actions, hash-pinned installs, digest-pinned base image, Trivy before push, provenance attestation, dependency review | CI |

Generated code under this plan requires security review before merge, in particular `identity.py`, `scope.py` and the two collectors.

## 14 Testing requirements

| Tier | Files | Command |
|---|---|---|
| Unit, core | adopted `packages/cloud-assessor-core/tests/` plus `tests/unit/test_cost_evidence.py` | `uv run pytest packages tests/unit -q` |
| Unit, appliance | `tests/unit/{test_edition,test_identity,test_scope,test_resource_graph,test_cost_management,test_api,test_static,test_workflows,test_logging_content_free}.py` | `uv run pytest tests/unit -q` |
| Security | `tests/security/test_appliance_boundary.py`, `tests/security/test_no_secrets.py` | `uv run pytest tests/security -q` |
| Packaging | `tests/packaging/test_core_wheel.py`, `tests/packaging/test_lockfile.py` | `uv run pytest tests/packaging -q` |
| Catalog | `scripts/check-catalog.py` | `uv run python scripts/check-catalog.py` |
| Lint | `ruff.toml` | `uv run ruff check . ; uv run ruff format --check .` |
| Terraform | `infrastructure/terraform/appliance-azure` | `terraform fmt -check -recursive infrastructure/terraform ; terraform -chdir=infrastructure/terraform/appliance-azure validate` |
| Image (CI only) | Dockerfile targets | build both; the `lab` boundary-proof image exits zero on its `CMD` and `import azure` fails in it; `import azure.identity` succeeds in `appliance`; `pip` absent; Trivy on the appliance; only the appliance pushed |
| Live (owner, after R-002) | sandbox subscription with the two roles | `/api/health` shows `scope.count`; `/api/assessments/current` returns findings with `observed` cost criteria |

Coverage gate 85 percent on `src` and `packages`. No test may use a real subscription, tenant or resource id; the fictional subscription `00000000-0000-0000-0000-000000000001` and `hcw-sample-*` names are the only identifiers allowed in fixtures.

## 15 Migration sequence

| Step | Action | Done when |
|---|---|---|
| 1 | AddOn tags `v0.1.0` with `packages/cloud-assessor-core` at `0.1.0` | Tag exists; AddOn CI green |
| 2 | Adopt the core here (change set A); `uv sync`; adopted tests green | PR merged; `CHANGELOG.md` entry |
| 3 | Skeleton, CI, security workflows, license, governance reconciliation (B, H) | `ci.yml` and `security.yml` green; README table lists this file |
| 4 | Appliance edition (C): `edition.py`, `identity.py`, `scope.py`, collectors, `api.py`, copied pane | Unit and security tests green; `405 edition_readonly` proved |
| 5 | Core change set D (`CostEvidence`, `cost-evidence` kind) as core `0.2.0` | `test_cost_evidence.py` green; catalog check clean |
| 6 | Dockerfile and image workflows (E); boundary proved at image level by the `lab` boundary-proof target; only the appliance target is published | CI image job green |
| 7 | Terraform root (F); `validate` and a reviewed `plan` against the owner's sandbox | Plan shows the resource table of section 12 |
| 8 | Release `v0.1.0`: wheel attached, appliance image pushed by digest (after the Docker Hub owner steps) | Digest in the workflow summary |
| 9 | AddOn `core-update.yml` adopts App `v0.1.0`: pins the git-tag dependency, runs tests and e2e, opens the bump PR | AddOn PR merged |
| 10 | AddOn deletes its seed `packages/cloud-assessor-core`; the AddOn's `edition.py` and lab app are unchanged | AddOn CI green against the pinned release; `uv.lock` shows the git source |
| 11 | Owner applies Terraform in the client subscription after human review; live validation (R-002) | `/api/health` answers `edition:"appliance"` on the app FQDN |

Steps 1 to 7 are engineering; 8 needs the Docker Hub variables; 11 needs R-002. Nothing in this sequence touches the website; the website pins only the AddOn's image.

## 16 Compatibility considerations

- **Four-file governance.** This file is the fifth root file until the first release moves it to the wiki `Implementation-Plan` page; `scripts/check-docs-governance.py` allow-lists it by name so the model is enforced, not merely stated.
- **AddOn compatibility is by exact tag pin.** The AddOn never floats on `main`; `core-update.yml` tests each release before adopting it and labels the PR `compatible` or `needs-adaptation`. A core change that breaks the lab is caught in the AddOn's CI, not on the lab host.
- **Model version field.** `MODEL_VERSION = 1` in every `Resource`, `Assessment` and `report.json`; the catalog `version` beside it. Evaluator kinds are only added (`cost-evidence` is the first addition); ids are never reused; a changed criterion bumps its own `version`.
- **One pane, two editions.** The pane branches on `edition` from `/api/health`; no field the lab relies on is removed. The health envelope stays flat and carries the standard's fields; the appliance adds `scope` and `lastRun` as extras the website proxy would ignore if it ever read them (it does not; the appliance is never framed by the site).
- **Python line.** `requires-python = ">=3.15.2,<3.16"` in both packages since 2026-11-14: the owner decided that every HCW Python repository requires the latest stable 3.15 release, 3.15.2 (released 2026-10-25). From HCW-HybridCloudWorks#1707 (2026-11-12) until then it was `>=3.15.0,<3.16`, the HCW floor in that repository's `scripts/version-floors.json` (newest line, at most two patches behind its newest), and before that `>=3.14.6,<3.16`, widened from `<3.15` in 0.3.1 so the wheel installed on the website's Python 3.15.2 base (HCW-HybridCloudWorks#1468). The engine's floor moved with the appliance's rather than staying at 3.14.6: nothing in this repository runs 3.14 any more, so a 3.14 claim in the published wheel would be untested, and its one consumer, the AddOn, now requires `>=3.15.2` as well. The image runs `python:3.15.2-slim-trixie` by digest (`infrastructure/docker/versions.env`), the same pin as the website and the AddOn, and is still moved by hand here. `.python-version` and `make setup` name the line only (`3.15`): CI's `actions/setup-python` hands out the newest 3.15.x it has, so an exact patch would fail whenever the two differ. The pinned uv is 0.13.8 (it was 0.13.7, and before that 0.11.32, which could download only the `3.15.0b4` beta; 0.13.0 is the first uv that can download a finished 3.15, and 0.13.6 the first to offer 3.15.2).
- **Terraform pattern parity.** The root mirrors the AzMigrate appliance root's naming and provider constraints so an operator who knows one can read the other.

## 17 Rollback considerations

| Layer | Rollback | Notes |
|---|---|---|
| Core adoption | `git revert` of the subtree commit | The AddOn keeps its seed until step 10 of section 15 |
| Core `0.2.0` (`cost-evidence`) | Revert; re-release as `0.2.1` without the kind | Catalog entries using the kind are removed in the same commit; the lab is unaffected either way |
| Appliance image | Previous digest in `image_ref`; `terraform plan` then owner `apply` | Minutes |
| Terraform | `terraform destroy` of `rg-cont-ca-prod-cus` as the last resort; role assignments are removed with it | No data to lose; the snapshot is in memory |
| AddOn pin | Revert the `core-update` PR; the previous tag still exists | One PR |
| Governance | Delete this file and the README row; the wiki page holds the content after the first release | |
| Data | None; both editions hold nothing beyond memory | A restart is a purge |

## 18 Prioritized implementation backlog

> **Historical snapshot** (2026-10-10). Several dispositions below have since changed, for example T-006 is done
> and R-004 with T-020 to T-022 were declined on 2026-10-25. `TODO.md` and `REVIEW.md` hold the current status.

Disposition legend: **Instruction** (a section of this file), **Owner decision** (resolved by the 2026-10-09 decisions), **Deferred** (recorded, not in v1), **Stays blocked** (named human still required).

| Item | Title | Disposition | Priority |
|---|---|---|---|
| T-001 | Project skeleton | Instruction 7.2, section 3 | P0 |
| T-002 | LICENSE | Was blocked on R-003; MIT, decided by the owner and recorded 2026-10-25 | P0 |
| T-003 | CODEOWNERS | Instruction 7.13 | P2 |
| T-004 | Extend `.gitignore` | Instruction 7.14 | P2 |
| T-005 | Baseline CI | Instruction 7.13 (`ci.yml`) | P0 |
| T-006 | Branch protection | Stays blocked on R-008; required checks are `ci` and `security` jobs, never `qlty check`; recorded in CHANGELOG when done | P1 |
| T-007 | SECURITY.md | Instruction 7.13 | P2 |
| T-008 | Secret scanning and push protection | Instruction 13 (settings change; recorded in CHANGELOG) | P1 |
| T-009 | Dependabot | Instruction 7.13 (pip grouped `azure-*`, actions, docker) | P2 |
| T-010 | Dependency review and static analysis | Instruction 7.13 (`security.yml`), 7.14 (qlty plugins) | P2 |
| T-011 | Azure credential standard | Owner decision (managed identity only) made concrete in 7.4 and 13 | P0 |
| T-012 | Output redaction and data guard | Instruction 7.1 (adopted `redaction.py`), 13 | P1 |
| T-013 | Lint and format | Instruction 7.2 (`ruff.toml`) | P2 |
| T-014 | Test framework and smoke test | Instruction 7.12, 14; synthetic fixtures are the AddOn's `samples/` | P1 |
| T-015 | pre-commit | Instruction: `.pre-commit-config.yaml` running ruff, ruff-format and gitleaks, identical to CI | P3 |
| T-016 | Markdown link check | Instruction: `lychee` job in `ci.yml` over the five root files, wiki host excluded until T-030 | P3 |
| T-017 | Issue template set | Instruction 7.13 | P3 |
| T-018 | PR template | Instruction 7.13 | P3 |
| T-019 | Documentation governance CI check | Instruction 7.14, 7.15 (allow-list includes `REFACTOR_APP.md`) | P2 |
| T-020 | AzQR spike | Deferred; declined for v1 by the AddOn scope; R-004 stays open | P3 |
| T-021 | Zero Trust Assessment and Prowler spike | Deferred; declined for v1; R-004 stays open | P3 |
| T-022 | Governance Visualizer spike | Deferred; declined for v1; R-004 stays open | P3 |
| T-023 | Criteria catalog | Instruction 7.1 (adopted; `text` is the single replaceable field; `learnUrl` values `[VERIFY]`) | P0 |
| T-024 | Data model | Instruction 7.1 (adopted, `MODEL_VERSION = 1`) | P0 |
| T-025 | Resource collector | Instruction 7.6 | P1 |
| T-026 | Cost collector | Instruction 7.7 | P1 |
| T-027 | Scope enumeration and identity collector | Instruction 7.5 (scope); Graph and RBAC reads deferred, criteria stay `unknown` | P1 / Deferred |
| T-028 | Scoring and report | Instruction 7.1 (adopted); format decided by owner decision (pane plus markdown, JSON, CSV, zip) | P1 |
| T-029 | Wiki bootstrap | Stays blocked on R-007 | P1 |
| T-030 | Wiki page set | Stays blocked on R-007; `Implementation-Plan` added to the proposed page list | P2 |
| T-031 | Mirror issue work | Instruction: standing practice; this plan proposes two new items to add to `TODO.md` at execution, T-032 (Entra token validation on the appliance routes) and T-033 (Microsoft Graph reads for identity-posture criteria); neither is recorded there yet | P3 |
| R-001 | Deliverable format | Owner decision: web pane plus markdown, JSON, CSV and zip bundle; continuous for the appliance, point-in-time for the lab; consumers are client engineers | Resolved |
| R-002 | Azure access | Stays blocked; needed only for live validation (section 15 step 11), not for engineering | P1 |
| R-003 | License | Resolved 2026-10-25: MIT, and the repository is public | Resolved |
| R-004 | Third-party integrations | Stays blocked; spikes deferred, nothing in v1 depends on them | P3 |
| R-005 | Framework content rights | Resolved 2026-12-18 as the owner's working rule: criteria are paraphrased and credited, never copied (single `text` field, attribution in `NOTICE`); no written confirmation from the FinOps Foundation or Microsoft has been obtained | Resolved |
| R-006 | Data classification | Resolved 2026-12-18: "client confidential" (in memory only, no fixtures from real environments, redaction on logs); the results gate stays closed until the owner opens it as a separate step | Resolved |
| R-007 | Wiki not writable | Stays blocked; governance workaround in the header block | P1 |
| R-008 | `qlty check` red | Stays blocked; never a required check until read | P1 |

## 19 Acceptance criteria

| Section | Criterion |
|---|---|
| 3, 7.1 | `packages/cloud-assessor-core` matches the AddOn tag byte for byte at adoption (`git diff --no-index` empty against the AddOn checkout) |
| 7.2 | `uv sync` and `uv sync --extra azure` succeed; `uv.lock` committed; no `azure-*` in the default set |
| 7.3 to 7.5 | Startup refuses without the extra, with empty `CA_SCOPES`, or with any forbidden credential variable; no query runs outside the allow-list |
| 7.6 | Paged collection joins pages, honours `skip_token`, backs off on 429, and normalises to `Resource` with `MODEL_VERSION = 1` |
| 7.7 | With `CostEvidence`, CA-FIN-003 and CA-FIN-007 report `observed`; without it, `unknown` |
| 8 | `GET /api/health` answers the flat envelope with `edition:"appliance"`, `azureConnectivity:"managed-identity"`, `scope.count`, `publicResults`; `POST /api/assessments` answers `405 edition_readonly`; with `CA_PUBLIC_RESULTS` unset every results route answers `403 results_not_public`; with it `true` and a snapshot present they answer 200; before the first successful run they answer `503 no_snapshot` whatever the gate |
| 10 | Every variable in the table is read from the environment and documented in `.env.example` with an empty value |
| 11 | `pip-audit` and `dependency-review` report no fixable vulnerability |
| 12 | `terraform validate` clean; the plan for one subscription shows two role assignments, one app with `min_replicas = 1`, `max_replicas = 1`, a budget with 80 and 100 percent notifications |
| 13 | `uv run pytest tests/security -q` green; the `lab` boundary-proof image exits zero on its `CMD` and `import azure` fails in it; `import azure.identity` succeeds in `appliance`; `publish-images.yml` pushes only `hcw-cloud-assessor-appliance`; with `CA_PUBLIC_RESULTS` unset the report routes answer `403 results_not_public` |
| 14 | `uv run pytest -q` green with coverage at or above 85 percent |
| 15 | After step 10, the AddOn's `uv.lock` resolves `cloud-assessor-core` from `git+https://github.com/saulpatinojr/HCW-CloudAssessor_App@v0.1.0` and its CI is green |
| 16 | `scripts/check-docs-governance.py` passes with exactly five root markdown files |

## 20 Validation commands or procedures

Run from the repository root after the skeleton lands. The commands are PowerShell unless the line above says bash. Success looks like: no output from ruff, a `passed` line from pytest with zero failures, `Success! The configuration is valid.` from Terraform, and the exit-code sentences printed as written.

Toolchain and tests (PowerShell):

```powershell
uv python install 3.15.2; uv sync; uv run ruff check .; uv run pytest -q
```

The same in bash (Git Bash):

```bash
uv python install 3.15.2 && uv sync && uv run ruff check . && uv run pytest -q
```

Security, packaging and catalog (PowerShell):

```powershell
uv run pytest tests/security tests/packaging -q; uv run python scripts/check-catalog.py
```

Terraform (PowerShell; `validate` needs no variables):

```powershell
terraform -chdir=infrastructure/terraform/appliance-azure init -backend=false; terraform -chdir=infrastructure/terraform/appliance-azure validate
```

Terraform plan against the owner's own current subscription, never apply from a session (PowerShell; the subscription id is computed, not typed):

```powershell
$sub = (az account show -o json | ConvertFrom-Json).id; $start = (Get-Date).ToUniversalTime().ToString('yyyy-MM-01') + 'T00:00:00Z'; terraform -chdir=infrastructure/terraform/appliance-azure plan -var ('scope_ids=["/subscriptions/{0}"]' -f $sub) -var "budget_start_date=$start" -var 'image_ref=docker.io/hybridcloudworks/hcw-cloud-assessor-appliance@sha256:0000000000000000000000000000000000000000000000000000000000000000'
```

The all-zero digest above is a syntactically valid placeholder for `plan` only; a real `apply` uses the digest printed by `publish-images.yml`.

Image boundary, both targets (bash; needs a Docker daemon, so CI or the owner's machine):

```bash
docker build -f infrastructure/docker/Dockerfile --target lab -t hcw-cloud-assessor-lab:dev . && docker build -f infrastructure/docker/Dockerfile --target appliance -t hcw-cloud-assessor-appliance:dev .
docker run --rm hcw-cloud-assessor-lab:dev; echo "lab boundary-proof CMD exit code (expected 0): $?"
docker run --rm hcw-cloud-assessor-lab:dev python -c "import azure"; echo "lab import exit code (expected non-zero): $?"
docker run --rm hcw-cloud-assessor-appliance:dev python -c "import azure.identity"; echo "appliance import exit code (expected 0): $?"
```

The same checks in PowerShell:

```powershell
docker run --rm hcw-cloud-assessor-lab:dev; "lab boundary-proof CMD exit code (expected 0): $LASTEXITCODE"
docker run --rm hcw-cloud-assessor-lab:dev python -c "import azure"; "lab import exit code (expected non-zero): $LASTEXITCODE"
docker run --rm hcw-cloud-assessor-appliance:dev python -c "import azure.identity"; "appliance import exit code (expected 0): $LASTEXITCODE"
```

The `hcw-cloud-assessor-lab:dev` tag is a local CI artefact only; the deployed lab image is the AddOn's `docker.io/hybridcloudworks/hcw-addon-cloud-assessment`, checked by the AddOn's own workflow.

Local appliance run against the owner's `az login` session (PowerShell; the scope is computed):

```powershell
$env:CA_SCOPES = "/subscriptions/" + (az account show -o json | ConvertFrom-Json).id; $env:PORT = "8080"; uv run --extra azure python -m cloud_assessor_appliance
```

Then, in a second prompt, `Invoke-RestMethod http://127.0.0.1:8080/api/health | Select-Object edition, azureConnectivity, scope` prints `appliance`, `managed-identity` and the scope count. A `503 no_snapshot` from `/api/assessments/current` during the first minute is the timer still running, not a failure.

Role assignments after an owner `apply` (PowerShell; the principal id is read from the deployed identity):

```powershell
$id = az identity show -g rg-cont-ca-prod-cus -n id-ca-appliance-prod-cus-01 -o json | ConvertFrom-Json; az role assignment list --assignee $id.principalId --all -o json | ConvertFrom-Json | Select-Object roleDefinitionName, scope
```

Expected: two rows per scope, `Reader` and `Cost Management Reader`, and nothing else.

Program check that this file is the only change the program made to this repository. After the merge, the check that holds is a diff from the pre-program head excluding this file (bash):

```bash
cd /home/user/HCW-CloudAssessor_App && git diff --stat 44bc95b..HEAD -- . ':!REFACTOR_APP.md'
```

Expected output: nothing. The authoring-session form, valid only before the commit, is `git status --porcelain` printing exactly `?? REFACTOR_APP.md`.

## 21 Dependencies on AddOn work

| Dependency | What this App needs | Where it comes from |
|---|---|---|
| The seed tag | `HCW-CloudAssessor_AddOn` tag `v0.1.0` with `packages/cloud-assessor-core` at `0.1.0`, its unit tests, `catalog/*.json`, `scripts/check-catalog.py` and `samples/` | AddOn Phase 5 PR |
| `core-update.yml` | The AddOn's workflow that compares the latest App release with its `cloud-assessor-core` git-tag pin, runs `uv lock --upgrade-package cloud-assessor-core`, tests, e2e, and opens a `compatible` or `needs-adaptation` PR; inert until App `v0.1.0` exists | AddOn `.github/workflows/core-update.yml` |
| The shared pane UI | `web/{index.html,app.js,styles.css,theme.css}` with the `hcw-addon` bridge, HCW theme tokens copied with provenance, "Copy report" fallback and no vendor names; copied here at the same version (7.9) | AddOn `web/` |
| The lab edition itself | `src/cloud_assessment_lab` (edition guard with `find_spec("azure"|"msal")` and `IDENTITY_ENDPOINT`/`MSI_ENDPOINT`/`AZURE_CLIENT_SECRET`/`AZURE_FEDERATED_TOKEN_FILE` refusal, store, security, routes) and the Dockerfile that builds `docker.io/hybridcloudworks/hcw-addon-cloud-assessment` on the published core; this repository ships no lab application, only the `lab` boundary-proof build target | AddOn `src/cloud_assessment_lab/`, `infrastructure/docker/Dockerfile` |
| ADR copies | AddOn ADR-0001 (lab edition upload-only, engine seeded and handed upstream), ADR-0003 (lab on the VPS, appliance on Container Apps), ADR-0004 (upstream/downstream) are the written record this repository cannot hold under its governance until the wiki `Decision-Log` exists | AddOn `docs/adr/` |
| Base image pin | `python:3.14.7-slim-trixie@sha256:51dafde8...` shared through each repository's `versions.env` (the 2026-10-10 pin, historical; the current one is under "Python line" in [section 16](#16-compatibility-considerations)) | Website `lab-image/Dockerfile`, AddOn `infrastructure/docker/versions.env` |

The AddOn does not depend on anything here until step 9 of section 15; the website never depends on this repository.

## 22 Open questions and assumptions

Items needing a named human before the step that depends on them:

| Item | Flag | Owner | Blocks |
|---|---|---|---|
| License: MIT to match the AddOn, and a public repository | Decided 2026-10-25 (R-003) | Repository owner | Nothing |
| Framework content usage rights: paraphrased, attributed criteria in code and reports | Decided 2026-12-18 (R-005), as the owner's working rule; no written confirmation from the FinOps Foundation or Microsoft | Repository owner | Nothing |
| Data classification of inputs and outputs: "client confidential" | Decided 2026-12-18 (R-006) | Repository owner | Nothing; flipping `CA_PUBLIC_RESULTS` to `true` is a separate owner step, not yet taken |
| Microsoft Graph permissions for identity-posture criteria | `[REVIEW REQUIRED]` | Azure platform owner | T-027 identity half, proposed T-033 |
| PyPI package name `cloud-assessor-core` and trusted publishing bootstrap | `[REVIEW REQUIRED]` | Repository owner | `publish-core.yml` PyPI step; git-tag pins work without it |
| Container Apps region (`centralus` assumed) | `[REVIEW REQUIRED]` | Owner | Section 12 names |
| Docker Hub OIDC connection and repository variables for this repository | Owner step | Owner | Section 15 step 8 |
| Anonymous appliance results versus Entra token validation (proposed T-032) | Owner decision | Owner | The target state is anonymous live results per the 2026-10-09 decision; R-006 and the access decision (R-009) are both recorded, and `CA_PUBLIC_RESULTS` stays `false` until the owner opens results as a separate step |
| Exact dependency pins, action SHAs beyond the harvested set, Terraform provider versions, `learnUrl` and `retrievedOn` values, budget and anomaly API field names, custom-domain provider support | `[VERIFY]` | Implementing engineer | Each marked line |

Assumptions:

| ID | Assumption | Impact if wrong |
|---|---|---|
| A-1 | The Python intent inferred from `.gitignore` and T-013/T-014 is the owner's intent | The core seed would need a rewrite before adoption; the AddOn is unaffected |
| A-2 | The owner accepts `REFACTOR_APP.md` as a fifth root file until the wiki is writable | Content moves to the wiki page `Implementation-Plan` sooner |
| A-3 | "Same Docker image" means one Dockerfile and engine with two targets and two published images | A single image carrying the Azure SDK would break the lab boundary; not acceptable under the standard |
| A-4 | `Reader` plus `Cost Management Reader` on the scope suffice for the v1 criteria; no Graph | Identity criteria stay `unknown`, which the reports already state |
| A-5 | The base image digest from the website's `lab-image/Dockerfile` is current at build time | Re-pin at build; `check-versions.sh` fails closed on drift |
| A-6 | Budget and anomaly-alert reads are available through `azure-mgmt-costmanagement` without a fourth package | Add `azure-mgmt-consumption` to the extra; the core is unaffected |
| A-7 | Container Apps Consumption with `min_replicas 1` fits the client's cost ceiling; the budget alert is the guard | Owner switches to `min_replicas 0` and accepts the cold refresh |
