# A1OS architecture map

**Evidence date:** 2026-11-29. This is a source and configuration inventory for
the engineering checkout. It separates configured intent from observed runtime
state and does not assert production readiness.

## Platform and repository boundaries

| Boundary | Current location | Responsibility and evidence |
| --- | --- | --- |
| Governance and agent entrypoints | `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, `.github/hooks/` | Shared engineering constraints and instruction preflight. `CLAUDE.md` delegates to `AGENTS.md`; Copilot adds a deterministic check and hook. `.opencode/agents/little-oaks.md` and `security-auditor.md` are referenced by root instructions but absent from this checkout. |
| Core control plane | `core/`, `main.py`, `a1ctl` | FastAPI control/API process, auth, execution approval/broker, persistence, queue, recovery and state. Configured as `a1os-core` on loopback 3011 in `ops/services.json`. |
| Product platform API | `platform/a1os-platform-api/` | Independent application API and SQL schema, configured for 3013. Static inspection does not establish compatibility with the restored checkout implementation. |
| Factory and agent engines | `tools/a1os_factory/` | Many named planes and runtimes, with separate manifests and engine modules. These are factory/product-generation components and are not evidence that every plane is a deployed runtime service. |
| Product verticals | `products/verticals/`, `products/` | Independently maintained product applications and assets. Little Oaks remains a separate product vertical. Product runtime and data must not be folded into the engineering control plane without a separate migration. |
| Cloudflare workloads | `cf-workers/`, `products/verticals/*` | Worker projects and product-specific Cloudflare code/configuration. Resource inventory and staging authorization are separate release gates. |
| Infrastructure scaffolding | `infra/`, `deployment/docker-compose.yml` | Redis, NATS, Postgres, MinIO and Kubernetes scaffolding. Root instructions classify this as aspirational, not the live Termux runtime. |
| Operations | `ops/`, `runtime/`, `scripts/` | Desired service map, adapters, launchers, watchdog/reconciler, runtime probes and backup tooling. Configured service ownership is not the same as observed process ownership. |

## Runtime and ownership

`ops/services.json` declares `a1os-core` (3011, `data/a1os.db`), `platform-api`
(3013, configured runtime DB path), and an external observer. The second checkout
has a separate service map and active restored API implementation. The latest
loopback-only probe and static comparison are recorded in
[`runtime-ownership.md`](runtime-ownership.md). Current evidence does not identify
the owner of 3012, cannot verify process-to-socket ownership, and does not show an
active listener on 3011 or 8080. Do not redirect or restart runtime services on
the basis of this source map.

## API, identity, security and execution

- The core API is `core/api.py`; the separate platform API is under
  `platform/a1os-platform-api/api/`. The platform API now keeps password
  hashing and pagination in `a1os_platform/security/passwords.py` and
  `a1os_platform/http/pagination.py`, with compatibility wrappers retained in
  the app entrypoint. API contracts are not yet unified across checkouts. The
  static route comparison is a compatibility warning, not an API migration
  plan.
- Core authentication and authorization live under `core/auth/` and
  `core/control_plane/`; execution approval and broker code also lives in
  `core/execution/`. The factory has a separate identity/access plane under
  `tools/a1os_factory/identity_access_plane/`. A single shared identity service
  across product APIs is not established by the inspected wiring.
- Current local hardening work adds a strict secret-file loader and routes
  reconciler adapter execution through the existing sandbox/broker boundary.
  The reconciler approval token has no verified runtime delivery source; the
  engineering implementation fails closed when it is absent. Runtime adoption
  remains blocked on the active checkout and approved token delivery contract.
- Audit and observability are split between core state/control-plane modules,
  factory observability planes, operational JSONL/log files, health probes and
  the watchdog. A single cross-service event schema/export path was not found in
  the inspected service wiring.

## Persistence and dependencies

- Core state is configured to `data/a1os.db`; the engineering service map also
  points the 3013 API at `runtime/a1os-platform-api/deployments/a1os-platform/data/a1os-platform.db`.
- SQL schemas are separately maintained for the platform API and product
  verticals (including Legal). SQLite and product-specific storage remain
  separate boundaries; no shared migration/backup contract across these stores
  was verified.
- Root Python dependencies are in `requirements.txt`/`pyproject.toml`; the
  platform API, product verticals, Workers and frontend packages have their own
  dependency manifests. Dependency and deployment ownership is therefore
  per-component, not centralized.
- GitHub and Cloudflare are the approved canonical platform. Existing CI still
  references Supabase-named tests in `.github/workflows/ci.yml`; this is an
  unresolved legacy integration that must be migrated and verified before its
  test/data path is removed. No new prohibited provider dependency is added by
  this map.

## Agents, workflows and release control

- Agent orchestration/execution contracts are represented in
  `tools/a1os_factory/agent_orchestration_plane/`,
  `agent_execution_action_plane/`, `core/execution/`, and repository-specific
  instruction/hook files. These are multiple layers with distinct purposes;
  there is no evidence that each is one interchangeable agent runtime.
- GitHub Actions are under `.github/workflows/`. The workflows include general
  CI, factory DoD, product-specific CI/build and product E2E jobs. The current
  root CI files have different triggers and test commands, so workflow
  reconciliation is outstanding.
- Canonical control-plane release gates live in
  `canonical-control-plane/config/release-gates.json`. They fail closed and
  currently mark production release blocked. No staging deployment, production
  deployment, merge or DNS change was performed.

## Duplicate implementations and unresolved architecture decisions

1. `A1OS` and `A1OS_RESTORED` have divergent platform API routes, SQL schemas,
   service maps and launcher paths. Keep them distinct until behavioral,
   persistence, backup/restore and rollback equivalence is verified.
2. The repository has many factory plane modules plus core control-plane
   modules. Their conceptual overlap is not proof of duplicate runtime code;
   classify by import/use and deployed service before consolidating or deleting.
3. Operational instructions describe one canonical reconcile loop, while
   `scripts/a1os_production_supervisor.sh` is identified in the runtime evidence
   as a still-active loop implementation. Do not execute or remove it before
   classifying manual schedules and process ownership.
4. The active cron service/schedule, reconciler token source, 3011 lifecycle
   owner, 8080 owner and platform API checkout are unresolved. Runtime evidence
   is point-in-time and does not authorize operations.

## Verification boundary

At this evidence date, the applicable local pytest suite passes 143 tests when
the separately identified `sunbird_smoke_test.py` is excluded; the initial
architecture and runtime-contract subset passed 55 tests, and the new platform
primitive tests passed 3 tests. `compileall` passes for the control-plane
scripts, reconciler, runtime probe, port guard, platform API and factory engines.
These results verify local code contracts only; they do not prove deployment,
live service ownership, staging isolation, data compatibility, backup/restore,
rollback, or production readiness.
