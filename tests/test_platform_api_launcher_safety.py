"""Shell syntax and ownership checks for platform launch adapters."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = (
    ROOT / "ops" / "a1os-core-launch.sh",
    ROOT / "ops" / "a1os-production-watchdog.sh",
    ROOT / "ops" / "adapters" / "restart-core.sh",
    ROOT / "ops" / "adapters" / "restart-platform-api.sh",
    ROOT / "runtime" / "a1os-platform-api" / "run-production.sh",
)


def test_runtime_shell_scripts_parse_with_bash():
    for script in SCRIPTS:
        result = subprocess.run(
            ["bash", "-n", str(script)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, f"{script}: {result.stderr}"


def test_platform_api_adapter_refuses_unverified_port_owners():
    adapter = (ROOT / "ops" / "adapters" / "restart-platform-api.sh").read_text(
        encoding="utf-8"
    )
    assert "pkill" not in adapter
    assert "kill -9" not in adapter
    assert '"/proc/$pid/cmdline"' in adapter
    assert '"/proc/$pid/cwd"' in adapter
    assert "uvicorn api.app:app" in adapter
    assert 'a1os-port-guard.py' in adapter
    assert 'kill -TERM "$pid"' in adapter


def test_platform_api_launcher_uses_its_own_checkout():
    launcher = (
        ROOT / "runtime" / "a1os-platform-api" / "run-production.sh"
    ).read_text(encoding="utf-8")
    assert 'BASH_SOURCE[0]' in launcher
    assert 'cd "$APP_ROOT"' in launcher
    assert "A1OS_RESTORED" not in launcher
