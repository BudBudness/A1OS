"""Port guard and launcher refusal tests; all launcher effects stay in tmp."""

import importlib.util
import os
from pathlib import Path
import shutil
import socket
import subprocess


ROOT = Path(__file__).resolve().parents[1]
GUARD_PATH = ROOT / "ops" / "a1os-port-guard.py"
LAUNCHER_PATH = ROOT / "ops" / "a1os-core-launch.sh"
_spec = importlib.util.spec_from_file_location("a1os_port_guard", GUARD_PATH)
assert _spec is not None and _spec.loader is not None
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)


def test_guard_rejects_bound_port_and_accepts_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen(1)
        busy_port = occupied.getsockname()[1]
        assert not guard.port_is_available("127.0.0.1", busy_port)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reservation:
        reservation.bind(("127.0.0.1", 0))
        free_port = reservation.getsockname()[1]
    assert guard.port_is_available("127.0.0.1", free_port)


def test_guard_rejects_invalid_ports():
    assert not guard.port_is_available("127.0.0.1", 0)
    assert not guard.port_is_available("127.0.0.1", 65536)


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(0o700)


def test_core_launcher_refuses_when_ss_cannot_show_a_busy_port(tmp_path):
    home = tmp_path / "home"
    root = home / "A1OS"
    ops = root / "ops"
    ops.mkdir(parents=True)
    launcher = LAUNCHER_PATH.read_text(encoding="utf-8")
    system_path = 'export PATH="/data/data/com.termux/files/usr/bin:$PATH"'
    assert system_path in launcher
    (ops / LAUNCHER_PATH.name).write_text(
        launcher.replace(system_path, 'export PATH="$PATH"'), encoding="utf-8"
    )
    shutil.copy2(GUARD_PATH, ops / GUARD_PATH.name)
    (root / "core").mkdir()
    (root / "core" / "api.py").write_text("", encoding="utf-8")
    secret_helper = root / "scripts" / "control-plane" / "a1os_secret_env.py"
    secret_helper.parent.mkdir(parents=True)
    secret_helper.write_text("# test stub\n", encoding="utf-8")
    config = home / ".config" / "a1os" / "execute.env"
    config.parent.mkdir(parents=True)
    config.write_text("synthetic fixture only\n", encoding="utf-8")
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    guard_called = tmp_path / "guard-called"
    launch_attempted = tmp_path / "launch-attempted"
    _write_executable(
        fake_bin / "python3",
        "#!/bin/sh\n"
        "case \"$1\" in\n"
        f"  */a1os-port-guard.py) : > '{guard_called}'; exit 1 ;;\n"
        "esac\n"
        "case \"$*\" in\n"
        "  *--check*) exit 0 ;;\n"
        f"  *) : > '{launch_attempted}'; exit 90 ;;\n"
        "esac\n",
    )
    _write_executable(fake_bin / "ss", "#!/bin/sh\nexit 0\n")
    env = os.environ.copy()
    env.update(
        {
            "HOME": str(home),
            "PATH": f"{fake_bin}:{env.get('PATH', '')}",
        }
    )

    result = subprocess.run(
        ["/data/data/com.termux/files/usr/bin/bash", str(ops / LAUNCHER_PATH.name)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )

    assert result.returncode == 1
    assert guard_called.is_file()
    assert not launch_attempted.exists()
    log = (root / "logs" / "a1os-core-launch.log").read_text(encoding="utf-8")
    assert "REFUSED port 3011 is occupied or availability could not be verified" in log
