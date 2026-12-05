import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

MODULE_PATH = Path(__file__).parents[1] / "ops" / "a1os-connection-handler.py"
SPEC = importlib.util.spec_from_file_location("a1os_connection_handler", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class FakeSocket:
    def __init__(self, *args):
        self.closed = False
        self.connected = None
        self.sent = None

    def settimeout(self, value):
        self.timeout = value

    def connect(self, address):
        self.connected = address

    def sendall(self, payload):
        self.sent = payload

    def close(self):
        self.closed = True


class ConnectionHandlerTests(unittest.TestCase):
    def test_probe_verifies_new_socket_fd_in_expected_process(self):
        snapshots = iter([{"socket:[10]"}, {"socket:[10]", "socket:[11]"}])
        client = FakeSocket()
        result = MODULE.probe_connection_handler(
            123, 3011, Path("/proc"),
            fd_reader=lambda pid, root: next(snapshots),
            socket_factory=lambda *args: client,
            sleeper=lambda _: None,
            attempts=2,
        )
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["accepted_socket_fds"], ["socket:[11]"])
        self.assertFalse(result["listener_ownership_verified"])
        self.assertTrue(client.closed)

    def test_probe_does_not_claim_success_without_fd_delta(self):
        client = FakeSocket()
        result = MODULE.probe_connection_handler(
            123, 3011, Path("/proc"),
            fd_reader=lambda pid, root: {"socket:[10]"},
            socket_factory=lambda *args: client,
            sleeper=lambda _: None,
            attempts=2,
        )
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], "no_process_fd_evidence")
        self.assertFalse(result["listener_ownership_verified"])

    def test_probe_reports_connect_failure(self):
        class FailedSocket(FakeSocket):
            def connect(self, address):
                raise OSError("refused")

        result = MODULE.probe_connection_handler(
            123, 3011, Path("/proc"),
            fd_reader=lambda pid, root: set(),
            socket_factory=lambda *args: FailedSocket(),
            sleeper=lambda _: None,
        )
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["reason"], "connection_probe_failed")

    def test_verify_skips_observer_and_uses_verified_process_identity(self):
        config = {"services": [
            {"name": "core", "port": 3011, "process_identity": {}},
            {"name": "observer", "type": "observer"},
        ]}
        process = {"pid": 123}
        with patch.object(
            MODULE._IDENTITY, "verify_service",
            return_value={"status": "verified", "pid": 123},
        ), patch.object(
            MODULE, "probe_connection_handler",
            return_value={"status": "verified", "pid": 123},
        ):
            report = MODULE.verify(config, [process])
        self.assertTrue(report["passed"])
        self.assertFalse(report["listener_ownership_verified"])
        self.assertEqual(len(report["services"]), 1)


if __name__ == "__main__":
    unittest.main()
