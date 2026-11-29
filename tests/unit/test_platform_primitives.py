"""Regression tests for extracted platform API primitives."""
from types import SimpleNamespace

from a1os_platform.http.pagination import page_params, pagination_sql
from a1os_platform.security.passwords import hash_password, verify_password


def request(params):
    return SimpleNamespace(query_params=params)


def test_password_hash_round_trip_and_wrong_password():
    encoded = hash_password("correct horse battery staple")
    assert encoded.startswith("pbkdf2_sha256$200000$")
    assert verify_password("correct horse battery staple", encoded)
    assert not verify_password("incorrect", encoded)


def test_password_verification_fails_closed_for_malformed_hashes():
    for encoded in ("", "unknown$1$salt$digest", None, "pbkdf2_sha256$x"):
        assert not verify_password("password", encoded)


def test_pagination_clamps_limits_and_offsets():
    assert page_params(request({"limit": "9999", "offset": "-8"})) == (500, 0)
    assert page_params(request({"limit": "bad", "offset": "12"}), 25) == (25, 12)
    assert page_params(request({}), None) == (None, 0)


def test_pagination_sql_uses_bound_parameters():
    assert pagination_sql(20, 5) == (" LIMIT ? OFFSET ?", [20, 5])
    assert pagination_sql(None, 5) == (" OFFSET ?", [5])
    assert pagination_sql(None, 0) == ("", [])
