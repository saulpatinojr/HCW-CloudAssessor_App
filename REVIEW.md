# Review — Human-Resolvable Blockers

This file records **only** items that an engineer cannot resolve independently. Every item
requires a decision, an approval, an access grant, or external input from a named owner.

Bugs, refactoring, technical debt, tests, and documentation work do not belong here — they
belong in [TODO.md](TODO.md).

**Open blockers: 1** (R-001 resolved by owner decision on 2026-10-09; R-009 added on 2026-10-10 and resolved by owner decision on 2026-10-24; R-003 resolved by owner decision recorded on 2026-10-25; R-004 resolved by owner decision on 2026-10-25, recorded here on 2026-12-20; R-005 and R-006 resolved by owner decision on 2026-12-18; R-007 and R-008 resolved by owner decision on 2026-12-20; R-002 kept open by owner decision on 2026-12-20)

| ID | Blocker | Required owner | Blocks |
|----|---------|----------------|--------|
| R-001 | Assessment deliverable format undefined — **resolved** | Product owner | Nothing (see entry) |
| R-002 | Read-only access to the Azure assessment target not provisioned — **kept open** (owner decision 2026-12-20) | Azure platform owner | Testing the collectors against real Azure responses |
| R-003 | License and visibility — **resolved** (MIT, public) | Repository owner | Nothing (see entry) |
| R-004 | Third-party integration adoption not approved — **resolved** (all three declined) | Repository owner / Legal | Nothing (see entry) |
| R-005 | Benchmark framework content usage rights — **resolved** (working rule: paraphrase and credit, never copy) | Repository owner | Nothing (see entry); no written confirmation from the FinOps Foundation or Microsoft has been obtained |
| R-006 | Assessment output data classification — **resolved** ("client confidential") | Repository owner | Nothing (see entry); opening the results routes is a separate owner step that has not been taken |
| R-007 | GitHub Wiki not writable by automation — **resolved** (the wiki is retired; documentation is on docs.hybridcloudworks.com) | Repository admin | Nothing (see entry); switching the Wikis feature off is an owner step |
| R-008 | qlty — **resolved** (keep qlty and connect it; the CLI now runs in CI) | Repository admin / qlty account owner | Nothing (see entry); connecting Qlty Cloud is an owner step |
| R-009 | Anonymous appliance results versus Entra token validation — **resolved** (option b) | Repository owner, Security | Nothing further from this entry; turning sign-in on is an owner step (see entry); R-006 is decided (2026-12-18), and setting `CA_PUBLIC_RESULTS` to `true` is a separate owner step that has not been taken |

---

## R-001 — Assessment deliverable format is undefined

