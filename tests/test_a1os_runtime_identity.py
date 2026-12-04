"""Unittest coverage for read-only procfs process identity verification."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "a1os_runtime_identity", ROOT / "ops" / "a1os-runtime-identity.py"
)
assert SPEC and SPEC.loader
identity = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(identity)


def process(pid, cmd, cwd="/tmp/a1os", exe="/usr/bin/python3"):
    argv = cmd.split()
    if argv and argv[0] == "python3":
        argv[0] = "/usr/bin/python3"
        cmd = " ".join(argv)
    return {
        "pid": pid, "argv": argv, "cmdline": cmd,
        "cwd": cwd, "exe": exe, "starttime": str(pid * 10),
    }


def service():
    return {
        "name": "a1os-core",
        "process_identity": {
            "executable": "/usr/bin/python3",
            "cwd": "/tmp/a1os",
            "argv_contains": ["uvicorn", "core.api:app", "--port 3011"],
        },
    }


class RuntimeIdentityTests(unittest.TestCase):
    def test_verifies_one_exact_process(self):
        result = identity.verify_service(
            service(), [process(101, "python3 -m uvicorn core.api:app --port 3011")]
        )
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["pid"], 101)

    def test_accepts_symlinked_executable_via_argv_zero(self):
        result = identity.verify_service(
            service(),
            [process(101, "/usr/bin/python3 -m uvicorn core.api:app --port 3011",
                     exe="/usr/bin/python3.14")],
        )
        self.assertEqual(result["status"], "verified")

    def test_rejects_no_matching_process(self):
        result = identity.verify_service(service(), [])
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], "process_identity_not_unique")

    def test_rejects_ambiguous_processes(self):
        procs = [
            process(101, "python3 -m uvicorn core.api:app --port 3011"),
            process(102, "python3 -m uvicorn core.api:app --port 3011"),
        ]
        result = identity.verify_service(service(), procs)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["matches"], 2)

    def test_rejects_wrong_working_directory(self):
        result = identity.verify_service(
            service(),
            [process(101, "python3 -m uvicorn core.api:app --port 3011",
                     cwd="/tmp/other")],
        )
        self.assertEqual(result["status"], "blocked")

    def test_rejects_incomplete_identity_contract(self):
        result = identity.verify_service(
            {"name": "broken", "process_identity": {"executable": "python3"}}, []
        )
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], "identity_contract_incomplete")

    def test_matches_runit_service_by_service_cwd_and_command(self):
        little_oaks = {
            "name": "little-oaks",
            "process_identity": {
                "executable_names": ["python3"],
                "cwd_contains": ["/service/"],
                "argv_contains": [
                    "-m http.server 3012", "--bind 127.0.0.1",
                    "products/verticals/little-oaks",
                ],
            },
        }
        proc = process(
            301, "python3 -m http.server 3012 --bind 127.0.0.1 "
                 "--directory /home/user/A1OS/products/verticals/little-oaks",
            cwd="/home/user/.termux/service/little-oaks",
        )
        result = identity.verify_service(little_oaks, [proc])
        self.assertEqual(result["status"], "verified")

    def test_report_never_claims_socket_ownership(self):
        report = identity.verify_config(
            {"services": [service()]},
            [process(101, "python3 -m uvicorn core.api:app --port 3011")],
        )
        self.assertTrue(report["passed"])
        self.assertFalse(report["socket_ownership_verified"])

    def test_external_observer_is_skipped_not_treated_as_local_process(self):
        report = identity.verify_config(
            {"services": [service(), {"name": "edge", "type": "observer"}]},
            [process(101, "python3 -m uvicorn core.api:app --port 3011")],
        )
        self.assertTrue(report["passed"])
        self.assertEqual(report["services"][1]["status"], "skipped")


if __name__ == "__main__":
    unittest.main()
