# A1OS architecture restructuring execution report

**Evidence date:** 2026-11-29
**Status:** Implementation slice verified; complete restructuring and release
readiness are **not complete**.

## Scope executed

- Verified the repository instruction chain with
  `scripts/control-plane/check_agent_instructions.py --check` and preflight for
  the repository, platform API, and canonical control-plane paths.
- Inspected Git state, local and remote branches, linked worktrees, instruction
  files, architecture/runtime inventories, CI workflows, and open architecture
  and governance PRs. Existing modifications were preserved.
- Extracted platform API password hashing and pagination into
  `platform/a1os-platform-api/api/a1os_platform/security/passwords.py` and
  `platform/a1os-platform-api/api/a1os_platform/http/pagination.py`. The
  existing app helper names remain as wrappers, preserving route call sites.
- Added isolated regression coverage in
  `platform/a1os-platform-api/tests/test_platform_primitives.py`.
- Replaced the broken unittest discovery command in
  `.github/workflows/main.yml` with the verified pytest suite. The separate
  provider-specific workflows were left in place because their product
  migrations have not been verified.
- Updated the architecture and runtime evidence maps. No service, database,
  credential, DNS record, permission, branch, or worktree was changed.

## Verification evidence

- Instruction integrity check: **PASS**.
- Platform API preflight: **PASS**.
- Full applicable pytest suite:
  `/data/data/com.termux/files/usr/bin/python3 -m pytest -q --ignore=sunbird_smoke_test.py`
  → **143 passed**, 2 FastAPI `on_event` deprecation warnings.
- Platform primitive and Car Wash API focused tests: **9 passed**.
- `compileall` for control-plane scripts, reconciler, probes, factory engines,
  and platform API: **PASS**.
- `git diff --check`: **PASS**.
- Read-only loopback probe at `2026-11-29T12:39:07Z`: 3011 unreachable, 3012 TCP
  reachable, 3013 reachable with `/v1/health` HTTP 200, and 8080 unreachable.
  `ownership_verified` remained false.
- Static A1OS versus A1OS_RESTORED comparison: **not compatible**. It reports 67
  versus 91 decorated routes, different schema hashes, missing configured
  engineering-checkout database file, and cross-checkout launcher references.
- Release gate evaluator: **PRODUCTION RELEASE: BLOCKED**. Staging, runtime
  ownership, API compatibility, backup/restore and rollback, independent
  verification, and release approval gates remain unsatisfied.

## Branch and PR review

- The active branch is `fix/pytest-platform-api-import-isolation`, six commits
  behind its remote. The working tree already contained broad unrelated changes
  and untracked files; they were not staged or committed together.
- Three additional linked worktrees were present and left untouched.
- PR #57 proposes a password/pagination extraction in a different `.private`
  API tree and targets `build/a1os-next-stack`. Its merge state is unstable and
  CI failed in `python -m unittest discover tests` with import/discovery errors.
  It was not merged or copied across the divergent API implementations.
- PR #53 is a draft target architecture/specification PR.
- PR #56 proposes removing `AGENTS.md`, contrary to the requested governance,
  and was not adopted.
- PR #55 contains compatible governance work but remains a separate open PR; it
  was not merged into this dirty checkout.
- No commit, PR, push, deployment, or merge was created from this checkout.

## Remaining architecture and release blockers

1. Runtime service ownership remains unverified; the current probe shows 3011
   and 8080 unavailable. Do not restart or redirect services based on the
   source map alone.
2. The platform APIs and database schemas across A1OS and A1OS_RESTORED differ.
   API, data migration, backup/restore, rollback, and launcher equivalence must
   be verified before consolidation.
3. Shared identity, persistence, configuration, orchestration, audit,
   observability, and versioned API contracts are not yet integrated across
   product boundaries. The code change in this execution is a first modular
   slice, not that full integration.
4. Existing Vercel/Supabase product workflows and dependencies remain in the
   repository. Their migration and verification must precede removal or
   retirement; no new such dependency was introduced.
5. Isolated staging, reconciler approval-token delivery, watchdog schedule
   reconciliation, backup/restore and rollback drills, independent runtime
   verification, and release approval remain open.
6. `.opencode/agents/little-oaks.md` and
   `.opencode/agents/security-auditor.md` are referenced by `AGENTS.md` but are
   absent in this checkout. Live-stack operations and a full security audit
   therefore remain outside this execution.

## Rollback instructions for this execution's code changes

The worktree contains pre-existing user changes, so do not reset or clean it.
To reverse only this execution's platform API extraction, restore the former
inline bodies of `_hash_password`, `_verify_password`, `_page_params`, and
`_pagination_sql` in `platform/a1os-platform-api/api/app.py`, remove the two
new imports, and remove only the new `api/a1os_platform/` package and
`tests/test_platform_primitives.py`. To reverse the CI adjustment, restore the
previous `python -m unittest discover tests` line in
`.github/workflows/main.yml`. The documentation updates can be reverted
independently. Re-run the instruction check, affected tests, and `git diff
--check` after any rollback.

## Approval boundary

Before moving any runtime service, migrating product data/providers, changing
credentials or access policy, altering DNS, deploying, merging, or releasing,
obtain the explicit authorization required by `AGENTS.md`. Current test results
do not authorize those operations or establish production readiness.