**Resolved by owner decision (2026-10-09, recorded 2026-10-10).** (a) The deliverable is a web pane plus a markdown
report, JSON, CSV and a zip bundle, produced by the `cloud-assessor-core` engine; (b) consumers are client engineers;
(c) the appliance edition (this repository) runs continuously on a timer against the client's own Azure scope, and the
lab edition (`HCW-CloudAssessor_AddOn`) is point-in-time from an uploaded export. The stack follows: Python 3.15 (3.14 until HCW-HybridCloudWorks#1707), `uv`,
FastAPI, pydantic, one Dockerfile with two targets, Terraform for Azure Container Apps (`REFACTOR_APP.md`, implemented).
The text below is kept as the record of the question.

**Problem**
The repository states what the assessment measures (FinOps Foundation Framework, Azure
Well-Architected Cost Optimization pillar, Zero Trust principles) and where (Azure), but
not what the assessment *is*. It could be a CLI, a scheduled data collector, a report
generator, a dashboard, a set of infrastructure-as-code policy modules, or a consulting
questionnaire with supporting tooling.

The target-platform half of this blocker is **resolved**: the assessment targets Azure
exclusively. AWS, GCP, and OCI are out of scope and are not planned.

**Why it blocks progress**
Language, runtime, dependency manager, packaging, distribution, testing strategy, and CI
design all follow from this decision. Any skeleton committed before it is settled is
likely to be discarded. The repository has been empty of code since creation, so nothing
constrains the choice today.

**Required owner**
Product owner for the assessment offering.

**Required action**
Decide and record: (a) the primary deliverable format, (b) who consumes the output
(internal engineers, client executives, or auditors), and (c) whether the assessment runs
continuously or as a point-in-time engagement.

**Impact if unresolved**
No implementation work can start. All of Phase 1 and everything downstream in `TODO.md`
stays blocked.

**References**
- `README.md` — Overview
- Repository description
- `TODO.md` — T-001, T-020

**Recommended next step**
Historical (the wiki is retired, see R-007): the scope decision is now published on the documentation site's
Assessment scope page (https://docs.hybridcloudworks.com/apps/cloud-assessor/assessment-scope/) and reflected in `README.md`.

---

## R-002 — Read-only access to the Azure assessment target is not provisioned

**Owner decision (2026-12-20): keep this open.** No test subscription has been provisioned yet, and the owner chose to
leave this blocker open rather than close it. Until it is done, the collectors are tested only against made-up sample
data, and the Azure field names they read stay marked `[VERIFY]`. One part of the question is answered: version 1
assesses a subscription or a resource group only, with no management-group traversal (owner decision 2026-12-20,
`TODO.md` T-027). The text below is kept as the record of the question.

**Problem**
No Azure subscription or management group has been designated for development or testing,
and no read-only credentials or workload identity federation have been set up.

**Why it blocks progress**
Collectors cannot be written or verified against real API responses. Mocked fixtures alone
cannot confirm required permissions, API throttling behavior, or resource-shape
assumptions.

**Required owner**
Azure platform owner for the target tenant, plus whoever administers Entra ID app
registrations and federated credentials.

**Required action**
Provision a non-production subscription with the `Reader` role — and `Cost Management
Reader` for cost data, which `Reader` alone does not grant — scoped to the resource types
the assessment reads. Confirm the preferred authentication mechanism (workload identity
federation is preferred over client secrets). Confirm the assessment scope: single
subscription, management group, or whole tenant.

**Impact if unresolved**
Collector work in Phase 5 cannot be validated. Any implementation would be speculative and
would need rework once real access arrives.

**References**
- `README.md` — Configuration
- `TODO.md` — T-011, T-025, T-026, T-027

**Recommended next step**
Request the sandbox subscription. Describe the role assignments and the sign-in set-up on the
Azure access requirements page of the documentation site
(https://docs.hybridcloudworks.com/apps/cloud-assessor/). Never write the real tenant,
subscription or management group identifiers there or in this repository: both are public.

---

## R-003 — License and repository visibility

**Resolved by owner decision (recorded 2026-10-25): MIT, and the repository is public.** The owner confirmed the
interim choice made on 2026-10-10 (an MIT `LICENSE` that matches the lab edition, `HCW-CloudAssessor_AddOn`) and
confirmed that the repository stays public. Consequences:

- **License.** The `LICENSE` file is MIT, `pyproject.toml` carries `license = "MIT"`, and `NOTICE` states the license
  without a review marker. GitHub detects the file as MIT.
- **Visibility.** The repository is public (checked with `gh repo view` on 2026-10-25), so anyone may read, clone and
  contribute under the MIT terms. Nothing in this repository describes it as private or unlicensed any more.
- **What this does not settle.** R-003 never covered R-005 (rights to the benchmark framework content) or R-006 (how
  assessment output is classified). The owner decided both on 2026-12-18 (see their entries). The "Not production"
  labels stay all the same: removing them is a separate owner step that has not been taken. Delivering
  assessments to clients is a separate question from the license of this code, and each client engagement keeps its own
  terms for the results it receives.
- **R-004 unblocked on this point.** License compatibility for a third-party tool is now judged against MIT.

The text below is kept as the record of the question.

**Problem**
Facts checked on 2026-10-24: the repository contains an MIT `LICENSE` file (added on 2026-10-10 as an interim
choice to match the lab edition; `NOTICE` marked it `[REVIEW REQUIRED]` until this decision), GitHub detects it as MIT,
and the repository is **public**. What was missing was the owner's confirmation of the license and of public
visibility.

**Required action (was)**
Confirm MIT (or choose another license, or take the repository back to proprietary and private) and state the
decision.

**References**
- `LICENSE` (MIT) and `NOTICE`; ticket [#31](https://github.com/saulpatinojr/HCW-CloudAssessor_App/issues/31) (documents against reality)
- `TODO.md` — T-002

---

## R-004 — Third-party integration adoption is not approved

**Resolved by owner decision (2026-10-25, recorded 2026-12-20): all three integrations are declined.** Issues
[#1](https://github.com/saulpatinojr/HCW-CloudAssessor_App/issues/1),
[#2](https://github.com/saulpatinojr/HCW-CloudAssessor_App/issues/2) and
[#3](https://github.com/saulpatinojr/HCW-CloudAssessor_App/issues/3) were closed as "not planned" on 2026-10-25 with
the owner's approval (row A5 in
[HCW-HybridCloudWorks#1373](https://github.com/saulpatinojr/HCW-HybridCloudWorks/issues/1373)). No third-party tool is
invoked, vendored, forked or reimplemented, so no license review is needed. The three evaluation spikes in `TODO.md`
(T-020, T-021, T-022) are closed as declined, and no spike was run. Proposing one of these tools again would be a new
decision. The text below is kept as the record of the question.

**Problem**
Three open issues propose integrating existing tools, but none states whether the
integration means invoking the tool, vendoring its code, forking it, or reimplementing its
checks — and no license compatibility review has been done.

| Issue | Proposed integration | Upstream |
|-------|---------------------|----------|
| #1 | Quick Review | `saulpatinojr/Azure-AzQR` |
| #2 | Zero Trust Assessment | `microsoft/zerotrustassessment`, `prowler-cloud/prowler` |
| #3 | Governance Visualizer | `Azure/Azure-Governance-Visualizer-Accelerator` |

The Azure-only scope decision raises the stakes here. All three proposals are Azure or
Microsoft tools, so they are now squarely on target rather than partial fits — the
question is no longer whether they cover the right platform but how much of the assessment
they already implement.

**Why it blocks progress**
Integration mode determines the architecture. Invoking a tool as a subprocess, consuming
it as a library, and reimplementing its rules produce entirely different designs, runtime
dependencies, and licensing obligations. Prowler in particular is Apache-2.0 with a
commercial edition; its terms need review before its output or code is embedded in a
client deliverable. With the scope narrowed to Azure, only Prowler's Azure provider is
relevant, which weakens the case for taking on a large multi-cloud dependency.

**Required owner**
Repository owner for the architectural decision; legal for license compatibility.

**Required action**
For each of the three integrations, decide adopt / invoke / reimplement / decline, and
confirm license compatibility with the decision made in R-003.

**Impact if unresolved**
Phase 5 evaluation spikes can proceed, but no integration can be committed. Building
against the wrong integration mode would mean rewriting the collector layer.

**References**
- Issues #1, #2, #3
- `TODO.md` — T-020, T-021, T-022

**Recommended next step**
Timebox one evaluation spike per issue (tracked in `TODO.md`), then hold a single decision
review covering all three at once.

---

## R-005 — Benchmark framework content usage rights are unconfirmed

**Resolved by owner decision (2026-12-18), as a working rule: paraphrase and credit, never copy.** The assessment
criteria come from two published frameworks (sets of recommended practices): the FinOps Foundation Framework and the
Microsoft Azure Well-Architected Framework. The owner decided how this project uses that material:

- **The rule.** Each criterion is paraphrased (written in this project's own words) and credited to its source. The
  frameworks' own text is never copied word for word, in code, in documentation or in a report.
- **This is how the catalog is already written.** In the criteria catalog
  (`packages/cloud-assessor-core/catalog/criteria.json`) the `text` field of each criterion is a paraphrase, and each
  criterion names its source with a reference link and the date the link was read (`retrievedOn`). `NOTICE` carries
  the credit, the trademark lines and the statement that this project is not affiliated with either organization.
  Nothing in the catalog had to change for this decision.
- **What the owner has not done.** The owner has **not** obtained written confirmation from the FinOps Foundation or
  from Microsoft that this use is permitted. The rule is the owner's own decision on how the project uses the
  material, not a permission granted by either organization. If either organization later states different terms,
  this entry is reopened.
- **What this does not change.** Every criterion's reference link stays marked `[VERIFY]` (`verify: true`) until the
  owner confirms it; that is a separate check of each link, not part of this decision. The "Not production" labels
  also stay: removing them is a separate owner step that has not been taken.

The original entry is kept below as the record of the question.

**Problem**
The assessment benchmarks against the FinOps Foundation Framework and the Azure
Well-Architected Framework Cost Optimization pillar. It is not established whether the
project may reproduce those frameworks' criteria text, maturity definitions, or scoring
rubrics in code, in the wiki, or in client-facing reports.

**Why it blocks progress**
If verbatim reproduction is not permitted, criteria must be paraphrased and attributed,
which changes the data model, the report templates, and the wiki content. Discovering this
after the criteria catalog is built means reworking every check.

**Required owner**
Legal, with input from whoever holds the organization's FinOps Foundation membership.

**Required action**
Confirm the permitted use of FinOps Foundation Framework and Microsoft Well-Architected
Framework material in an internal tool and in client deliverables, including any required
attribution or trademark notice.

**Impact if unresolved**
The criteria catalog cannot be authored safely, blocking the core of the assessment.

**References**
- `README.md` — Overview
- `TODO.md` — T-023

**Recommended next step**
Historical (the wiki is retired, see R-007): the attribution rules now live on the documentation site's Decision log
(https://docs.hybridcloudworks.com/apps/cloud-assessor/decision-log/).

---

## R-006 — Assessment output data classification is undecided

**Resolved by owner decision (2026-12-18): assessment inputs and outputs are classified "client confidential".**
A data classification is a label that says how carefully a kind of data must be handled; "client confidential" means
the data belongs to the client and is shown only to people the client allows. The owner confirmed the classification
proposed on 2026-10-10, which is the next paragraph, kept as written. Its handling rules are now the decided rules:
the data is held in memory only, no fixture (a sample file a test reads) is ever captured from a real environment,
logs carry counts and codes only, and subscription ids are hashed in the report's `scope.subscriptions` list.

- **What this does not change.** The results routes still answer `403 results_not_public`: `CA_PUBLIC_RESULTS` and
  Terraform's `var.public_results` both stay `false`. Setting them to `true` is a separate owner step that has not
  been taken, and it also needs sign-in turned on (R-009). The "Not production" labels stay too, for the same reason:
  removing them is the owner's own step, not a consequence of this decision.

The proposal the owner confirmed, and the original entry, are kept below as the record of the question.

**Proposed classification (2026-10-10; confirmed by the owner on 2026-12-18):** "client confidential". Inputs
(the live inventory and cost evidence) and outputs (`report.json`, `findings.csv`, the bundle) carry the client's
resource ids and spend and are held in memory only, replaced on every refresh and lost on restart; no fixture is ever
captured from a real environment (samples use subscription `00000000-0000-0000-0000-000000000001` and `hcw-sample-*`
names, enforced by `tests/security/test_no_secrets.py`); logs carry counts and codes only (`redaction.py`); subscription
ids appear hashed in `report.json` (`scope.subscriptions`) and unredacted only in the resource ids the report is about.
The appliance's results routes answer `403 results_not_public` (`CA_PUBLIC_RESULTS=false`, Terraform
`var.public_results = false`); the owner's confirmation did not change that (see above).

**Problem**
Assessment runs will capture cloud resource inventory, configuration, identity posture,
and cost data. There is no decision on how that output is classified, where it may be
stored, how long it is retained, or whether sample or fixture data derived from real
environments may be committed to this repository.

**Why it blocks progress**
The answer determines whether test fixtures can be committed, whether results may be
written to the repository or to a CI artifact store, what redaction is required before a
report leaves the tool, and whether the repository can ever become public.

**Required owner**
Security and compliance owner, with the client-engagement owner where client environments
are assessed.

**Required action**
Assign a data classification to assessment inputs and outputs, and state the retention
location, retention period, and redaction requirements. Explicitly state whether
real-environment-derived fixtures may be committed.

**Impact if unresolved**
Test data strategy is blocked, CI artifact handling is blocked, and there is a real risk of
committing customer-identifying infrastructure detail before a rule exists to prevent it.

**References**
- `TODO.md` — T-012, T-014

**Recommended next step**
Get a written classification decision before the first collector writes output to disk.

---

## R-007 — GitHub Wiki is enabled but not writable by automation

**Resolved by owner decision (2026-12-20): the wiki is retired.** In the owner's words: "the wiki does not exist
anymore and /docs should not [hold] documentation; update https://docs.hybridcloudworks.com/". So nothing needs to
write to the wiki any more. Long-form documentation for this App lives on the HCW documentation site, in its Cloud
Assessor App section, https://docs.hybridcloudworks.com/apps/cloud-assessor/. That site is built from the `docs/`
folder of the website repository `saulpatinojr/HCW-HybridCloudWorks`, so a page there is changed by a normal pull
request in that repository (folder `docs/apps/cloud-assessor/`), which a cloud session can do. This repository still
never has a `docs/` folder (`scripts/check-docs-governance.py`). `CLAUDE.md`, `README.md`, `.github/CONTRIBUTING.md`,
the pull request template and `TODO.md` (T-029, T-030) now point to the site.

**One owner step is left:** the Wikis feature is still switched on in the repository's settings, and a cloud session
cannot change that. The owner switches it off at Settings > General > Features > untick **Wikis**
(https://github.com/saulpatinojr/HCW-CloudAssessor_App/settings). Switching it off hides the old default `Home` page;
nothing on it is needed. The text below is kept as the record of the question.

**Earlier update (before the retirement above):** the wiki's `Home` page existed (wiki commit `2a67973`, 2026-08-06), so the wiki has a git
remote: `HCW-CloudAssessor_App.wiki.git`. The older address, `Work-Complete_Cloud_Assessment.wiki.git`, came from the
repository's earlier name and is replaced below. What is still blocked: cloud sessions (Claude Code on the web) still cannot
push to the wiki, so a cloud session cannot add or change wiki pages.

**Problem**
The wiki is enabled on the repository, but the credentials available to automation in this
environment cannot push to `HCW-CloudAssessor_App.wiki.git`. GitHub does not
expose wiki content through its REST or GraphQL API, so the wiki can only be written by an
authenticated git push or through the web UI.

**Why it blocks progress**
The documentation model directs all long-form documentation to the wiki. Until the wiki is
writable, architecture, design, runbook, and research content has nowhere sanctioned to
live, and contributors are pushed toward re-adding stray markdown files to the repository.

**Required owner**
Repository administrator.

**Required action**
Either create the wiki pages manually from the proposals in `TODO.md` Phase 6, or grant
push access to `HCW-CloudAssessor_App.wiki.git` for the automation identity so
pages can be created and maintained programmatically. Note that a wiki must have at least
one page created through the web UI before its git remote is clonable.

**Impact if unresolved**
Documentation sprawl returns. The four-file model holds only if there is a working
destination for everything the four files exclude.

**References**
- Repository settings — wiki enabled
- `TODO.md` — T-029, T-030

**Recommended next step**
Create the wiki `Home` page through the web UI, then decide whether automation needs push
access for ongoing maintenance.

---

## R-008 — qlty: keep it, and connect it

**Resolved by owner decision (2026-12-20): keep qlty and connect it.** In the owner's words: "why would it not be
connected? connect and enable." qlty is a code-quality tool. It has two parts: a command-line program (the qlty CLI)
that runs linters with the settings in `.qlty/qlty.toml`, and a website, Qlty Cloud (https://qlty.sh), that runs the
same check through a GitHub App and posts a status on each commit.

**What the repository now does.** A new `qlty` job in `.github/workflows/ci.yml` runs the qlty CLI on every pull
request, so the result can be read in the job's log by anyone, without a qlty.sh login. It installs one pinned qlty
release (0.682.1) and checks its SHA-256 digest before running it, and it uses `.qlty/qlty.toml` (trufflehog for
secrets, ruff, and bandit for security patterns in Python).

- On a pull request it checks only what the pull request changed (`qlty check --upstream origin/<base>`) and
  fails on a new finding.
- On a push to `main`, and when run by hand, it checks every file (`qlty check --all`) and prints every finding, but
  does not fail (`--no-fail`). Today that full run reports 11 findings, listed in `TODO.md` T-010, to be looked at one
  by one.
- `.qlty/qlty.toml` now tells bandit to skip the test folders: 1,249 of its 1,260 findings on 2026-12-20 were there,
  nearly all of them `assert` lines, which is how pytest tests are written.
- It is **not a required check**. It may be made one later, once the 11 findings are dealt with and the job has run
  cleanly for a while; that would be a change to the "Protect main" ruleset (`TODO.md` T-006).

**What changed on the Cloud side.** The old Qlty Cloud status (`qlty check`, "Build errored") stopped appearing on
commits. Why was not checked (the Qlty GitHub App may have been removed, or the Qlty Cloud project deleted). The problem
this entry used to describe (a red status whose log only a qlty.sh account holder could read) is therefore gone.

**One owner step is left: connect Qlty Cloud.** Only the owner's own accounts can do this (source:
https://docs.qlty.sh/cloud/quickstart):

1. Open https://qlty.sh and sign in with GitHub.
2. Choose **Add a GitHub Installation**, pick the `saulpatinojr` account, and give it access to the
   `HCW-CloudAssessor_App` repository.
3. Choose **Add Project** and pick `HCW-CloudAssessor_App`.

When it worked, Qlty Cloud analyses the default branch, and a qlty status appears on the next pull request. Qlty Cloud
reads the same `.qlty/qlty.toml` unless analysis settings are changed on the Cloud side (the CI job ignores those:
`QLTY_NO_CLOUD_CONFIG`), so it should report what the CI job reports. If the new Cloud status errors, the CI
job's log is the place to compare against.

**History.** Before 2026-12-20 this entry recorded that the Qlty Cloud status reported "Build errored" on every
commit, that the log could not be read without a qlty.sh login, and that the CLI passed locally (`qlty check --all`
and `qlty check --upstream main` both reported no issues at the time). References: the
`qlty check` status on PR #4 (commits `92c097d` and `3dca07e`); https://docs.qlty.sh/cloud/troubleshooting.

---

## R-009 — Anonymous appliance results versus Entra token validation

**Resolved by owner decision (2026-10-24): option (b), results must be authenticated.** The owner took the recommended
option. Consequences, all recorded here because this repository has no separate ADR folder (the documentation model
allows only the root files):

- **Decision.** Every appliance route except `GET /api/health` requires a Microsoft Entra ID access token. The agent
  built the validation (`TODO.md` T-032, done in the pull request that records this) before any client deployment.
- **The gate stays.** `CA_PUBLIC_RESULTS` is unchanged and stays `false` by default. Sign-in is an additional lock,
  not a replacement: with a valid token and the gate off the results routes still answer `403 results_not_public`.
  As a safeguard, `CA_PUBLIC_RESULTS=true` now refuses to start unless sign-in is also enabled.
- **Design.** `src/cloud_assessor_appliance/security/entra.py`. PyJWT with the `crypto` extra, pinned exactly, in the
  appliance-only `azure` extra (never the default dependency set, never the engine package). Signature checked against
  the tenant's public signing keys (JWKS) with RS256 only; `iss` (v2.0 and v1.0 forms for the configured tenant), `aud`,
  `exp`, `nbf` (both required, declared clock skew, default 60 seconds, at most 300) and `tid` are checked; the token
  must carry an app role (`roles`) or delegated scope (`scp`) named in `CA_AUTH_REQUIRED_ROLES` /
  `CA_AUTH_REQUIRED_SCOPES` (defaults: the role `Assessment.Read` and the scope `access_as_user`, which differ because
  Entra needs unique values across roles and scopes). Every failure is `401 unauthorized` with
  `WWW-Authenticate: Bearer` and the usual error envelope; logs carry a status and a number, never a token or a claim.
  Off by default (`CA_AUTH_ENABLED=false`, the behaviour of the previous release); enabled without a tenant, audience
  or authority host, the appliance refuses to start. The authority host is a setting, not a literal, so the existing
  boundary test that forbids Azure endpoint strings in `src/` is untouched.
- **Needs the owner's confirmation** (choices the agent made; each is one setting or one line to change): (1) the pane
  and the static files also need a token, because "every route except health" was taken literally (changed 2026-12-26,
  when the owner asked for the page to sign people in: with `CA_AUTH_CLIENT_ID` set, the page's five files and
  `GET /api/sign-in` load without a token; every result, the catalog and refresh still need one); (2) the default required role
  `Assessment.Read` and scope `access_as_user`; (3) the 60-second clock skew; (4) the JWKS outage answers `401`, not `503`.
- **R-006 (decided 2026-12-18).** When this entry was resolved, R-006 was still open. The owner has since decided it:
  results are labelled "client confidential". `CA_PUBLIC_RESULTS` stays `false`; setting it to `true` is a separate
  owner step that has not been taken. Not changed by this entry.
- **Owner steps before turning sign-in on** are in the pull request and in `README.md` (Sign-in). Terraform plumbing
  (the `CA_AUTH_*` values, an `azuread_application` with the `Assessment.Read` role and the `access_as_user` scope, and a plan that refuses
  an internet-reachable appliance without sign-in) was added for ticket CA-3; nothing was applied.
- **Not tested:** against a real Entra tenant. Tests use a locally generated key pair and a local JWKS. The
  owner's real-tenant runbook is in `README.md` (Sign-in); ticket CA-3 stays open until it has been run.
- **Override.** `dangerously_allow_unauthenticated_external_ingress` exists so that an owner can publish an
  unauthenticated appliance knowingly. Using it is a decision to record here first.

The original entry is kept below as the record of the question.

**Problem**
The owner's 2026-10-09 decision names "anonymous live results, no visitor credential" as the appliance's target
state. The current assessment of a client's scope carries that client's resource ids, configuration and spend, so an
anonymous results route on a public FQDN is an exposure decision, not a defaulting one. `REFACTOR_APP.md` (section 13)
therefore ships the appliance with a release gate: `CA_PUBLIC_RESULTS` defaults to `false`, the four results routes
answer `403 results_not_public`, `/api/health` reports `publicResults:false`, and Terraform defaults
`var.public_results = false`. Collection still runs. The alternative is Entra token validation on the five mutating and
results routes (proposed `TODO.md` T-032), which keeps results private to the client's tenant without a gate.

**Why it blocks progress**
Nobody can read a live result from a deployed appliance until the owner chooses: flip the gate (anonymous, as
decided) or fund T-032 (authenticated). Either is a one-line Terraform change or a backlog item, but the choice is the
owner's and depends on R-006.

**Required owner**
Repository owner, with the security and compliance owner of R-006.

**Required action**
Record one of: (a) anonymous results are acceptable for the deployment's audience and network position, and
`var.public_results` may be set `true`; (b) results must be authenticated, so T-032 is scheduled before any client
deployment and the gate stays closed until it lands; (c) results stay closed and are read only from the container's
bundle by an operator.

**Impact if unresolved**
The appliance deploys and collects but serves nothing beyond `/api/health` and `/api/catalog`.

**References**
- `REFACTOR_APP.md` — sections 8, 10, 13, 22
- `TODO.md` — T-032
- `src/cloud_assessor_appliance/api.py` — `_current()`; `infrastructure/terraform/appliance-azure/variables.tf` — `public_results`

**Recommended next step**
Decide (a) or (b) together with R-006, in one sitting; record the answer here and flip `var.public_results` in the
same pull request if (a).
