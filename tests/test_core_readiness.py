import asyncio

import pytest
from fastapi import HTTPException

from core import api


def test_ready_returns_200_when_database_is_healthy(monkeypatch):
    monkeypatch.setattr(
        api,
        "health_snapshot",
        lambda: {
            "status": "healthy",
            "database": {"integrity": "ok"},
        },
    )

    result = asyncio.run(api.ready())

    assert result["status"] == "ready"
    assert result["database_integrity"] == "ok"


@pytest.mark.parametrize(
    "snapshot",
    [
        {"status": "degraded", "database": {"integrity": "ok"}},
        {"status": "healthy", "database": {"integrity": "error"}},
        {"status": "degraded", "database": {"integrity": "unknown"}},
        {"status": "degraded", "database": {}},
    ],
)
def test_ready_returns_503_when_database_is_unhealthy(monkeypatch, snapshot):
    monkeypatch.setattr(api, "health_snapshot", lambda: snapshot)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(api.ready())

    assert exc.value.status_code == 503
