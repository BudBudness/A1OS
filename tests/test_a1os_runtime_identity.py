from __future__ import annotations

import importlib.util
import unittest
import tempfile
from unittest.mock import patch
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "ops" / "a1os-runtime-identity.py"
SPEC = importlib.util.spec_from_file_location("a1os_runtime_identity", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class RuntimeIdentityTests(unittest.TestCase):
    def setUp(self):
        self.service = {
            "name": "a1os-core",
            "process_identity": {
                "executable_names": ["python3.14"],
                "cwd": "/home/A1OS",
                "argv_contains": ["uvicorn", "core.api:app", "--port 3011"],
            },
        }
        self.process = {
            "pid": 123,
            "argv": ["python3", "-m", "uvicorn", "core.api:app", "--port", "3011"],
            "cmdline": "python3 -m uvicorn core.api:app --port 3011",
            "cwd": "/home/A1OS",
            "exe": "/usr/bin/python3.14",
            "starttime": "999",
        }

    def test_procfs_cmdline_is_split_on_nul_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            process_dir = Path(directory) / "123"
            process_dir.mkdir()
            (process_dir / "cmdline").write_bytes(
                b"/usr/bin/python3\0-m\0uvicorn\0core.api:app\0"
            )
            (process_dir / "stat").write_text(
                "123 (python3) S " + " ".join(str(i) for i in range(20))
            )
            def fake_readlink(path):
                return "/home/A1OS" if str(path).endswith("/cwd") else "/usr/bin/python3.14"
            with patch.object(MODULE.os, "readlink", side_effect=fake_readlink):
                result = MODULE._read_process(123, Path(directory))
        self.assertEqual(result["argv"], ["/usr/bin/python3", "-m", "uvicorn", "core.api:app"])
        self.assertEqual(result["starttime"], "19")
    def test_unique_process_identity_verified(self):
        result = MODULE.verify_service(self.service, [self.process])
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["pid"], 123)

    def test_ambiguous_identity_blocked(self):
        result = MODULE.verify_service(self.service, [self.process, dict(self.process, pid=124)])
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], "process_identity_not_unique")

    def test_missing_identity_blocked(self):
        result = MODULE.verify_service({"name": "missing"}, [self.process])
        self.assertEqual(result["reason"], "process_identity_not_declared")

    def test_observer_is_skipped_and_socket_ownership_not_claimed(self):
        result = MODULE.verify_config(
            {"services": [{"name": "edge", "type": "observer"}]}, []
        )
        self.assertTrue(result["passed"])
        self.assertFalse(result["socket_ownership_verified"])
        self.assertEqual(result["services"][0]["status"], "skipped")


if __name__ == "__main__":
    unittest.main()
