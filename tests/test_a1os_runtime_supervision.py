from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

SCRIPT = Path(__file__).resolve().parents[1] / "ops" / "a1os-runtime-supervision.py"
SPEC = importlib.util.spec_from_file_location("a1os_runtime_supervision", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def test_runit_status_parser_requires_running_pid():
    assert MODULE.parse_runit_status("run: little-oaks: (pid 24126) 100s", "little-oaks") == 24126
    assert MODULE.parse_runit_status("down: little-oaks: 0s", "little-oaks") is None
    assert MODULE.parse_runit_status("run: another: (pid 24126) 100s", "little-oaks") is None


def test_core_launch_log_requires_launch_and_health_for_same_pid():
    log = (
        "2026-12-03T18:07:37Z launched uvicorn core.api:app pid 15201\n"
        "2026-12-03T18:07:50Z PASS core healthy on 127.0.0.1:3011 pid 15201\n"
    )
    assert MODULE.core_launch_timestamp(log, 15201) == "2026-12-03T18:07:37Z"
    assert MODULE.core_launch_timestamp(log, 99999) is None
    assert MODULE.core_launch_timestamp(log.replace("PASS core", "FAIL core"), 15201) is None


def test_health_probe_reports_http_success_and_failure():
    class Response:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *args): return False
    assert MODULE.probe_health("http://127.0.0.1:3011/v1/health", opener=lambda *a, **k: Response())["status"] == "healthy"
    assert MODULE.probe_health("http://127.0.0.1:3011/v1/health", opener=lambda *a, **k: (_ for _ in ()).throw(OSError()))["status"] == "blocked"


def test_supervision_config_requires_explicit_method():
    assert MODULE.validate_supervision({"name": "x", "supervision": {"kind": "runit", "service_name": "x"}}) == []
    assert MODULE.validate_supervision({"name": "x", "supervision": {"kind": "unknown"}})
