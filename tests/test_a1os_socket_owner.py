import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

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



def test_ss_listener_pids_extracts_listener_pid():
    output = 'LISTEN 0 128 127.0.0.1:3011 0.0.0.0:* users:(("python3",pid=41,fd=5))\\n'
    assert MODULE.ss_listener_pids(3011, fake_runner(output)) == [41]


def test_ss_listener_pids_handles_ipv6_and_multiple_owners():
    output = ('LISTEN 0 128 [::1]:3011 [::]:* users:(("python3",pid=41,fd=5))\\n'
              'LISTEN 0 128 127.0.0.1:3011 0.0.0.0:* users:(("python3",pid=42,fd=6))\\n')
    assert MODULE.ss_listener_pids(3011, fake_runner(output)) == [41, 42]


def test_ss_listener_pids_returns_none_when_process_metadata_is_hidden():
    output = 'LISTEN 0 128 127.0.0.1:3011 0.0.0.0:*\\n'
    assert MODULE.ss_listener_pids(3011, fake_runner(output)) is None


def test_verify_uses_ss_when_procfs_net_tables_are_denied():
    service = {"name": "a1os-core", "port": 3011}
    identity = {"status": "verified", "pid": 41}
    with patch.object(MODULE, "proc_listener_pids", return_value=None), \
         patch.object(MODULE, "ss_listener_pids", return_value=[41]), \
         patch.object(MODULE, "verify_service", return_value=identity):
        report = MODULE.verify({"services": [service]}, [])
    assert report["passed"] is True
    assert report["services"][0]["ownership_method"] == "ss-inet-diag-listener-pid"


def test_proc_listener_pids_maps_socket_inode_to_process_fd(tmp_path):

    proc = tmp_path / "proc"
    process = proc / "123"
    fd = process / "fd"
    net = process / "net"
    fd.mkdir(parents=True)
    net.mkdir(parents=True)
    (fd / "7").symlink_to("socket:[98765]")
    (net / "tcp").write_text(
        "sl local_address rem_address st tx_queue rx_queue tr tm->when retrnsmt uid timeout inode\n"
        "0: 0100007F:0BC3 00000000:0000 0A 00000000:00000000 00:00000000 00000000 1000 0 98765\n"
    )
    assert MODULE.proc_listener_pids(3011, proc) == [123]



def test_pidfd_listener_fds_detects_actual_listening_socket(tmp_path):
    import os
    import socket

    proc = tmp_path / "proc"
    fd_dir = proc / "123" / "fd"
    fd_dir.mkdir(parents=True)
    (fd_dir / "7").symlink_to("socket:[98765]")
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]
    try:
        result = MODULE.pidfd_listener_fds(
            123, port, proc,
            duplicator=lambda pid, fd: os.dup(listener.fileno()),
        )
        assert result == [7]
    finally:
        listener.close()


def test_pidfd_listener_fds_rejects_connected_non_listener_socket(tmp_path):
    import os
    import socket

    proc = tmp_path / "proc"
    fd_dir = proc / "123" / "fd"
    fd_dir.mkdir(parents=True)
    (fd_dir / "8").symlink_to("socket:[98766]")
    left, right = socket.socketpair()
    try:
        result = MODULE.pidfd_listener_fds(
            123, 3011, proc,
            duplicator=lambda pid, fd: os.dup(left.fileno()),
        )
        assert result == []
    finally:
        left.close()
        right.close()


def test_pidfd_listener_fds_fails_closed_when_pidfd_getfd_is_denied(tmp_path):
    proc = tmp_path / "proc"
    fd_dir = proc / "123" / "fd"
    fd_dir.mkdir(parents=True)
    (fd_dir / "7").symlink_to("socket:[98765]")
    def denied(pid, fd):
        raise PermissionError("pidfd_getfd denied")
    assert MODULE.pidfd_listener_fds(123, 3011, proc, duplicator=denied) is None


