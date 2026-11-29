# Canonical Engineering Control Plane

This directory is the isolated implementation boundary for the Eddie Billions Canonical Engineering Control Plane.

## Canonical governance

- Repository authority: `/ENGINEERING.md`.
- Scoped authority: `canonical-control-plane/ENGINEERING.md`.
- Deterministic validator: `scripts/control-plane/check_engineering_contract.py`.
- Release evaluator: `scripts/control-plane/check_release_gates.py`.

These are neutral engineering contracts. No AI agent, model provider, editor-specific instruction file, MCP server or agent hook is required to inspect, build, test, release or operate this system.

## Approved platform

- **GitHub:** source control, review, CI/CD and release records.
- **Cloudflare:** infrastructure, runtime, data, storage, access and observability.
- **Termux:** local operator tooling and execution.

Vercel, Supabase, Convex, Firebase, Google OAuth and other unapproved providers are prohibited as dependencies or execution targets in this workspace. Product code elsewhere in the monorepo is outside this guard's scan scope and is not changed by this policy.

## Directory contract

- `src/`: application and library source.
- `config/`: provider/resource allowlists and non-secret configuration.
- `infra/`: Cloudflare infrastructure definitions.
- `workflows/`: reusable workflow definitions, if needed.

Never store secrets here. Use protected GitHub environments and dedicated staging identities. Never reuse production credentials or bindings.

## Deterministic enforcement

Run from the repository root:

```bash
python3 scripts/control-plane/check_engineering_contract.py --check
python3 scripts/control-plane/check_engineering_contract.py --preflight --for-path canonical-control-plane/src/
python3 scripts/control-plane/check_release_gates.py
```

The validator checks canonical governance files and prints SHA-256 receipts for the applicable contract chain. GitHub Actions runs the same checks and deterministic entrypoint tests.

The release evaluator deliberately keeps production deployment disabled and release status BLOCKED until every required gate has verified evidence. Passing static checks is not deployment or runtime readiness.

Branch protection and GitHub environment reviewer rules are repository settings, not source files. The workflow is not a mandatory merge gate until those repository settings require it.

## Scope and limitations

The provider guard is scoped to this workspace. It is not a general-purpose allowlist for every third-party package, URL or service. Review the provider inventory and add explicit tests before adding dependencies.

The workspace remains design/development-only until staging isolation, authorization, cost controls, backup/restore, rollback and independent verification are evidenced. An empty source scan is not evidence of runtime or deployment readiness.
