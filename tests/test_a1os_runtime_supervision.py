from __future__ import annotations

import importlib.util
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "ops" / "a1os-runtime-supervision.py"
SPEC = importlib.util.spec_from_file_location("a1os_runtime_supervision", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class RuntimeSupervisionTests(unittest.TestCase):
    def test_runit_status_parser_requires_running_pid(self):
        self.assertEqual(MODULE.parse_runit_status("run: little-oaks: (pid 24126) 100s", "little-oaks"), 24126)
        self.assertIsNone(MODULE.parse_runit_status("down: little-oaks: 0s", "little-oaks"))
        self.assertIsNone(MODULE.parse_runit_status("run: another: (pid 24126) 100s", "little-oaks"))

    def test_core_launch_log_requires_launch_and_health_for_same_pid(self):
        log = (
            "2026-12-03T18:07:37Z launched uvicorn core.api:app pid 15201\n"
            "2026-12-03T18:07:50Z PASS core healthy on 127.0.0.1:3011 pid 15201\n"
        )
        self.assertEqual(MODULE.core_launch_timestamp(log, 15201), "2026-12-03T18:07:37Z")
        self.assertIsNone(MODULE.core_launch_timestamp(log, 99999))
        self.assertIsNone(MODULE.core_launch_timestamp(log.replace("PASS core", "FAIL core"), 15201))

    def test_health_probe_reports_http_success_and_failure(self):
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False
        self.assertEqual(
            MODULE.probe_health("http://127.0.0.1:3011/v1/health", opener=lambda *a, **k: Response())["status"],
            "healthy",
        )
        def fail(*args, **kwargs):
            raise OSError()
        self.assertEqual(
            MODULE.probe_health("http://127.0.0.1:3011/v1/health", opener=fail)["status"],
            "blocked",
        )

    def test_process_start_epoch_uses_proc_uptime_without_btime(self):
        with tempfile.TemporaryDirectory() as directory:
            proc_root = Path(directory)
            (proc_root / "uptime").write_text("100.00 250.00\\n")
            with patch.object(MODULE.os, "sysconf", return_value=100), patch.object(MODULE.time, "time", return_value=1000.0):
                self.assertEqual(MODULE.process_start_epoch(123, "2000", proc_root), 920.0)

    def test_process_start_epoch_falls_back_to_clock_boottime_when_procfs_is_denied(self):
        with tempfile.TemporaryDirectory() as directory:
            proc_root = Path(directory)
            (proc_root / "uptime").mkdir()
            with patch.object(MODULE.os, "sysconf", return_value=100):
                with patch.object(MODULE.time, "clock_gettime", return_value=100.0):
                    with patch.object(MODULE.time, "time", return_value=1000.0):
                        self.assertEqual(MODULE.process_start_epoch(123, "2000", proc_root), 920.0)

    def test_process_start_epoch_fails_closed_when_both_clocks_are_unavailable(self):
        with tempfile.TemporaryDirectory() as directory:
            proc_root = Path(directory)
            (proc_root / "uptime").mkdir()
            with patch.object(MODULE.time, "clock_gettime", side_effect=OSError):
                self.assertIsNone(MODULE.process_start_epoch(123, "2000", proc_root))

    def test_supervision_config_requires_explicit_method(self):
        self.assertEqual(
            MODULE.validate_supervision({"name": "x", "supervision": {"kind": "runit", "service_name": "x"}}),
            [],
        )
        self.assertTrue(MODULE.validate_supervision({"name": "x", "supervision": {"kind": "unknown"}}))


if __name__ == "__main__":
    unittest.main()



if __name__ == "__main__":
    unittest.main()





def test_socket_ownership_is_required_and_pid_must_match():
        config = {"services": [
            {"name": "core", "type": "control-plane", "port": 3011,
             "health_local": "http://127.0.0.1:3011/health",
             "process_identity": {}, "supervision": {"kind": "launcher_pidfile",
             "pidfile": "state/core.pid", "launch_log": "logs/core.log"}}
        ]}
        processes = []
        def socket_ok(_config, _processes, **_kwargs):
            return {"passed": True, "services": [
                {"service": "core", "status": "verified", "pid": 42, "port": 3011}
            ]}
        with patch.object(MODULE, "inspect_processes", return_value=processes), \\
             patch.object(MODULE, "verify_core", return_value={
                 "service": "core", "status": "verified", "pid": 42
             }), \\
             patch.object(MODULE, "probe_health", return_value={"status": "healthy"}):
            report = MODULE.verify(config, Path("."), socket_verifier=socket_ok)
        assert report["socket_ownership_verified"] is True
        assert report["passed"] is True

        def wrong_owner(_config, _processes, **_kwargs):
            return {"passed": True, "services": [
                {"service": "core", "status": "verified", "pid": 99, "port": 3011}
            ]}
        with patch.object(MODULE, "inspect_processes", return_value=processes), \\
             patch.object(MODULE, "verify_core", return_value={
                 "service": "core", "status": "verified", "pid": 42
             }), \\
             patch.object(MODULE, "probe_health", return_value={"status": "healthy"}):
            report = MODULE.verify(config, Path("."), socket_verifier=wrong_owner)
        assert report["socket_ownership_verified"] is False
        assert report["passed"] is False
