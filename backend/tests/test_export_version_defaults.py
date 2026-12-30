from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.dialects import sqlite

from app.api.v1.export import resolve_export_version_id
from app.core.database import establish_tenant_context, get_db
from app.services.calendar_sync_service import CalendarSyncService
from backend.main import app


class _ScalarRows:
    def __init__(self, values):
        self.values = values

    def scalars(self):
        return self

    def all(self):
        return list(self.values)


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_export_default_resolves_only_current_version_of_current_tenant_and_year(monkeypatch):
    monkeypatch.setattr("app.core.tenant_context.current_institution_id", lambda: 17)
    db = SimpleNamespace(
        info={"institution_id": 17},
        execute=AsyncMock(return_value=_ScalarRows([81])),
    )

    version_id = await resolve_export_version_id(None, db)

    assert version_id == 81
    statement = db.execute.await_args.args[0]
    compiled = statement.compile(dialect=sqlite.dialect())
    sql = str(compiled)
    assert "timetable_versions.institution_id" in sql
    assert "timetable_versions.is_current IS 1" in sql
    assert "academic_years.institution_id" in sql
    assert "academic_years.is_current IS 1" in sql
    assert list(compiled.params.values()).count(17) == 2
    assert statement._limit_clause.value == 2


@pytest.mark.no_db
@pytest.mark.asyncio
@pytest.mark.parametrize("current_versions", [[], [81, 82]])
async def test_export_default_fails_closed_without_exactly_one_active_version(monkeypatch, current_versions):
    monkeypatch.setattr("app.core.tenant_context.current_institution_id", lambda: 17)
    db = SimpleNamespace(
        info={"institution_id": 17},
        execute=AsyncMock(return_value=_ScalarRows(current_versions)),
    )

    with pytest.raises(HTTPException) as exc_info:
        await resolve_export_version_id(None, db)

    assert exc_info.value.status_code == 409
    assert "provide version_id explicitly" in exc_info.value.detail


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_explicit_export_version_is_preserved_without_default_lookup():
    db = SimpleNamespace(info={"institution_id": 17}, execute=AsyncMock())

    assert await resolve_export_version_id(93, db) == 93
    db.execute.assert_not_awaited()


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_export_default_rejects_bool_session_tenant_even_when_it_equals_context_one(monkeypatch):
    monkeypatch.setattr("app.core.tenant_context.current_institution_id", lambda: 1)
    db = SimpleNamespace(info={"institution_id": True}, execute=AsyncMock())

    with pytest.raises(HTTPException) as exc_info:
        await resolve_export_version_id(None, db)

    assert exc_info.value.status_code == 401
    db.execute.assert_not_awaited()


def test_ical_route_uses_active_tenant_version_when_query_version_is_omitted(monkeypatch):
    monkeypatch.setattr("app.core.tenant_context.current_institution_id", lambda: 17)
    db = SimpleNamespace(
        info={"institution_id": 17},
        execute=AsyncMock(return_value=_ScalarRows([81])),
    )
    generated = AsyncMock(return_value="BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n")
    monkeypatch.setattr(CalendarSyncService, "generate_master_ical", generated)

    async def override_db():
        yield db

    async def override_tenant_context():
        yield

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[establish_tenant_context] = override_tenant_context
    try:
        response = TestClient(app).get("/api/v1/export/ical/master")
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(establish_tenant_context, None)

    assert response.status_code == 200, response.text
    generated.assert_awaited_once()
    assert generated.await_args is not None
    assert generated.await_args.kwargs["version_id"] == 81
