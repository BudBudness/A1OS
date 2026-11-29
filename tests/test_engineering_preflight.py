"""Deterministic engineering preflight entrypoint tests."""
from __future__ import annotations
import contextlib
import io
import subprocess
import sys
import unittest
from unittest.mock import patch
from tools.a1os_factory import engine_runtime

class EngineeringPreflightTests(unittest.TestCase):
    @patch("tools.a1os_factory.engine_runtime.subprocess.run")
    def test_preflight_emits_engineering_receipt(self, run):
        run.return_value = subprocess.CompletedProcess(args=["python"], returncode=0, stdout="A1OS_ENGINEERING_PREFLIGHT=PASS\n", stderr="")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            engine_runtime.require_engineering_preflight("tools/a1os_factory/")
        self.assertIn("A1OS_ENGINEERING_PREFLIGHT=PASS", output.getvalue())
        args = run.call_args.args[0]
        self.assertIn("check_engineering_contract.py", args[1])
        self.assertIn("--preflight", args)
        self.assertEqual(args[-1], "tools/a1os_factory/")

    @patch("tools.a1os_factory.engine_runtime.subprocess.run")
    def test_failed_preflight_stops_execution(self, run):
        run.return_value = subprocess.CompletedProcess(args=["python"], returncode=1, stdout="", stderr="blocked")
        with self.assertRaises(SystemExit) as raised:
            engine_runtime.require_engineering_preflight("core/")
        self.assertEqual(raised.exception.code, 1)

    @patch("tools.a1os_factory.engine_runtime.FactoryEngine.run")
    @patch("tools.a1os_factory.engine_runtime.require_engineering_preflight")
    def test_factory_cli_checks_contract_before_execution(self, preflight, run):
        run.return_value = {"status":"planned"}
        engine = engine_runtime.make_engine("test","test")
        old_argv=sys.argv
        try:
            sys.argv=["engine","sample-product"]
            with contextlib.redirect_stdout(io.StringIO()):
                engine_runtime.cli(engine)
        finally:
            sys.argv=old_argv
        preflight.assert_called_once_with("tools/a1os_factory/")
        run.assert_called_once_with("sample-product",{})

if __name__ == "__main__":
    unittest.main()
