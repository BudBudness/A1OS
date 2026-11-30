"""Run the watchdog in a temporary checkout with all external commands stubbed."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
WATCHDOG_SOURCE = ROOT / "ops" / "a1os-production-watchdog.sh"


def write_executable(path: Path, contents: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8")
    path.chmod(0o700)


def prepare_watchdog_fixture(tmp_path: Path, *, fail_public: bool = False):
    home = tmp_path / "home"
    temp_path = home / "A1OS"
    bin_dir = tmp_path / "mock-bin"
    log_dir = temp_path / "logs"
    db_path = (
        temp_path
        / "runtime/a1os-platform-api/deployments/a1os-platform/data/a1os-platform.db"
    )
    topic_file = home / ".a1os" / "ntfy.topic"
    call_log = tmp_path / "mock-command-calls.txt"

    watchdog_copy = temp_path / "ops" / "a1os-production-watchdog.sh"
    watchdog_copy.parent.mkdir(parents=True)
    source = WATCHDOG_SOURCE.read_text(encoding="utf-8")
    source = source.replace(
        'export PATH="/data/data/com.termux/files/usr/bin:$PATH"',
        'export PATH="$PATH"',
    )
    watchdog_copy.write_text(source, encoding="utf-8")
    watchdog_copy.chmod(0o700)
    assert watchdog_copy.is_file()

    log_dir.mkdir(parents=True)
    db_path.parent.mkdir(parents=True)
    db_path.touch()
    topic_file.parent.mkdir(parents=True)
    topic_file.write_text("fixture-only-topic\n", encoding="utf-8")
    approval_file = home / ".config" / "a1os" / "reconciler-approval.env"
    approval_file.parent.mkdir(parents=True, mode=0o700)
    approval_file.write_text("A1OS_RECONCILER_APPROVAL_TOKEN=fixture-only-token\n", encoding="utf-8")
    approval_file.chmod(0o600)
    canonical_root = temp_path
    (canonical_root / ".git").mkdir(parents=True)
    canonical_ops = canonical_root / "ops"
    canonical_ops.mkdir(parents=True, exist_ok=True)
    (canonical_ops / "services.json").write_text(
        json.dumps(
            {
                "services": [
                    {
                        "name": "fixture",
                        "type": "observer",
                        "health_local": "external",
                        "database": None,
                        "adapter": [],
                    }
                ],
                "external_observer": None,
            }
        ),
        encoding="utf-8",
    )
    reconciler = canonical_ops / "a1os-reconciler.py"
    shutil.copy2(ROOT / "ops" / "a1os-reconciler.py", reconciler)
    for helper in ("a1os_root.py", "a1os_secret_env.py"):
        destination = canonical_root / "scripts" / "control-plane" / helper
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "scripts" / "control-plane" / helper, destination)
    env_root = str(canonical_root)

    write_executable(
        bin_dir / "python3",
        '#!/bin/sh\nprintf "APPROVAL_FILE=%s\\n" "$A1OS_RECONCILER_APPROVAL_FILE" >> "$MOCK_CALL_LOG"\nprintf "PASS service=fixture observer-only\\n"\n',
    )
    write_executable(
        bin_dir / "timeout",
        "#!/bin/sh\nshift\nexec \"$@\"\n",
    )
    write_executable(
        bin_dir / "curl",
        "#!/bin/sh\n"
        "for arg do url=$arg; done\n"
        "printf '%s\\n' \"$url\" >> \"$MOCK_CALL_LOG\"\n"
        "case \"$url\" in\n"
        "  */organizations) printf '401';;\n"
        "  https://ntfy.sh/*) printf '200';;\n"
        "  https://* ) if [ \"${MOCK_FAIL_PUBLIC:-0}\" = 1 ]; then printf '503'; else printf '200'; fi;;\n"
        "  *) printf '200';;\n"
        "esac\n",
    )
    write_executable(
        bin_dir / "sv",
        "#!/bin/sh\nprintf 'run: cloudflared: (pid 42) 1s\\n'\n",
    )
    write_executable(bin_dir / "sqlite3", "#!/bin/sh\nprintf 'ok\\n'\n")

    env = os.environ.copy()
    env.update(
        {
            "HOME": str(home),
            "A1OS_ROOT": env_root,
            "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
            "MOCK_CALL_LOG": str(call_log),
            "MOCK_FAIL_PUBLIC": "1" if fail_public else "0",
        }
    )
    return watchdog_copy, env, temp_path, call_log


@pytest.mark.parametrize("fail_public", [False, True])
def test_watchdog_isolated_health_and_alert_paths(tmp_path, fail_public):
    watchdog, env, runtime_root, call_log = prepare_watchdog_fixture(
        tmp_path, fail_public=fail_public
    )
    result = subprocess.run(
        ["bash", str(watchdog)],
        cwd=runtime_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )

    expected_code = 1 if fail_public else 0
    assert result.returncode == expected_code, result.stderr + result.stdout
    watchdog_log = (runtime_root / "logs" / "production-watchdog.log").read_text(
        encoding="utf-8"
    )
    calls = call_log.read_text(encoding="utf-8").splitlines()
    assert "local-platform-health" in watchdog_log
    assert f"APPROVAL_FILE={env['HOME']}/.config/a1os/reconciler-approval.env" in calls
    assert "PRAGMA integrity_check" not in watchdog_log
    assert any("little-oaks.pyongcity.org" in call for call in calls)
    if fail_public:
        assert "FAIL public-little-oaks-static" in watchdog_log
        assert "https://ntfy.sh/fixture-only-topic" in calls
    else:
        assert "PASS public-little-oaks-static" in watchdog_log
        assert not any("ntfy.sh" in call for call in calls)


def test_watchdog_lock_prevents_overlapping_reconciliation(tmp_path):
    watchdog, env, runtime_root, _call_log = prepare_watchdog_fixture(tmp_path)
    lock_path = runtime_root / ".locks" / "production-watchdog.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)

    with lock_path.open("w") as held_lock:
        # Hold the watchdog's actual lock in the test process.
        import fcntl

        fcntl.flock(held_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = subprocess.run(
            ["bash", str(watchdog)],
            cwd=runtime_root,
            env=env,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        assert result.returncode == 0
        assert not (runtime_root / "logs" / "production-watchdog.log").exists()
