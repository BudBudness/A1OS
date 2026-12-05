# A1OS Canonical Control Plane — Staging Provisioning Approval Packet

**Status:** READY FOR OWNER DECISIONS; NOT APPROVED TO PROVISION  
**Prepared:** 2026-12-06  
**Repository:** `BudBudness/A1OS`  
**Branch:** `engineering/canonical-platform-reconciliation`  
**Scope:** Canonical engineering control plane only

This packet converts `STAGING_ENVIRONMENT_SPEC.md` into an execution-ready decision and acceptance record. It does not create resources, grant permissions, authorize spend, configure DNS, or authorize deployment.

## 1. Decision baseline

| Item | Current decision/evidence |
|---|---|
| Cloudflare account boundary | Same-account isolation approved by owner on 2026-11-06 |
| Account | `d9be8d8a7f91cb703d7c6210ef413c6a` (Eddie Billions) |
| Production resources excluded | Worker `pyonglive-api`; D1 `pyonglive-db`; R2 `pyonglive-assets` |
| Initial staging resources | One dedicated Worker, one dedicated D1 database, one private R2 bucket |
| Optional products | KV, Stream, Queues, Durable Objects, Workflows, Pages and all other products excluded initially |
| Data | Synthetic fixtures only |
| Access | Private/restricted; no custom DNS by default |
| Deployment | Dedicated staging CI environment and staging-only identity; never use the human Super Administrator session for routine CI |
| Production release | Separate gate and approval; staging acceptance does not authorize production promotion |

The same-account decision resolves the account-boundary question only. It is not approval to provision, spend, change permissions, or expose a service.

## 2. Proposed resource names and registry contract

Names below are proposals, not existing resources. Confirm uniqueness before creation.

| Resource | Proposed logical name | Registry value before creation |
|---|---|---|
| Worker | `a1os-cp-staging` | Exact script ID/name and deployment environment |
| D1 | `a1os-cp-staging-db` | Exact database UUID |
| R2 | `a1os-cp-staging-objects` | Exact bucket name and private-access confirmation |
| KV | Not provisioned | Must remain absent unless separately justified and approved |

The registry entry must be committed before provisioning and must include:
- Environment key, owning service, purpose, data classification and expiry/review date.
- Exact account ID, resource names and provider-returned IDs. No wildcards or inferred IDs.
- Worker-to-D1/R2 binding map; no production IDs permitted.
- Named accountable resource owner and a different, named independent approver.
- Staging deployment principal, exact granted permissions, CI environment and secret names (never secret values).
- Hostname/access boundary; default is no custom hostname and no production-zone route.
- Numeric spend cap, per-product usage ceilings, alert recipients, suspension procedure and limitations.
- Synthetic-data rules, retention, backup/restore procedure, rollback artifact and cleanup allowlist.
- Provisioning approval reference, source commit SHA, deployment record and independent acceptance evidence.

**Fail-closed rule:** deployment is denied if account ID, resource ID, environment, binding, identity, hostname, approval or cost policy is missing, wildcarded, inconsistent, or classified as production.

## 3. Cost controls — verified provider limitations

Cloudflare documentation checked 2026-12-06:

