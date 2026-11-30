# A1OS runtime ownership and checkout contract

**Evidence snapshot:** 2026-11-25. This document distinguishes configured ownership
from observed process and socket state. The observations are point-in-time evidence,
not a runtime-readiness claim.

## Checkout roles

| Checkout | Observed role | Decision |
| --- | --- | --- |
| `~/A1OS` | Proposed canonical engineering root; HEAD `5aaf756b6be582576867a3d34b25dbcdee541b66`, branch `fix/pytest-platform-api-import-isolation`. | Use for engineering and isolated tooling. Runtime canonicality is not yet verified. |
| `~/A1OS_RESTORED` | Separate recovery/reference checkout; HEAD `67f330256b3c3d9095550a1232a3291d9247c49a`, branch `build/a1os-next-stack`. Runit's platform API process has its working directory under this tree. | Preserve as a distinct checkout. Existing runit and database paths still depend on it; do not redirect runtime to `~/A1OS` without a compatibility and recovery plan. |

The roots have different service maps, histories, and local modifications. Neither
checkout is a safe replacement for the other based on HEAD age alone.

## Port and lifecycle evidence

PID-to-socket ownership could not be inspected: `ss -ltnp` was denied access to
the netlink socket, and reads of `/proc/net/tcp` and `/proc/net/tcp6` returned
`PermissionError`. Separate loopback-only checks found TCP connections accepted
on 3011, 3012, and 3013, and refused on 8080. GET requests to the documented
3011 and 3013 health routes returned HTTP 200; response bodies were discarded.
These point-in-time probes do not map socket inodes to PIDs. Runit reports
`a1os-platform-api`, `little-oaks`, and `cloudflared` running. The automated
probe snapshot was captured at `2026-11-25T18:28:07Z`; those results are
point-in-time observations only.
Repeat the body-free loopback observation with
`python3 ops/a1os-runtime-probe.py`. Its output explicitly keeps reachability
separate from service ownership and must not be treated as a release-readiness
check.

The A1OS core launcher now performs a loopback bindability check after its
`ss`-based owner check and refuses to launch if the port is occupied or cannot
be checked. This protects against starting a duplicate when socket enumeration
is denied, but it does not identify the current owner and the temporary bind is
released before Uvicorn starts. Isolated tests cover the fail-closed path; the
live launcher was not run.

| Port | Configuration/process evidence | Current conclusion |
| --- | --- | --- |
| 3011 | Only the `~/A1OS` service map declares `a1os-core`; no runit service entry was present. PID 25813 is Uvicorn `core.api:app`, configured for 3011, with working directory `~/A1OS` and PPID 1. The expected `state/a1os-core.pid` file is absent. Loopback TCP accepted; `/v1/health` returned HTTP 200. | Live core process and health response verified at this snapshot. Process lifecycle owner and PID-to-socket mapping remain unverified; do not alter the process. |
| 3012 | `little-oaks` runit entry specifies `python3 -m http.server 3012`; PID 25713 is Python with working directory under the runit service; supervisor reports running. Loopback TCP accepted. | Configured port and running service align; exact socket PID mapping and HTTP/application health remain unverified. This is Little Oaks, separate from A1OS core routing. |
| 3013 | Runit reports `a1os-platform-api` running; PID 25715 has Python executable and working directory under `~/A1OS_RESTORED/.private/platform/a1os-platform-api/api`. Its run script configures 3013. Loopback TCP accepted; `/v1/health` returned HTTP 200. | Process configuration and health response point to the restored checkout; exact socket PID mapping remains unavailable. |
| 8080 | No runit service entry declaring port 8080 was identified. Loopback TCP connection was refused. | No listener responded at this snapshot; intended owner remains unresolved. |

For PID 25813, stdout and stderr resolve to `~/a1os-core-3011.log`; its stdin
is `/dev/null`. The tracked core launcher instead writes stdout to
`~/A1OS/logs/a1os-production.log` and records a PID under
`~/A1OS/state/a1os-core.pid`, which was absent. A read-only source search found
no reference to the observed log path. This mismatch does not identify the
launching command or supervisor; the core lifecycle owner remains unknown.

The `~/A1OS` service map contains the core (3011), platform API (3013), and an
external observer. The restored map contains the platform API (3013) and observer.
These maps are inconsistent and neither is changed by this work.
The resolver's `--compare-services <other-root>` mode reports configured
service and port differences without selecting a winner. The comparison found
3011 configured only in `~/A1OS`; the shared 3013 API is named
`platform-api` in A1OS and `a1os-platform-api` in A1OS_RESTORED. Runtime
ownership remains unverified by this static comparison.

## Platform API checkout compatibility

The live 3013 process uses
`~/A1OS_RESTORED/.private/platform/a1os-platform-api/api` and returns HTTP 200
from its health route. Shared port configuration does not establish that this
implementation can be moved to A1OS:

- Static AST inspection found 67 decorated route declarations in
  `~/A1OS/platform/a1os-platform-api/api` and 91 in the active restored private
  API source. 57 declarations were shared; 10 appeared only in A1OS and 34
  appeared only in A1OS_RESTORED.
- The checkout schema files differ: A1OS
  `platform/a1os-platform-api/database/schema.sql` SHA-256 begins
  `c435e4597914e33b`; restored `.private/platform/a1os-platform-api/database/schema.sql`
  begins `ca643b263a8cd13a`.
- The A1OS runtime launcher changes directory to
  `~/A1OS_RESTORED/platform/a1os-platform-api`, which does not exist. The A1OS
  runtime database path configured in `ops/services.json` is also absent; the
  corresponding restored database path exists.
- The A1OS platform adapter directly selects the restored checkout's runtime
  launcher. The active runit service also runs from the restored private API
  tree.

