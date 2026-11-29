# Canonical Control Plane Engineering Contract

This contract applies only within `canonical-control-plane/` and supplements the repository-root `ENGINEERING.md`. It is authoritative for this workspace's implementation boundary.

## Purpose and platform

Build an isolated, auditable engineering control plane.

- **GitHub:** source control, pull requests, review, CI/CD and release/audit records.
- **Cloudflare:** infrastructure, runtime, storage, data, access and observability.
- **Termux:** local operator tooling, execution and verification.

Do not add Vercel, Supabase, Convex, Firebase, Google OAuth or unapproved hosting, database/backend, identity/authentication or CI/CD providers as dependencies or execution targets. Update provider policy and positive/negative tests when the approved boundary changes.

## Isolation

- Keep implementation under `canonical-control-plane/{src,config,infra,workflows}`.
- Do not couple control-plane CI to product application builds or product-specific provider integrations.
- Do not migrate, rewrite, decommission or otherwise alter independent product workloads as part of control-plane work.
- Treat provider-policy scan scope as deliberate; do not broaden it silently.
- Preserve existing runtime, data and service boundaries.

## Execution and security

- Inspect target branch, working tree, configuration and relevant resource state before changes.
- Preserve unrelated work. Never reset, clean, force-push, rebase over or discard existing work.
- Obtain explicit approval before destructive/irreversible, production-impacting, external-consequence, security-sensitive, credential, permission, identity, DNS, access-policy or deployment-target changes.
- Never print, commit or expose secrets, credentials, tokens, private keys or environment files.
- Use dedicated staging resources and identities; never reuse production credentials or bindings.
- Do not deploy or modify live resources merely because CI passes.

## Verification and release

- Add deterministic tests for policy behavior, including prohibited and approved examples.
- Run narrow tests first, then applicable repository CI checks.
- Distinguish static-policy success from implementation, staging, runtime and release readiness.
- Do not claim readiness until implementation, isolated staging, authorization, cost controls, backup/restore, rollback and independent verification are evidenced.
- Keep release gates fail-closed and record unresolved gaps explicitly.

## Delivery

Report changed files, commits/PRs, tests and actual results, readiness state and outstanding blockers.
