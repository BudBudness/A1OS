#!/data/data/com.termux/files/usr/bin/python3
"""A1OS reconciler — diffs desired state (ops/services.json) against reality.

For each service in the registry (in boot order): probe the local health URL.
If it fails, run the service's adapter (restart script) and re-probe with
retries. Print one line per service on stdout so the watchdog can timestamp
and ntfy-alert them, and write a machine-readable summary to
state/reconciler-status.json.

External observer: if configured, fetch the Cloudflare health-checker
/status. A service that is externally "down" but locally healthy is reported
as a WARNING (not restarted) — a tunnel outage must not trigger a restart
loop.

Exit status: 0 if every service reconciled, 1 otherwise.

Adapters are spawned with close_fds so the watchdog flock (fd 9) is never
inherited by long-running children.
"""
import datetime
import importlib.util
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SCRIPT_ROOT = Path(__file__).resolve().parents[1]
ROOT_RESOLVER_PATH = SCRIPT_ROOT / "scripts" / "control-plane" / "a1os_root.py"
SECRET_ENV_PATH = SCRIPT_ROOT / "scripts" / "control-plane" / "a1os_secret_env.py"
_root_spec = importlib.util.spec_from_file_location(
    "a1os_runtime_root_resolver", ROOT_RESOLVER_PATH
)
if _root_spec is None or _root_spec.loader is None:
    raise RuntimeError("A1OS root resolver is unavailable")
_root_resolver = importlib.util.module_from_spec(_root_spec)
sys.modules[_root_spec.name] = _root_resolver
_root_spec.loader.exec_module(_root_resolver)

_secret_spec = importlib.util.spec_from_file_location(
    "a1os_reconciler_secret_env", SECRET_ENV_PATH
)
if _secret_spec is None or _secret_spec.loader is None:
    raise RuntimeError("A1OS secret loader is unavailable")
_secret_env = importlib.util.module_from_spec(_secret_spec)
sys.modules[_secret_spec.name] = _secret_env
_secret_spec.loader.exec_module(_secret_env)

_configured_root = os.environ.get("A1OS_ROOT")
ROOT = str(
    _root_resolver.resolve_root(
        SCRIPT_ROOT if _configured_root is None else _configured_root
    )
)
_service_config_errors = _root_resolver.validate_services_config(ROOT)
if _service_config_errors:
    raise RuntimeError(
        "A1OS service configuration is invalid: "
        + "; ".join(_service_config_errors)
    )
REGISTRY = os.path.join(ROOT, "ops/services.json")
STATUS_FILE = os.path.join(ROOT, "state/reconciler-status.json")
LOG_FILE = os.path.join(ROOT, "logs/reconciler.log")

PROBE_TIMEOUT = 5
ADAPTER_TIMEOUT = 120
MAX_RETRIES = 3


def log(msg: str) -> None:
    ts = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(LOG_FILE, "a") as fh:
        fh.write(f"{ts} {msg}\n")


def probe(url: str):
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=PROBE_TIMEOUT) as resp:
            return resp.status
    except Exception:
        return None


def _get_approval_token():
    """Return the approval token from the process environment or protected file.

    The file path is supplied through A1OS_RECONCILER_APPROVAL_FILE. Invalid
    configuration fails closed without logging or returning file contents.
    """
    token = os.environ.get("A1OS_RECONCILER_APPROVAL_TOKEN")
    if token:
        return token
    secret_file = os.environ.get("A1OS_RECONCILER_APPROVAL_FILE")
    if not secret_file:
        return None
    try:
        return _secret_env.load_secret_file(
            secret_file, "A1OS_RECONCILER_APPROVAL_TOKEN"
        )
    except _secret_env.SecretConfigError:
        return None