def test_verify_uses_pidfd_listener_ownership_when_proc_net_and_ss_are_unavailable():
    service = {"name": "a1os-core", "port": 3011}
    identity = {"status": "verified", "pid": 41}
    with patch.object(MODULE, "proc_listener_pids", return_value=None), \\
         patch.object(MODULE, "pidfd_listener_fds", return_value=[5]), \\
         patch.object(MODULE, "ss_listener_pids", return_value=None), \\
         patch.object(MODULE, "verify_service", return_value=identity):
        report = MODULE.verify({"services": [service]}, [], runner=fake_runner())
    assert report["passed"] is True
    assert report["services"][0]["pid"] == 41
    assert report["services"][0]["ownership_method"] == "pidfd-getfd-so-acceptconn"

def test_proc_listener_pids_returns_none_when_procfs_is_unavailable(tmp_path):
    assert MODULE.proc_listener_pids(3011, tmp_path / "missing") is None


def test_verify_falls_back_to_lsof_when_procfs_scan_is_empty():
    service = {"name": "a1os-core", "port": 3011}
    identity = {"status": "verified", "pid": 41}
    with patch.object(MODULE, "proc_listener_pids", return_value=[]), \
         patch.object(MODULE, "ss_listener_pids", return_value=None), \
         patch.object(MODULE, "verify_service", return_value=identity):
        report = MODULE.verify(
            {"services": [service]}, [], runner=fake_runner("41\n")
        )
    assert report["passed"] is True
    assert report["services"][0]["status"] == "verified"
    assert report["services"][0]["ownership_method"] == (
        "lsof-listener-pid"
    )

def test_verify_handles_unavailable_procfs_and_empty_lsof_result():
    service = {"name": "a1os-core", "port": 3011}
    identity = {"status": "verified", "pid": 41}
    with patch.object(MODULE, "proc_listener_pids", return_value=None), \
         patch.object(MODULE, "ss_listener_pids", return_value=None), \
         patch.object(MODULE, "verify_service", return_value=identity):
        report = MODULE.verify(
            {"services": [service]}, [], runner=fake_runner("", 1)
        )
    assert report["passed"] is False
    assert report["services"][0]["status"] == "blocked"
    assert report["services"][0]["reason"] == "listener_count_not_one"
    assert report["services"][0]["listener_pids"] == []

def test_verify_blocks_multiple_listener_processes():
    service = {"name": "a1os-core", "port": 3011}
    identity = {"status": "verified", "pid": 41}
    with patch.object(MODULE, "proc_listener_pids", return_value=[41, 42]), \
         patch.object(MODULE, "verify_service", return_value=identity):
        report = MODULE.verify({"services": [service]}, [])
    assert report["passed"] is False
    assert report["services"][0]["reason"] == "listener_count_not_one"
    assert report["services"][0]["listener_pids"] == [41, 42]


def test_verify_blocks_listener_owned_by_wrong_process():
    service = {"name": "a1os-core", "port": 3011}
    identity = {"status": "verified", "pid": 41}
    with patch.object(MODULE, "proc_listener_pids", return_value=[42]), \
         patch.object(MODULE, "verify_service", return_value=identity):
        report = MODULE.verify({"services": [service]}, [])
    assert report["passed"] is False
    assert report["services"][0]["reason"] == "listener_pid_identity_mismatch"


def test_verify_skips_external_observer():
    observer = {"name": "cloudflare-edge-observer", "type": "observer"}
    report = MODULE.verify({"services": [observer]}, [])
    assert report["passed"] is False
    assert report["services"] == []


def test_verify_blocks_invalid_or_missing_port():
    for port in (None, 0, 65536, "3011"):
        service = {"name": "invalid", "port": port}
        report = MODULE.verify({"services": [service]}, [])
        assert report["passed"] is False
        assert report["services"][0]["reason"] == "port_not_declared"


def test_verify_blocks_lsof_listener_identity_mismatch():
    service = {"name": "a1os-core", "port": 3011}
    identity = {"status": "verified", "pid": 41}
    with patch.object(MODULE, "proc_listener_pids", return_value=[]), \
         patch.object(MODULE, "ss_listener_pids", return_value=None), \
         patch.object(MODULE, "verify_service", return_value=identity):
        report = MODULE.verify(
            {"services": [service]}, [], runner=fake_runner("42\n")
        )
    assert report["passed"] is False
    assert report["services"][0]["reason"] == "listener_pid_identity_mismatch"
