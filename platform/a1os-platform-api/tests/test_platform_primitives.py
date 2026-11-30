from __future__ import annotations

import importlib.util
from pathlib import Path


API_ROOT = Path(__file__).resolve().parents[1] / "api"
PACKAGE_NAME = "_a1os_platform_primitives_test"


def _load_module(module_name: str, file_path: Path, *, package_path=None):
    spec = importlib.util.spec_from_file_location(
        module_name,
        file_path,
        submodule_search_locations=package_path,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_load_module(
    PACKAGE_NAME,
    API_ROOT / "a1os_platform" / "__init__.py",
    package_path=[str(API_ROOT / "a1os_platform")],
)
_load_module(
    f"{PACKAGE_NAME}.security",
    API_ROOT / "a1os_platform" / "security" / "__init__.py",
    package_path=[str(API_ROOT / "a1os_platform" / "security")],
)
_load_module(
    f"{PACKAGE_NAME}.http",
    API_ROOT / "a1os_platform" / "http" / "__init__.py",
    package_path=[str(API_ROOT / "a1os_platform" / "http")],
)
passwords = _load_module(
    f"{PACKAGE_NAME}.security.passwords",
    API_ROOT / "a1os_platform" / "security" / "passwords.py",
)
pagination = _load_module(
    f"{PACKAGE_NAME}.http.pagination",
    API_ROOT / "a1os_platform" / "http" / "pagination.py",
)


def test_password_hash_round_trip_and_malformed_values_fail_closed():
    stored = passwords.hash_password("correct horse", iterations=10_000)
    assert passwords.verify_password("correct horse", stored)
    assert not passwords.verify_password("wrong", stored)
    assert not passwords.verify_password("correct horse", "malformed")
    assert not passwords.verify_password("correct horse", "unknown$1$00$00")
    assert not passwords.verify_password(
        "correct horse", "pbkdf2_sha256$999999999999999999999999$00$00"
    )


class QueryRequest:
    def __init__(self, **params):
        self.query_params = params


def test_page_params_clamp_values_and_recover_from_invalid_input():
    assert pagination.page_params(
        QueryRequest(limit="1000", offset="-5"), default_limit=25, max_limit=100
    ) == (100, 0)
    assert pagination.page_params(
        QueryRequest(limit="bad", offset="bad"), default_limit=25
    ) == (25, 0)


def test_pagination_sql_uses_bound_parameters():
    assert pagination.pagination_sql(20, 40) == (" LIMIT ? OFFSET ?", [20, 40])
    assert pagination.pagination_sql(None, 40) == (" OFFSET ?", [40])
    assert pagination.pagination_sql(None, 0) == ("", [])
