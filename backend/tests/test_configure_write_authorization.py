"""HTTP regression for role checks on configure mutations."""

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient

from app.api.v1 import configure
from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.tenant_context import reset_current_institution_id, set_current_institution_id


@pytest.mark.asyncio
async def test_configure_delete_requires_institution_admin_role(monkeypatch):
    app = FastAPI()
    app.include_router(configure.router, prefix="/api/v1/configure")
    actor = {"role": "STUDENT", "sub": "user-1", "institution_id": 1}
    deleted_ids = []

    async def get_test_db():
        return SimpleNamespace(info={"institution_id": 1})

    async def no_write_guard(*_args, **_kwargs):
        return None

    class StubConfigureService:
        def __init__(self, _db):
            pass

        async def delete_faculty(self, faculty_id):
            deleted_ids.append(faculty_id)

    app.dependency_overrides[get_db] = get_test_db
    app.dependency_overrides[get_current_user] = lambda: actor
    monkeypatch.setattr(configure, "guard_master_write", no_write_guard)
    monkeypatch.setattr(configure, "check_master_revision", no_write_guard)
    monkeypatch.setattr(configure, "ConfigureService", StubConfigureService)

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            denied = await client.delete("/api/v1/configure/faculty/42")
            assert denied.status_code == 403
            assert deleted_ids == []

            actor["role"] = "INSTITUTION_ADMIN"
            allowed = await client.delete("/api/v1/configure/faculty/42")
            assert allowed.status_code == 204
            assert deleted_ids == [42]
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_master_history_fails_closed_without_tenant_context(monkeypatch):
    class UnscopedSession:
        info = {}
        called = False

        async def execute(self, _statement):
            self.called = True
            raise AssertionError("unscoped audit query must not execute")

    db = UnscopedSession()
    monkeypatch.setattr(configure, "current_institution_id", lambda: None)
    with pytest.raises(HTTPException) as exc:
        await configure.master_record_history("faculty", 12, db)

    assert exc.value.status_code == 403
    assert db.called is False


@pytest.mark.asyncio
async def test_master_history_uses_request_tenant_when_session_info_is_missing():
    class EmptyResult:
        def scalars(self):
            return self

        def all(self):
            return []

    class SessionWithoutInfo:
        info = {}
        statement = None

        async def execute(self, statement):
            self.statement = statement
            return EmptyResult()

    token = set_current_institution_id(7)
    db = SessionWithoutInfo()
    try:
        result = await configure.master_record_history("faculty", 12, db)
    finally:
        reset_current_institution_id(token)

    sql = str(db.statement.compile(compile_kwargs={"literal_binds": True}))
    assert "audit_logs.institution_id = 7" in sql
    assert result == []