def run_adapter(service):
    adapter = service.get("adapter", [])

    if service.get("type") == "observer":
        return "observer-only"

    # Explicitly disabled authority cannot be overridden by an approval token.
    if service.get("restart_authority") is False:
        return "restart-authority-disabled"

    if not isinstance(adapter, (list, tuple)) or not adapter:
        return "no-adapter"

    # Adapter execution is disabled unless a protected local approval token
    # is supplied. The token is never inherited by the child process.
    token = _get_approval_token()
    if not token:
        return "adapter-blocked"

    command = [str(part) for part in adapter]
    if not command[0]:
        return "adapter-invalid"
    if not os.path.isabs(command[0]):
        command[0] = os.path.join(ROOT, command[0])

    adapter_path = os.path.realpath(command[0])
    root_path = os.path.realpath(ROOT)
    if not adapter_path.startswith(root_path + os.sep):
        return "adapter-invalid"
    if not os.path.isfile(adapter_path) or not os.access(adapter_path, os.X_OK):
        return "adapter-missing"
    command[0] = adapter_path

    child_environment = os.environ.copy()
    child_environment.pop("A1OS_RECONCILER_APPROVAL_TOKEN", None)
    child_environment.pop("A1OS_RECONCILER_APPROVAL_FILE", None)
    try:
        result = subprocess.run(
            command,
            cwd=ROOT,
            env=child_environment,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=ADAPTER_TIMEOUT,
            close_fds=True,
        )
    except subprocess.TimeoutExpired:
        return "adapter-timeout"
    except OSError as exc:
        log(
            f"adapter failed service={service.get('name', 'unknown')} "
            f"error_type={type(exc).__name__}"
        )
        return "adapter-failed"

    if result.returncode == 0:
        return "adapter-ok"
    log(
        f"adapter failed service={service.get('name', 'unknown')} "
        f"exit={result.returncode}"
    )
    return "adapter-failed"

def external_status(observer_url: str) -> dict:
    if not observer_url:
        return {}
    try:
        req = urllib.request.Request(observer_url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=PROBE_TIMEOUT) as resp:
            data = json.loads(resp.read().decode())
        return {svc["name"]: svc["status"] for svc in data.get("services", [])}
    except Exception as exc:
        log(f"external observer unavailable: {exc}")
        return {}


def main() -> int:
    os.umask(0o077)
    os.makedirs(os.path.join(ROOT, "state"), exist_ok=True)
    os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)

    with open(REGISTRY) as fh:
        registry = json.load(fh)
    services = sorted(registry["services"], key=lambda s: s.get("boot_order", 999))
    external = external_status(registry.get("external_observer", ""))

    results = []
    failed = False
    for svc in services:
        name = svc["name"]

        # Observers never participate in lifecycle control
        if svc.get("type") == "observer":
            results.append({
                "name": name,
                "status": "observer"
            })
            print(f"PASS service={name} observer-only", flush=True)
            continue

        url = svc["health_local"]
        status = probe(url)

        if status is not None:
            entry = {
                "name": name,
                "status": "ok",
                "http": status
            }

            if external.get(name) == "down":
                entry["external"] = "down"
                print(
                    f"WARN service={name} external=down (local ok)",
                    flush=True
                )
            else:
                print(
                    f"PASS service={name}",
                    flush=True
                )

            results.append(entry)
            continue

        adapter_result = run_adapter(svc)

        recovered_status = None
        recovery_probes = 0

        if adapter_result == "adapter-ok":
            for _ in range(MAX_RETRIES):
                recovery_probes += 1
                recovered_status = probe(url)

                if recovered_status is not None:
                    break

                time.sleep(3)

        if recovered_status is not None:
            results.append({
                "name": name,
                "status": "recovered",
                "http": recovered_status,
                "adapter": adapter_result,
                "recovery_probes": recovery_probes,
            })
            print(
                f"RECOVERED service={name} adapter={adapter_result} "
                f"recovery_probes={recovery_probes}",
                flush=True
            )
        else:
            failed = True
            results.append({
                "name": name,
                "status": "down",
                "adapter": adapter_result,
                "recovery_probes": recovery_probes,
            })
            print(
                f"FAIL service={name} recovery-failed adapter={adapter_result}",
                flush=True
            )

    with open(STATUS_FILE, "w") as fh:
        json.dump(
            {
                "generated_at": datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "overall": "down" if failed else "ok",
                "services": results,
            },
            fh,
            indent=2,
        )
    os.chmod(STATUS_FILE, 0o600)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
