# A1OS Canonical Platform Reconciliation

**Status:** Specification and P1 migration foundation in progress  
**Target:** `main` via isolated branch and reviewed pull request  
**Scope:** Reconcile canonical A1OS with recoverable platform/POS functionality while preserving education, car-wash, production data, and the existing organization-based identity model.

## 1. Executive decision

`~/A1OS` is the canonical implementation target. `A1OS_RESTORED` is a recovery/evidence source, not a replacement checkout. The two applications must not be merged wholesale and neither schema file may overwrite the other.

The target is one FastAPI application, one SQLite database per configured runtime, one authoritative identity/RBAC model, versioned migrations, explicit startup initialization, and tenant-scoped business modules.

**No production database, service, deployment, or restored checkout is changed by this specification.**

## 2. Evidence baseline

The following findings were supplied from read-only inspection of the Termux checkouts on 2026-12-01:

| Area | Canonical `A1OS` | Restored production source |
|---|---|---|
| Startup | `@app.on_event("startup")` calls `_init_db()` | Module scope calls `a1os_boundary_migrate()`, then `_bootstrap_runtime_schema()` and `_ensure_little_oaks_rbac()` |
| Core identity | `organizations`, `users`, `auth_sessions`, `roles` | Same application identity model, plus a legacy boundary module defining `a1os_users`, `a1os_sessions`, `a1os_audit_log` |
| Schema file | Core + car-wash + six education tables | Core + POS sales/items/payments + platform control-plane tables |
| Application routes | Education and car-wash routes present | Additional platform/command-center, POS and education-transport routes observed |
| Runtime bootstrap | Schema initializer is invoked from FastAPI startup | Runtime schema bootstrap is invoked at module import |

Canonical schema inspection found six education tables: students, parents, admissions, attendance, fees, and site_content. It also contains four car-wash tables. The restored schema contains three POS tables: sales, sale_items, and sale_payments, plus platform tables including resources, capabilities, policies, workflows, workflow_runs, approvals, health_checks, product_configs, billing_plans, subscriptions, usage_events, and deployments. Restored runtime bootstrap additionally creates tables including platform_workflow_definitions and platform_attention_items.

The exact complete table inventory must be generated from both SQL schema files and both runtime bootstrap functions before writing migration SQL. The table lists above are not asserted to be exhaustive.

**Education schema reconciliation:** The six exact education table definitions and six organization indexes supplied from the current Termux working tree are now captured in `0001_education_foundation.sql`. Every table and index uses `IF NOT EXISTS`, so the migration can reconcile both a database that already received the education schema and a clean database based on the remote `main` schema. It does not alter existing columns or rows. The local uncommitted schema remains untouched. The migration is committed but still requires CI and isolated Termux staging verification.

### Identity boundary finding

The restored application invokes `a1os_boundary_migrate()` at module scope (app.py line 516). Its migration creates a separate identity namespace (`a1os_users`, `a1os_sessions`) and audit table (`a1os_audit_log`). The main application authentication uses `users` and `auth_sessions`; platform authorization delegates to the existing `_require_permission()` path.

The boundary module's password helper is unsalted SHA-256. Its test-identity/session helpers must not be used for production authentication. The module's DB path is constructed independently; the effective environment-resolved paths must be compared at runtime before any retirement decision. A prior database inspection did not show the `a1os_*` tables, but that observation must be revalidated because the module-level migration call has now been confirmed.

## 3. Non-negotiable invariants

1. Preserve all existing organizations, users, auth sessions, roles, business records, audit records, and release evidence.
2. Do not create a second production authentication authority.
3. All platform and business routes use the canonical actor, permission, organization and audit helpers.
4. Every tenant-owned query and mutation is scoped to the authenticated actor's organization; global platform operations require explicit platform-level permissions.
5. No cross-tenant access through IDs, list endpoints, aggregate queries, exports, approvals, deployments, or background jobs.
6. Migrations are additive, versioned, idempotent, transactional where SQLite permits, and safe to re-run.
7. Startup performs only bounded, deterministic initialization. No test-user seeding, long-lived test sessions, destructive data transforms, or unbounded backfills.
8. Runtime schema creation must not occur as a side effect of importing the application module.
9. Keep production and `A1OS_RESTORED` untouched during implementation and staging verification.
10. No production cutover, service restart, migration, or deployment without a separately approved release decision.

