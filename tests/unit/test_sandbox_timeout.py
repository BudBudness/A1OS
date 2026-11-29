"""Regression test for bounded subprocess execution in the governed sandbox."""
import asyncio
from pathlib import Path
import sys
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / ".private"))

from core.execution.v2.security.sandbox import Sandbox


def test_sandbox_kills_subprocess_when_execution_timeout_expires():
    sandbox = Sandbox.__new__(Sandbox)
    request = SimpleNamespace(
        payload={
            "cmd_list": [
                sys.executable,
                "-c",
                "import time; time.sleep(5)",
            ],
            "timeout_seconds": 0.05,
        }
    )

    try:
        asyncio.run(sandbox._execute_command(request))
    except TimeoutError as exc:
        assert str(exc) == "adapter-timeout"
    else:
        raise AssertionError("sandbox did not enforce the execution timeout")
