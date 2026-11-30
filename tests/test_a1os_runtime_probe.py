"""Tests for the runtime probe's read-only evidence contract."""

import importlib.util
from pathlib import Path
import urllib.error

import pytest


ROOT = Path(__file__).resolve().parents[1]
PROBE_PATH = ROOT / "ops" / "a1os-runtime-probe.py"
_spec = importlib.util.spec_from_file_location("a1os_runtime_probe", PROBE_PATH)
assert _spec is not None and _spec.loader is not None
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)


def test_snapshot_reports_tcp_and_health_separately_without_ownership_claim():
    snapshot = probe.collect_snapshot(
        tcp_probe_fn=lambda port, _timeout: {"status": "reachable", "port": port},
        http_probe_fn=lambda url, _timeout: {
            "status": "responded",
            "http_status": 200,
            "url": url,
        },
    )

    assert snapshot["scope"] == "loopback-only"
    assert snapshot["ownership_verified"] is False
    assert set(snapshot["ports"]) == {"3011", "3012", "3013", "8080"}
    assert snapshot["ports"]["3011"]["health"]["http_status"] == 200
    assert "health" not in snapshot["ports"]["3012"]
    assert "health" not in snapshot["ports"]["8080"]


def test_tcp_probe_reports_reachability_and_closes_connection(monkeypatch):
    class Connection:
        closed = False

        def close(self):
            self.closed = True

    connection = Connection()
    monkeypatch.setattr(probe.socket, "create_connection", lambda *_a, **_kw: connection)

    assert probe.probe_tcp(3011, 1) == {"status": "reachable"}
    assert connection.closed


def test_http_probe_returns_status_without_reading_body(monkeypatch):
    class Response:
        status = 200
        closed = False

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.closed = True

        def read(self, *_args):
            raise AssertionError("response body must not be read")

    response = Response()
    monkeypatch.setattr(probe.urllib.request, "urlopen", lambda *_a, **_kw: response)

    assert probe.probe_http_status("http://127.0.0.1/health", 1) == {
        "status": "responded",
        "http_status": 200,
    }
    assert response.closed


def test_http_probe_reports_error_status_without_body(monkeypatch):
    error = urllib.error.HTTPError("http://127.0.0.1/health", 503, "unavailable", {}, None)
    monkeypatch.setattr(probe.urllib.request, "urlopen", lambda *_a, **_kw: (_ for _ in ()).throw(error))

    assert probe.probe_http_status("http://127.0.0.1/health", 1) == {
        "status": "responded",
        "http_status": 503,
    }


def test_snapshot_rejects_non_positive_timeout():
    with pytest.raises(ValueError, match="timeout must be positive"):
        probe.collect_snapshot(0)