## 4. Target architecture

### 4.1 Application lifecycle

Use one explicit application lifecycle (FastAPI lifespan preferred; otherwise retain the existing startup hook until a separately tested lifespan migration). Startup order:

1. Resolve and validate the configured database path.
2. Open the canonical database connection and apply required SQLite pragmas.
3. Create/verify the migration ledger.
4. Apply pending numbered migrations in deterministic order.
5. Verify required schema invariants and foreign keys.
6. Initialize non-destructive runtime metadata.
7. Verify readiness and close startup connections.

Application import must define routes and dependencies only; it must not mutate the database.

### 4.2 Identity and authorization

The canonical tables remain authoritative: `organizations`, `users`, `auth_sessions`, `roles`, and `audit_log`.

All restored platform route handlers must be adapted to canonical helpers such as `_require_permission`, `_current_actor`, and `_audit`. Do not port `a1os_principal`, `a1os_require`, `a1os_tenant_id`, or the separate `a1os_*` identity tables as a second authorization system.

Before retiring the boundary module, inspect every call site and runtime database path, confirm no valid identity/session data exists in its tables, and prove no consumer relies on it. Preserve source/history until that evidence is recorded. Never drop tables as part of the initial reconciliation.

### 4.3 Platform control plane

Integrate platform capabilities as a functional module with explicit router registration and permission dependencies. Initial bounded domains:

- Resources and capabilities
- Policies and product configuration
- Workflow definitions and runs
- Approvals and attention items
- Billing plans, subscriptions and usage events
- Health checks, deployments and release evidence
- Command-center read models

Platform-wide operations must have explicit platform-admin authorization. Organization-level data must be tenant-scoped. In particular, approvals and deployments must not be exposed through global unfiltered queries to ordinary organization administrators.

The terminal interface must remain restricted to governed workflows; arbitrary shell execution is out of scope.

### 4.4 POS and existing verticals

Recover POS as a separate router/module using the canonical database and authorization/audit dependencies. Preserve sales, sale_items and sale_payments semantics, foreign keys, payment invariants, and organization scope.

Preserve canonical education and car-wash routers and their contracts. Do not replace them with restored placeholders. Education transport is not accepted as complete until it has persistent assignment/route data, authorization, tenant isolation, and lifecycle tests.

## 5. Migration strategy

Create a canonical migration ledger (for example `schema_migrations`) with immutable migration identifiers, checksums, applied timestamps, and explicit ordering. The exact table name must first be checked against existing tables to avoid collision.

Proposed migration sequence:

- **M001 — platform foundation:** add missing platform tables and indexes, preserving existing tables and data.
- **M002 — platform runtime metadata:** add workflow definitions, attention items, and other runtime-bootstrap tables after full inventory and contract review.
- **M003 — POS:** add sales, sale_items, sale_payments and indexes; verify foreign keys and transaction boundaries.
- **M004 — platform release/entitlement compatibility:** reconcile existing `platform_entitlements` and `platform_release_evidence` tables without recreating or overwriting existing rows.
- **M005 — authorization metadata:** add only the minimum canonical permission/role metadata required by new routes; never overwrite existing role grants silently.

Before implementation, compare every candidate table definition against the actual staging database using `sqlite_master`, `PRAGMA table_info`, `PRAGMA foreign_key_list`, and index inventory. Existing tables with different shapes require explicit forward migrations; `CREATE TABLE IF NOT EXISTS` alone is not a schema migration.

Each migration must be tested against:
- A clean disposable database.
- A copy of the current canonical staging database.
- A representative database containing existing organizations, users, sessions, roles, education, car-wash, ledger and audit records.
- A second application of the same migration (idempotence).
- Foreign-key and integrity checks.

No migration may point at the production DB during these tests.

## 6. Implementation work packages and acceptance gates

### P0 — Baseline and identity boundary
- Capture schema, table, index, trigger, view, foreign-key and row-count manifests for canonical staging.
- Resolve the exact DB path used by the main app and boundary module.
- Search all active source and tests for boundary imports, helper calls and table references.
- Document whether the boundary tables exist and contain rows.
- Acceptance: one documented identity authority; no production mutation.

