from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


@pytest.mark.asyncio
async def test_create_entry_route_passes_optional_shift_to_service(monkeypatch):
    from app.api.v1 import agent
    from app.services.tool_registry import ToolRegistry

    create_entry = AsyncMock(return_value={"status": "created"})
    monkeypatch.setattr(ToolRegistry, "create_timetable_entry", create_entry)
    payload = {
        "section": "CSE-E",
        "subject": "CS101",
        "day": "MON",
        "period": 1,
        "room": "E101",
        "version_id": 73,
        "shift_code": "EVENING",
    }

    response = await agent.create_entry(7, payload, SimpleNamespace())

    assert response == {"status": "created"}
    assert create_entry.await_args is not None
    assert create_entry.await_args.kwargs["version_id"] == 73
    assert create_entry.await_args.kwargs["shift_code"] == "EVENING"


@pytest.mark.asyncio
async def test_create_entry_route_preserves_legacy_optional_shift_behavior(monkeypatch):
    from app.api.v1 import agent
    from app.services.tool_registry import ToolRegistry

    create_entry = AsyncMock(return_value={"status": "created"})
    monkeypatch.setattr(ToolRegistry, "create_timetable_entry", create_entry)
    payload = {
        "section": "CSE-A",
        "subject": "CS101",
        "day": "MON",
        "period": 1,
        "room": "A101",
        "version_id": 74,
    }

    response = await agent.create_entry(8, payload, SimpleNamespace())

    assert response == {"status": "created"}
    assert create_entry.await_args is not None
    assert create_entry.await_args.kwargs["version_id"] == 74
    assert create_entry.await_args.kwargs["shift_code"] is None


@pytest.mark.asyncio
async def test_create_entry_rejects_missing_or_invalid_version_before_service(monkeypatch):
    from app.api.v1 import agent
    from app.services.tool_registry import ToolRegistry

    create_entry = AsyncMock(return_value={"status": "created"})
    monkeypatch.setattr(ToolRegistry, "create_timetable_entry", create_entry)
    payload = {
        "section": "CSE-A",
        "subject": "CS101",
        "day": "MON",
        "period": 1,
        "room": "A101",
        "version_id": True,
    }

    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        await agent.create_entry(8, payload, SimpleNamespace())

    assert error.value.status_code == 422
    create_entry.assert_not_awaited()
