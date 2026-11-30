"""Tests for explicit, ambiguity-safe A1OS root resolution."""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
RESOLVER_PATH = ROOT / "scripts" / "control-plane" / "a1os_root.py"
_spec = importlib.util.spec_from_file_location("a1os_root_resolver", RESOLVER_PATH)
assert _spec is not None and _spec.loader is not None
resolver = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(resolver)


def make_checkout(path: Path, *, adapter: str = "ops/adapters/restart-api.sh") -> Path:
    (path / ".git").mkdir(parents=True)
    (path / "ops" / "adapters").mkdir(parents=True)
    (path / adapter).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    config = {
        "services": [
            {
                "name": "api",
                "health_local": "http://127.0.0.1:3013/health",
                "database": "runtime/api/data.db",
                "adapter": [adapter],
            }
        ]
    }
    (path / "ops" / "services.json").write_text(json.dumps(config), encoding="utf-8")
    return path


@pytest.mark.parametrize("checkout_name", ["A1OS", "A1OS_RESTORED"])
def test_explicit_root_resolves_both_supported_checkout_names(tmp_path, checkout_name):
    checkout = make_checkout(tmp_path / checkout_name)

    assert resolver.resolve_root(checkout) == checkout.resolve()
    assert resolver.validate_services_config(checkout) == []


def test_single_detected_checkout_resolves(tmp_path):
    checkout = make_checkout(tmp_path / "A1OS")

    assert resolver.resolve_root(home=tmp_path, environ={}) == checkout.resolve()


def test_cli_print_root_emits_machine_readable_path(tmp_path):
    checkout = make_checkout(tmp_path / "A1OS")
    result = subprocess.run(
        [sys.executable, str(RESOLVER_PATH), "--root", str(checkout), "--print-root"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert result.stdout.strip() == str(checkout.resolve())


def test_missing_checkout_fails_clearly(tmp_path):
    with pytest.raises(resolver.RootResolutionError, match="no A1OS checkout found"):
        resolver.resolve_root(home=tmp_path, environ={})


def test_both_checkouts_are_ambiguous_without_explicit_selection(tmp_path):
    make_checkout(tmp_path / "A1OS")
    make_checkout(tmp_path / "A1OS_RESTORED")

    with pytest.raises(resolver.RootResolutionError, match="ambiguous A1OS checkouts"):
        resolver.resolve_root(home=tmp_path, environ={})


@pytest.mark.parametrize("bad_path", ["/tmp/external.db", "../../outside.db"])
def test_service_config_rejects_database_paths_outside_root(tmp_path, bad_path):
    checkout = make_checkout(tmp_path / "A1OS")
    config_path = checkout / "ops" / "services.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["services"][0]["database"] = bad_path
    config_path.write_text(json.dumps(config), encoding="utf-8")

    errors = resolver.validate_services_config(checkout)
    assert any("database" in error for error in errors)


def test_service_config_rejects_duplicate_health_ports(tmp_path):
    checkout = make_checkout(tmp_path / "A1OS")
    config_path = checkout / "ops" / "services.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["services"].append(
        {
            "name": "second-api",
            "health_local": "https://127.0.0.1:3013/ready",
            "database": None,
            "adapter": [],
        }
    )
    config_path.write_text(json.dumps(config), encoding="utf-8")

    errors = resolver.validate_services_config(checkout)
    assert any("duplicate configured health port 3013" in error for error in errors)


def test_service_map_comparison_reports_configured_divergence_without_runtime_claim(
    tmp_path,
):
    engineering = make_checkout(tmp_path / "A1OS")
    restored = make_checkout(tmp_path / "A1OS_RESTORED")
    engineering_config = json.loads(
        (engineering / "ops" / "services.json").read_text(encoding="utf-8")
    )
    engineering_config["services"].append(
        {
            "name": "a1os-core",
            "type": "control-plane",
            "health_local": "http://127.0.0.1:3011/v1/health",
            "database": "data/a1os.db",
            "adapter": ["ops/adapters/restart-api.sh"],
            "boot_order": 10,
        }
    )
    (engineering / "ops" / "services.json").write_text(
        json.dumps(engineering_config), encoding="utf-8"
    )

    comparison = resolver.compare_services_configs(engineering, restored)

    assert comparison["configured_service_differences"]["a1os-core"]["right"] is None
    assert comparison["configured_port_owner_differences"]["3011"] == {
        "left": "a1os-core",
        "right": None,
    }
    assert set(comparison["configured_port_owner_differences"]) == {"3011"}
    assert comparison["runtime_ownership_verified"] is False
