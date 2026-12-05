import pytest

from core.state import system
from core.worker import _execute_payload

@pytest.mark.asyncio
async def test_a1os_worker_dispatches_registered_control_plane_printf():
    action = "printf control-plane"
    assert system.capabilities.has(action)
    result = await _execute_payload("control-plane-regression", {"target": "a1os", "action": action})
    assert result["status"] == "completed"
    assert result["result"]["output"] == "control-plane"
    with pytest.raises(RuntimeError, match="Capability not registered: printf arbitrary"):
        await _execute_payload("arbitrary-command-regression", {"target": "a1os", "action": "printf arbitrary"})
    with pytest.raises(TypeError, match="does not accept execution arguments"):
        await system.execute(action, command="printf arbitrary")

@pytest.mark.asyncio
async def test_a1os_worker_dispatches_observability_capability():
    result = await _execute_payload(
        "observability-regression",
        {"target": "a1os", "action": "observability"},
    )
    assert result["status"] == "completed"
    assert result["result"]["status"] == "observability_snapshot_complete"

@pytest.mark.asyncio
async def test_a1os_consequential_capability_is_not_bypassed():
    with pytest.raises(RuntimeError, match="CONSEQUENCE GATE BLOCKED EXECUTION"):
        await _execute_payload(
            "consequence-gate-regression",
            {"target": "a1os", "action": "autonomous_actuation"},
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("action", "data", "expected_status"),
    [
        ("health_check", {}, "healthy"),
        ("diagnostics", {}, "diagnostics_complete"),
        ("capabilities", {}, "capabilities_available"),
        ("database_repair", {}, "database_verified"),
        ("process_management", {"operation": "health"}, "process_health_complete"),
        ("filesystem_management", {"operation": "exists", "path": "."}, "filesystem_check_complete"),
        ("network_management", {"operation": "interfaces"}, "network_inventory_complete"),
        ("security_audit", {"operation": "processes"}, "security_audit_complete"),
        ("service_management", {"operation": "health"}, "service_health_complete"),
    ],
)
async def test_a1os_read_only_capability_surface(action, data, expected_status):
    result = await _execute_payload(
        f"read-only-{action}",
        {"target": "a1os", "action": action, **data},
    )
    assert result["status"] == "completed"
    assert result["result"]["status"] == expected_status


@pytest.mark.asyncio
async def test_a1os_gate_rejects_unsafe_operations_on_read_only_capabilities():
    with pytest.raises(RuntimeError, match="CONSEQUENCE GATE BLOCKED EXECUTION"):
        await _execute_payload(
            "unsafe-process-operation",
            {"target": "a1os", "action": "process_management", "operation": "kill"},
        )


def test_queue_payload_cannot_override_trusted_routing_fields():
    from core.worker import _row_payload

    result = _row_payload({
        "task_id": "routing-regression",
        "target": "staging",
        "role": "smoke",
        "action": "health_check",
        "payload": {
            "target": "production",
            "role": "admin",
            "action": "shell",
            "value": 1,
        },
    })
    assert result == {
        "target": "staging",
        "role": "smoke",
        "action": "health_check",
        "value": 1,
    }


def test_local_queue_recovery_only_recovers_stale_tasks(monkeypatch):
    import sqlite3
    from datetime import datetime, timedelta, timezone
    from core.queue import durable

    connection = sqlite3.connect(":memory:")
    connection.execute("""
        CREATE TABLE tasks (
            task_id TEXT PRIMARY KEY,
            status TEXT,
            updated_at TEXT,
            error TEXT,
            next_attempt_at TEXT
        )
    """)

    now = datetime.now(timezone.utc)
    recent = (now - timedelta(seconds=10)).strftime("%Y-%m-%d %H:%M:%S")
    stale = (now - timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S")
    connection.executemany(
        "INSERT INTO tasks (task_id, status, updated_at) VALUES (?, 'running', ?)",
        [("recent", recent), ("stale", stale)],
    )
    connection.commit()

    def execute(sql, params=()):
        cursor = connection.execute(sql, params)
        connection.commit()
        return cursor

    monkeypatch.setattr(durable, "_cloud_store", lambda: None)
    monkeypatch.setattr(durable.Database, "execute", staticmethod(execute))

    assert durable.DurableQueue.recover_running(30) == 1

    statuses = dict(connection.execute(
        "SELECT task_id, status FROM tasks"
    ).fetchall())
    assert statuses == {"recent": "running", "stale": "retry"}
    connection.close()
