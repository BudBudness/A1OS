"""Static checkout comparison tests; no API imports or database reads."""

import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
COMPARISON_PATH = ROOT / "scripts" / "control-plane" / "compare_platform_runtime.py"
_spec = importlib.util.spec_from_file_location("platform_runtime_comparison", COMPARISON_PATH)
assert _spec is not None and _spec.loader is not None
comparison = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(comparison)


def make_checkout(root, *, restored, routes, schema, launcher, database_exists=True):
    api_base = root / (".private/platform" if restored else "platform") / "a1os-platform-api"
    api = api_base / "api"
    api.mkdir(parents=True)
    (api_base / "database").mkdir()
    route_lines = [f'@app.{method.lower()}("{path}")\ndef route_{index}(): pass' for index, (method, path) in enumerate(routes)]
    (api / "app.py").write_text("\n\n".join(route_lines), encoding="utf-8")
    (api_base / "database" / "schema.sql").write_text(schema, encoding="utf-8")
    launcher_path = root / "runtime" / "a1os-platform-api" / "run-production.sh"
    launcher_path.parent.mkdir(parents=True)
    launcher_path.write_text(launcher, encoding="utf-8")
    database_relative = "runtime/a1os-platform-api/data/platform.db"
    if database_exists:
        database = root / database_relative
        database.parent.mkdir(parents=True)
        database.touch()
    ops = root / "ops"
    ops.mkdir()
    (ops / "services.json").write_text(
        json.dumps(
            {
                "services": [
                    {
                        "name": "platform-api",
                        "health_local": "http://127.0.0.1:3013/v1/health",
                        "database": database_relative,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    return root


def test_comparison_reports_route_schema_launcher_and_database_differences(tmp_path):
    a1os = make_checkout(
        tmp_path / "A1OS",
        restored=False,
        routes=[("GET", "/health"), ("GET", "/vehicles")],
        schema="CREATE TABLE vehicles (id INTEGER);",
        launcher="cd $HOME/A1OS_RESTORED/platform/a1os-platform-api\n",
        database_exists=False,
    )
    restored = make_checkout(
        tmp_path / "A1OS_RESTORED",
        restored=True,
        routes=[("GET", "/health"), ("POST", "/organizations")],
        schema="CREATE TABLE organizations (id INTEGER);",
        launcher="cd \"$(dirname \"$0\")\"\n",
    )

    report = comparison.compare_checkouts(a1os, restored)

    assert report["route_differences"] == {
        "left_only": ["GET /vehicles"],
        "right_only": ["POST /organizations"],
        "shared_count": 1,
    }
    assert report["static_contract_match"] is False
    assert report["runtime_compatibility_verified"] is False
    assert report["left"]["launcher_references_other_checkout"] is True
    assert report["left"]["database_file_exists"] is False


def test_matching_static_contract_still_does_not_claim_runtime_compatibility(tmp_path):
    a1os = make_checkout(
        tmp_path / "A1OS",
        restored=False,
        routes=[("GET", "/health")],
        schema="CREATE TABLE health (id INTEGER);",
        launcher="exec uvicorn api.app:app\n",
    )
    restored = make_checkout(
        tmp_path / "A1OS_RESTORED",
        restored=True,
        routes=[("GET", "/health")],
        schema="CREATE TABLE health (id INTEGER);",
        launcher="exec uvicorn app:app\n",
    )

    report = comparison.compare_checkouts(a1os, restored)

    assert report["static_contract_match"] is True
    assert report["runtime_compatibility_verified"] is False
