# A1OS Engineering Contract

This file is the canonical repository-wide engineering authority. It applies to every human operator, local workflow, CI job and deterministic automation process. It is not an AI-agent prompt.

## Mission and boundaries

A1OS is a multi-engine platform. Preserve product/runtime boundaries and independent product verticals. Product-specific constraints belong in the relevant product documentation.

The engineering platform is **GitHub + Cloudflare + Termux**. Do not introduce Vercel, Supabase, Convex, Firebase, Google OAuth or unapproved hosting, database, identity or CI/CD providers into the canonical control plane. Existing product integrations are migration work: migrate and verify equivalent functionality before removing code or data. Preserve migration records and audit evidence.

## Engineering lifecycle

GOVERN → DISCOVER → SPECIFY → ARCHITECT → PLAN → BUILD → VERIFY → RELEASE → OPERATE → EVOLVE.

Execution sequence: SCOPE → INSPECT → EXECUTE → PRODUCE → VERIFY → DELIVER → REPORT.

Prefer deterministic workflows, explicit contracts and independently verifiable evidence. AI tools, agents, model providers, MCP servers and editor-specific instruction systems are not dependencies of this repository's engineering workflow.

## Safety and preservation

- Inspect the target branch, working tree, configuration and relevant resource state before changing anything.
- Preserve unrelated work, local changes, data and repository history.
- Never reset, clean, force-push, overwrite or discard existing work as a shortcut.
- Routine read-only inspection, implementation, static checks and tests may proceed when authorized.
- Obtain explicit approval before destructive or irreversible changes; production changes; external-impact actions; financial actions; security-sensitive changes; or credential, permission, identity, DNS, access-policy or deployment-target changes.
- Never print, commit or expose secrets, tokens, private keys or environment files.
- Do not modify live resources merely because CI passes.

## Quality and verification

- Define acceptance criteria before implementation.
- Add deterministic tests for behavior and failure paths.
- Run targeted tests, then applicable repository CI checks.
- Treat exit code zero as one signal, not sufficient acceptance evidence.
- Distinguish static checks, implementation, staging, runtime verification and release readiness.
- Keep production deployment blocked until required staging, authorization, cost, backup/restore, rollback and independent verification evidence exists.

## Runtime and operations

Canonical service ownership and launch configuration are defined by `ops/services.json` and the reconcile loop. Do not change production ports or service ownership without explicit approval. Preserve existing product and data boundaries.

Use the native Termux runtime where required by the live environment. Check interpreter and dependency availability before selecting a test command. Do not assume a PRoot interpreter has the same packages as Termux Python.

## Delivery

Report changed files, commits/PRs, commands and actual test results, acceptance status, evidence and outstanding blockers. Never claim unperformed or unverified work.