- Cloudflare's Billable Usage dashboard and account budget alerts are for eligible Pay-as-you-go accounts; budget alerts are informational and cover account-wide usage-based spend, not a staging-only budget. Fixed subscription fees are not included in the usage dashboard. See [Billable Usage](https://developers.cloudflare.com/billing/manage/billable-usage/) and [Budget alerts](https://developers.cloudflare.com/billing/manage/budget-alerts/).
- Current documented spend limits cover Workers and Durable Objects. Workers limits are account-wide, not scoped to one Worker, and can block supported operations for other Workers in the account. They do not include R2 or other products, and metering/enforcement delays mean the limit is not a guaranteed invoice ceiling. Do not enable a Workers usage-block limit until its impact on existing production Worker workloads is explicitly assessed and approved. See [Spending limits and alerts](https://developers.cloudflare.com/billing/manage/spend-management/).
- R2 and D1 usage require separate measurement and budget controls; do not assume Cloudflare's Workers spend limit caps them. Current product pricing/allowances must be checked against the actual account plan before provisioning. See [Usage-based billing](https://developers.cloudflare.com/billing/understand/usage-based-billing/), [D1 pricing](https://developers.cloudflare.com/d1/platform/pricing/), and [Workers pricing](https://developers.cloudflare.com/workers/platform/pricing/).

### Required cost decision record

| Control | Required decision | Current state |
|---|---|---|
| Account plan / billing model | Confirm actual plan and Pay-as-you-go eligibility | UNKNOWN |
| Monthly staging spend cap | Numeric amount + currency + billing period | NOT SET |
| Worker usage ceiling | Requests and CPU ceiling, with account-wide side effects assessed | NOT SET |
| D1 ceiling | Rows read/written, storage and database count | NOT SET |
| R2 ceiling | Storage, Class A/B operations, transfer and object count | NOT SET |
| Budget alerts | 50%, 80%, 100% thresholds and recipient list | NOT CONFIGURED |
| Staging-specific suspension | Tested control that stops staging traffic without affecting production | NOT DESIGNED/TESTED |
| Fixed subscriptions | Include any fixed subscription fees in owner budget outside usage-only alerts | NOT ASSESSED |
| Retention | Numeric days for data, objects, backups and logs | NOT SET |

**Important:** Cloudflare's account-wide budget alerts cannot prove staging-only spend. A1OS must maintain a staging-specific usage/cost ledger or equivalent measurement. At 80%, pause nonessential test load; at 100%, stop staging traffic/deployments using a tested staging-only control. If no staging-only suspension can be proven, do not claim a hard spend cap or mark the environment operational.

## 4. Identity and permission plan

1. Keep the existing human OAuth/Super Administrator identity for read-only inspection and owner actions only.
2. Identify the supported Cloudflare deployment principal for CI and verify whether resource-scoped permissions are available for the required Worker, D1 and R2 operations.
3. Grant only the minimum permissions required for the exact registered staging resources. Do not grant production-zone, billing, account-administration, Access-revocation or unrelated product permissions.
4. Store credentials in protected GitHub environment secrets. Record secret names and rotation owner only; never values.
5. Prove staging write access only after the staging resources are registered and provisioning approval is recorded. Do not use existing PyongLive resources as a write-test target.
6. If Cloudflare cannot scope permissions narrowly enough to avoid production impact, stop and obtain explicit owner/security approval or redesign.

## 5. Provisioning runbook — gated sequence

No step below is authorized by this packet alone.

1. Complete all owner decisions in section 8 and obtain explicit provisioning approval.
2. Verify account plan, current entitlements, product limits, pricing, billing controls and recipient delivery. Save dated evidence.
3. Commit the staging registry entry with exact intended resource names, owner, approver, cost limits, access model and cleanup policy.
4. Create dedicated D1 and private R2 resources. Capture returned IDs and verify account ownership and private configuration.
5. Create the dedicated staging Worker and bind only the registered staging D1/R2 IDs. No custom domain or production route.
6. Configure a separate GitHub staging environment and dedicated deployment identity. Validate least-privilege scope before any CI deployment.
7. Deploy an immutable artifact from an approved commit. Record commit SHA, configuration digest, resource IDs, identity, approver and workflow run.
8. Run the acceptance suite in section 6. A failed gate blocks operational status and production promotion.

Abort before mutation if any target ID, owner, permission, plan/limit, cost cap, alert recipient, isolation assertion or approval is unresolved.

## 6. Independent acceptance matrix

| Gate | Required evidence | Pass condition |
|---|---|---|
| Identity | Account ID, principal identity, granted scopes and audited staging-only write test | No human-admin CI credential; no production permissions |
| Resource isolation | Provider-returned Worker/D1/R2 IDs and binding inspection | Every binding matches registry; production IDs rejected |
| Credential isolation | Secret-name inventory and runtime/CI access test | No production secret available to staging |
| Application | Smoke, integration, auth-denial, invalid-input and failure-path tests | All pass on synthetic fixtures |
| Cost | Plan/rate evidence, numeric caps, alert delivery at 50/80/100%, usage ledger and suspension drill | Limits are measurable; staging suspension does not affect production |
| Recovery | D1 backup/restore, R2 object recovery, prior Worker artifact redeploy | Restored data and prior artifact independently verified |
| Auditability | Approval, commit, config digest, IDs, logs and test outputs | Evidence traceable to one release record |
| Cleanup | Exact-ID cleanup rehearsal and independent inventory comparison | Only registered staging resources affected; production IDs unchanged |

A successful CI build, a queue acceptance workflow, Platform API local staging smoke, or Termux runtime check is not a substitute for this Cloudflare control-plane staging acceptance.

## 7. Existing CI evidence — scope correctly classified

The following workflows for commit `826ba0a6d93cf998b7cc0c31eb47b53f0f83e1c9` completed successfully on 2026-12-05:

- [Main CI run 47577588664](https://github.com/BudBudness/A1OS/actions/runs/47577588664) — success.
- [Vertical build/staging architecture preflight run 47577588651](https://github.com/BudBudness/A1OS/actions/runs/47577588651) — success; build/preflight only, not vertical application deployment.
- [D1 task queue verification run 47577588715](https://github.com/BudBudness/A1OS/actions/runs/47577588715) — success; queue tests, not the canonical control-plane staging environment.

These results validate repository workflows only. They do not change the `isolated_staging` release gate from `not_verified`.

## 8. Required owner decisions and approvals

Complete these fields before provisioning. Blank values are blockers; do not infer names, money, or permissions.

| Decision | Required value | Owner response |
|---|---|---|
| Account boundary | Same-account isolation (already approved 2026-11-06) | CONFIRMED |
| Account ID | `d9be8d8a7f91cb703d7c6210ef413c6a` | CONFIRMED |
| Resource owner | Named accountable individual | PENDING |
| Independent approver | Named person other than the requester | PENDING |
| Staging hostname/access | Private access model; confirm whether workers.dev is allowed for smoke tests | PENDING |
| Monthly spend cap | Numeric USD cap and any local-currency reporting requirement | PENDING |
| Worker/D1/R2 usage caps | Numeric limits and source/date | PENDING |
| Alert recipients | Named monitored email recipients | PENDING |
| Retention | Numeric retention periods | PENDING |
| Suspension owner | Named operator and tested staging-only stop mechanism | PENDING |
| Provisioning authorization | Explicit approval to create the listed resources and incur the stated maximum spend | NOT GRANTED |
| Deployment authorization | Separate approval after provisioning and identity review | NOT GRANTED |

### Approval record

- Resource owner: **PENDING**
- Independent approver: **PENDING**
- Approved maximum monthly spend: **PENDING**
- Approved per-resource ceilings: **PENDING**
- Approved hostname/access boundary: **PENDING**
- Approval reference/date: **PENDING**

## 9. Current execution boundary

**Permitted:** repository documentation, registry design, read-only inspection, local deterministic validation, and CI tests that do not deploy.

**Not authorized:** Cloudflare resource creation or mutation; credential creation/rotation; OAuth/API permission changes; DNS or Access configuration; paid-plan or add-on activation; Worker deployment; data import; changes to existing PyongLive resources; deletion or cleanup.

**Release decision:** `isolated_staging = not_verified`; production deployment remains disabled. This packet is the prepared decision record, not evidence of a provisioned or operational staging environment.
