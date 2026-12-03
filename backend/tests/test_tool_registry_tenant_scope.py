from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy.dialects import sqlite

from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.section import Section
from app.services.tool_registry import ToolRegistry


class _Rows:
    def scalars(self):
        return self

    def all(self):
        return []


@pytest.mark.parametrize(
    ("reader", "model", "seed_key"),
    [
        (ToolRegistry.get_rooms, Room, "rooms"),
        (ToolRegistry.get_sections, Section, "sections"),
        (ToolRegistry.get_faculty, Faculty, "faculty"),
    ],
)
@pytest.mark.asyncio
@pytest.mark.no_db
async def test_tool_registry_tenant_readers_scope_and_do_not_use_global_seed(
    reader, model, seed_key, monkeypatch
):
    tenant_id = 73
    seed_data = {seed_key: [{"id": "global-seed"}]}
    seed = Mock(return_value=seed_data)
    monkeypatch.setattr("app.core.seed_cache.get_seed_data", seed)
    db = SimpleNamespace(info={"institution_id": tenant_id}, execute=AsyncMock(return_value=_Rows()))

    rows = await reader(db)

    statement = db.execute.await_args.args[0]
    compiled = statement.compile(dialect=sqlite.dialect())
    assert f"{model.__tablename__}.institution_id" in str(compiled)
    assert tenant_id in compiled.params.values()
    assert rows == []
    seed.assert_not_called()


@pytest.mark.parametrize(
    ("reader", "seed_key"),
    [
        (ToolRegistry.get_rooms, "rooms"),
        (ToolRegistry.get_sections, "sections"),
        (ToolRegistry.get_faculty, "faculty"),
    ],
)
@pytest.mark.asyncio
@pytest.mark.no_db
async def test_tool_registry_tenantless_reader_keeps_offline_seed_fallback(
    reader, seed_key, monkeypatch
):
    seed_data = {seed_key: [{"id": "offline-seed"}]}
    monkeypatch.setattr("app.core.seed_cache.get_seed_data", Mock(return_value=seed_data))
    monkeypatch.setattr("app.core.tenant_context.current_institution_id", lambda: None)
    db = SimpleNamespace(info={}, execute=AsyncMock(return_value=_Rows()))

    assert await reader(db) == seed_data[seed_key]


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_tool_registry_readers_resolve_contextvar_tenant_scope():
    token = set_current_institution_id(73)
    db = SimpleNamespace(info={}, execute=AsyncMock(return_value=_Rows()))
    try:
        assert await ToolRegistry.get_sections(db) == []
    finally:
        reset_current_institution_id(token)

    statement = db.execute.await_args.args[0]
    compiled = statement.compile(dialect=sqlite.dialect())
    assert "sections.institution_id" in str(compiled)
    assert 73 in compiled.params.values()


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_tool_registry_invalid_explicit_tenant_fails_closed():
    db = SimpleNamespace(info={"institution_id": True}, execute=AsyncMock(return_value=_Rows()))

    with pytest.raises(ValueError, match="valid institution scope"):
        await ToolRegistry.get_sections(db)

    db.execute.assert_not_awaited()
