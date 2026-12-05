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
        config={"services": [
            {"name": "core", "type": "control-plane", "port": 3011, "health_local": "http://127.0.0.1:3011/health"},
            {"name": "app", "type": "application", "port": 3012, "health_local": "http://127.0.0.1:3012/"},
            {"name": "api", "type": "application", "port": 3013, "health_local": "http://127.0.0.1:3013/health"},
            {"name": "observer", "type": "observer"},
        ]},
    )

    assert snapshot["scope"] == "loopback-only"
    assert snapshot["ownership_verified"] is False
    assert set(snapshot["ports"]) == {"3011", "3012", "3013"}
    assert snapshot["ports"]["3011"]["health"]["http_status"] == 200
    assert "health" in snapshot["ports"]["3012"]
    assert "8080" not in snapshot["ports"]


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



def test_local_services_reject_duplicate_ports_and_exclude_observers():
    config = {"services": [
        {"name": "core", "type": "control-plane", "port": 3011, "health_local": "http://127.0.0.1:3011/health"},
        {"name": "observer", "type": "observer", "port": None, "health_local": "external"},
    ]}
    assert [item["name"] for item in probe.local_services(config)] == ["core"]
    config["services"].append(
        {"name": "duplicate", "type": "application", "port": 3011, "health_local": "http://127.0.0.1:3011/"}
    )
    with pytest.raises(ValueError, match="unique ports"):
        probe.local_services(config)