### P1 — Migration and startup foundation
- Add migration runner and migration ledger.
- Move all database mutation out of module import.
- Keep startup initialization deterministic and bounded.
- Acceptance: importing the app against a nonexistent path creates no DB; explicit startup creates the expected schema; repeat startup is safe; startup failure is fail-closed.

### P2 — Platform schema and API
- Port platform schema and runtime metadata through numbered migrations.
- Port platform routes in a dedicated module, adapting auth, tenant scope and audit.
- Implement command-center API contracts after their underlying services.
- Acceptance: route inventory parity for approved routes; every route has auth/permission tests; organization isolation tests pass.

### P3 — POS
- Add POS migration and router.
- Validate totals, item quantities, payment amounts, references, status transitions and audit records.
- Acceptance: create/read/list/update behavior and tenant isolation tested; no negative/zero-invalid financial values.

### P4 — Regression and vertical preservation
- Preserve education and car-wash endpoints and data.
- Add contract tests for education and car-wash.
- Treat transport as a separate incomplete capability until persistence is implemented.
- Acceptance: existing platform, education and car-wash regression suites pass.

### P5 — Security and release readiness
- Verify global-vs-tenant access, privilege boundaries, session handling, audit completeness and secrets handling.
- Produce backup, restore rehearsal, migration rollback/forward-recovery evidence, route manifest and test report.
- Acceptance: release gates green; rollback evidence independently verified.

## 7. Required test matrix

| Test area | Required evidence |
|---|---|
| Import safety | Import app does not create or mutate DB |
| Startup | Clean DB and existing DB initialize correctly |
| Migration | Ordered, checksummed, repeatable migrations |
| Data preservation | Pre/post row counts and representative records match |
| Integrity | `PRAGMA integrity_check` = `ok`; foreign_key_check empty |
| Identity | Existing auth/session flows unchanged |
| Authorization | Missing permission denied; platform-only routes restricted |
| Tenant isolation | Cross-organization reads and writes denied |
| Platform API | Contract tests for each accepted route |
| POS | Sales/items/payments transaction tests |
| Education | Existing six resource suites remain green |
| Car-wash | Existing dashboard/parking/payments/services/vehicles suites remain green |
| Rollback | Restore rehearsal on isolated copy; no production rollback assumptions |

## 8. Explicitly excluded

- Production migration, deployment, service restart, DNS or traffic cutover.
- Destructive schema changes, table drops, data deletion or auth-session invalidation.
- Wholesale copy of restored `app.py` or schema replacement.
- Introducing another identity provider or authentication authority.
- Enabling arbitrary terminal/shell execution.
- Implementing transport as a fake accepted-only endpoint.
- Removing historic restored files or release snapshots.

## 9. Immediate execution order

1. Establish an immutable, read-only staging manifest and effective DB-path report.
2. Inspect current migration conventions, test layout and startup tests in canonical.
3. Implement P0 and P1 on an isolated branch.
4. Add migrations M001–M003 only after table-level schema/contract comparison.
5. Integrate platform routes and POS incrementally.
6. Run the complete regression/security matrix and publish evidence.
7. Request a separate production release authorization only after all gates pass.

## 10. Current branch implementation evidence

The isolated reconciliation branch now contains the first P1 implementation slice:

- A checksummed SQLite migration runner with an immutable baseline identifier.
- Ordered `NNNN_description.sql` migrations.
- Per-migration `BEGIN IMMEDIATE` transaction boundaries; migration DDL and its ledger row commit together.
- Rejection of edited applied migrations and transaction-control statements inside migration files.
- Tests for repeatability, checksum drift, rollback on SQL failure, baseline immutability, and filename validation.
- Canonical startup calls the runner from the existing explicit FastAPI startup path through `_init_db()`; no import-time DB initialization was introduced.

These changes are committed to the draft PR branch. GitHub Actions passed on the current implementation head: repository suite 139 passed, platform API suite 10 passed, and Factory Definition of Done passed. Termux-specific staging migration verification remains outstanding. These changes are not approved for production use until isolated staging migration checks and release evidence pass.

## 11. Completion definition

The reconciliation is complete only when canonical A1OS contains the approved platform and POS capabilities, retains education and car-wash, uses one identity/RBAC authority, has safe versioned migrations and import-safe startup, passes the required tests, and has verified staging restore evidence.

A document, route count, schema file, or successful health endpoint alone is not proof of completion.
