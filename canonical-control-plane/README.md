# Canonical Engineering Control Plane

This directory is the isolated implementation boundary for the Eddie Billions Canonical Engineering Control Plane.

## Canonical governance

- Repository-wide authority: `/ENGINEERING.md`.
- Scoped authority for this workspace: `canonical-control-plane/ENGINEERING.md`.
- Deterministic validator: `scripts/control-plane/check_engineering_contract.py`.
- Release gate evaluator: `scripts/control-plane/check_release_gates.py`.

These are neutral engineering contracts and deterministic checks. The repository does not require AI agents, model providers, editor instruction files, MCP servers or agent hooks to inspect, build, test, release or operate the engineering system.

## Approved platform boundary

- **Cloudflare:** runtime, infrastructure, data, storage, access and observability.
- **GitHub:** source control, review, CI/CD and release records.
- **Termux:** local operator tooling and execution.

Vercel, Supabase, Convex, Firebase, Google OAuth and other unapproved providers are prohibited as dependencies or execution targets in this workspace. Product code elsewhere in this monorepo is outside this guard's scan scope and is not changed by this policy.

## Directory contract

- `src/`: control-plane application and library source.
- `config/`: provider/resource allowlists and non-secret configuration.
- `infra/`: Cloudflare infrastructure definitions.
- `workflows/`: reusable control-plane workflow definitions, if needed.

Do not place secrets in this directory. Use protected GitHub environments and a dedicated staging deployment identity. Never reuse production credentials or bindings.

## Deterministic enforcement

Run from the repository root:

```bash
python3 scripts/control-plane/check_engineering_contract.py --check
python3 scripts/control-plane/check_engineering_contract.py --preflight --for-path canonical-control-plane/src/
python3 scripts/control-plane/check_release_gates.py
```

The contract validator checks the canonical governance files and prints SHA-256 receipts for the applicable contract chain. GitHub Actions runs the same checks and deterministic entrypoint tests.

The release gate evaluator deliberately keeps production deployment disabled and release status BLOCKED until every required gate has verified evidence. Passing static checks is not deployment or runtime readiness.

Branch protection / required-check settings and GitHub environment reviewer rules are repository settings, not source files. The workflow check is not a mandatory merge gate until those repository settings require it.

## Scope and limitations

The provider guard is scoped to this workspace. It is not a general-purpose allowlist for every third-party package, URL or service. Review the provider inventory and extend the guard with explicit tests before adding dependencies.

The workspace remains design/development-only until staging resource isolation, authorization, cost controls, backup/restore, rollback and independent verification gates are satisfied. An empty source scan is not evidence of runtime or deployment readiness.