These are static source and path comparisons plus current process evidence;
they do not prove behavioral or data compatibility. Keep the 3013 runtime on
its observed checkout until API, schema, database migration, backup/restore,
rollback, and launcher equivalence are verified. No database content was read.
Repeat the static comparison with
`python3 scripts/control-plane/compare_platform_runtime.py --left-root "$HOME/A1OS" --right-root "$HOME/A1OS_RESTORED"`.

## Reconcile scheduling evidence

The checked-in/source crontab and root spool reference
`~/A1OS_RESTORED/ops/a1os-production-watchdog.sh`, which is absent. The Termux
`u0_a433` spool instead references `~/A1OS/ops/a1os-production-watchdog.sh`, which
exists. That watchdog points its reconciler and runtime data root back to
`~/A1OS_RESTORED`. The runit `crond` service reports `down`, so no active cron
reconciliation schedule was verified. The spool split and missing referenced
script leave scheduled lifecycle ownership unresolved. No cron file or runit
service was changed.

The standalone `scripts/a1os_production_supervisor.sh` is an active-loop
implementation, despite repository instructions describing legacy supervisors as
retired stubs. The inspected cron sources do not reference it and the listed runit
services do not name it. It remains a potentially stateful operator entrypoint;
do not execute or mass-rewrite it until any manually managed process/schedule is
classified.

## Root-resolution contract

`scripts/control-plane/a1os_root.py` is an isolated, non-mutating resolver and
static validator. Callers must select a root with `--root PATH` or `A1OS_ROOT`.
Without a selection it auto-detects only when exactly one candidate checkout
exists; if both exist it fails as ambiguous. `--print-root` emits a single path
for integration by other tools. `--validate-services` checks relative database
and adapter paths and duplicate configured health ports. It never probes a
service, starts an adapter, or writes state.

Both actual checkout service maps pass the current static path/port checks. This
does not verify that configured services are live. The engineering checkout's
reconciler now defaults to its own checkout root and honors an explicit
`A1OS_ROOT`; isolated tests cover both paths and missing/empty overrides. The
reconciler validates relative service paths and configured port uniqueness
before reconciliation. The cron-selected watchdog still hardcodes
`A1OS_RESTORED` and invokes that checkout's reconciler, so the shared root
contract is not yet the active runtime contract.
`tests/test_a1os_reconciler_isolation.py` exercises healthy, recovered, and
blocked outcomes with temporary state and mocked probes/adapters only.
`tests/test_a1os_watchdog_isolation.py` runs a temporary copy with stubbed curl,
runit, SQLite, and reconciler commands to verify health checks, alerting, and lock
behavior without contacting real services.

## Secret-delivery requirements

The existing interfaces include `A1OS_EXECUTE_SECRET` and
`A1OS_RECONCILER_APPROVAL_TOKEN`. The CLI and core launcher use a protected
operator secret file for the former; no reconciler-token delivery source was
verified. Values are intentionally excluded from this document.

Before runtime adoption, use a protected service-manager environment or a
strict, non-evaluating secret-file parser. The new
`scripts/control-plane/a1os_secret_env.py` enforces a regular non-symlink file,
matching file/directory owners, and no group/other permissions; it accepts only
the allow-listed assignment and fails closed on missing, duplicate, malformed,
or shell-expanded values. `a1ctl` uses the parser, and the `A1OS` core launcher
validates it before lifecycle work and passes the value to Uvicorn through an
`exec` wrapper without putting it in arguments or logs. The current execution
secret file passed the value-free `--check` command. No mode or owner was
changed.

The engineering reconciler accepts the approval token from its process
environment or from `A1OS_RECONCILER_APPROVAL_FILE`, a path to a protected
file containing only the allow-listed token assignment. Invalid file
configuration fails closed. Adapter subprocesses receive neither the token
environment variable nor the protected-file path. Synthetic tests verify this
boundary; they do not verify a live token source or operational approval flow.
The reconciler approval token still has no verified runtime delivery source.
The restored copy
imports execution modules before that check and contains undefined executor
references, so its adapter path is not considered a verified implementation.
Do not start a reconciler or alter token provisioning until the active runtime
checkout is resolved and an approved service-manager environment is established. Never
place values in logs, source, receipts, or reports; do not copy, rotate, or
change permissions on credentials.

## Remaining runtime gates

- Reconcile the source crontab and both cron spools under an authorized operational
  change, after confirming the intended single watchdog path.
- Independently verify listeners and service health for 3011, 3012, 3013, and 8080.
- Decide whether 3011 is a required A1OS service or stale configuration, based on
  consumers and runtime ownership.
- Resolve runit/platform API ownership and compatibility before moving any runtime
  path from `A1OS_RESTORED` to `A1OS`.
- Provide and verify reconciler approval-token delivery without exposing its value.
- Verify watchdog recovery, backup/restore, rollback, and release approval. Unit
  tests and static validation do not satisfy these runtime gates.

## Updated read-only observation (2026-11-29)

The engineering checkout's `ops/a1os-runtime-probe.py` was run again at
`2026-11-29T12:39:07Z`. It reported 3011 unreachable, 3012 TCP reachable, 3013
TCP reachable with HTTP 200 on `/v1/health`, and 8080 unreachable. The probe is
loopback-only, discards health response bodies, and reports
`ownership_verified: false`; it does not identify any process owner. This differs
from the 2026-11-25 observation and shows why prior runtime snapshots must not be
treated as current.

The static comparison was also repeated. The A1OS checkout still has 67
decorated API route declarations versus 91 in A1OS_RESTORED (57 shared), schema
hashes differ, the A1OS configured 3013 database file is absent, and both
launcher sources refer to the other checkout. It reports
`runtime_compatibility_verified: false`. No database content was read and no
service was started, stopped, or modified.
