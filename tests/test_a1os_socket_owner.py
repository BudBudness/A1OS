import importlib.util
from pathlib import Path
from types import SimpleNamespace

MODULE_PATH = Path(__file__).parents[1] / "ops" / "a1os-socket-owner.py"
SPEC = importlib.util.spec_from_file_location("a1os_socket_owner", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def fake_runner(stdout="", returncode=0):
    def run(*args, **kwargs):
        return SimpleNamespace(stdout=stdout, returncode=returncode)
    return run


def test_listener_pids_returns_unique_sorted_pids():
    assert MODULE.listener_pids(3011, fake_runner("41\n41\n42\n")) == [41, 42]


def test_listener_pids_accepts_no_listener():
    assert MODULE.listener_pids(3011, fake_runner("", 1)) == []


def test_listener_pids_rejects_non_pid_output():
    try:
        MODULE.listener_pids(3011, fake_runner("python\n"))
    except RuntimeError as exc:
        assert str(exc) == "lsof_returned_invalid_pid"
    else:
        raise AssertionError("invalid lsof output was accepted")


def test_listener_pids_rejects_tool_failure():
    try:
        MODULE.listener_pids(3011, fake_runner("", 2))
    except RuntimeError as exc:
        assert str(exc) == "lsof_failed_exit_2"
    else:
        raise AssertionError("lsof failure was accepted")
