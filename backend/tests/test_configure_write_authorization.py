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
        def __init__(self, _db, actor_user_id=None, **_kwargs):
            self.actor_user_id = actor_user_id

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

    assert db.statement is not None
    sql = str(db.statement.compile(compile_kwargs={"literal_binds": True}))
    assert "audit_logs.institution_id = 7" in sql
    assert result == []


@pytest.mark.asyncio
async def test_configure_read_allows_coordinator_and_hod_but_blocks_writes_and_sensitive_reads(monkeypatch):
    app = FastAPI()
    app.include_router(configure.router, prefix="/api/v1/configure")
    actor = {"role": "DEPT_COORDINATOR", "sub": "coord-1", "institution_id": 1}

    async def get_test_db():
        return SimpleNamespace(info={"institution_id": 1})

    async def no_write_guard(*_args, **_kwargs):
        return None

    class StubInstitutionalService:
        def __init__(self, _db):
            pass

        async def list_academic_years(self):
            return []

        async def export_master_data(self):
            return {"ok": True}

    class StubConfigureService:
        def __init__(self, _db, actor_user_id=None, **_kwargs):
            self.actor_user_id = actor_user_id

        async def get_system_settings(self):
            return {}

        async def get_system_settings_history(self, limit=50):
            return {"current_revision": 0, "entries": []}

        async def delete_faculty(self, faculty_id):
            raise AssertionError("Non-admin must never delete faculty")

    app.dependency_overrides[get_db] = get_test_db
    app.dependency_overrides[get_current_user] = lambda: actor
    monkeypatch.setattr(configure, "guard_master_write", no_write_guard)
    monkeypatch.setattr(configure, "check_master_revision", no_write_guard)
    monkeypatch.setattr(configure, "InstitutionalConfigureService", StubInstitutionalService)
    monkeypatch.setattr(configure, "ConfigureService", StubConfigureService)

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for allowed_role in ("DEPT_COORDINATOR", "HOD"):
                actor["role"] = allowed_role
                assert (await client.get("/api/v1/configure/academic-years")).status_code == 200
                assert (await client.delete("/api/v1/configure/faculty/42")).status_code == 403
                for restricted in (
                    "/api/v1/configure/settings",
                    "/api/v1/configure/settings/history",
                    "/api/v1/configure/export-data",
                    "/api/v1/configure/history?entity_type=faculty&entity_id=1",
                    "/api/v1/configure/reconciliation-preview",
                    "/api/v1/configure/impact?entity_type=faculty&entity_id=1",
                    "/api/v1/configure/import-csv/template?entity_type=rooms",
                ):
                    assert (await client.get(restricted)).status_code == 403, f"{allowed_role} should get 403 on {restricted}"

            for blocked_role in ("STUDENT", "FACULTY", "RESOURCE_MANAGER"):
                actor["role"] = blocked_role
                assert (await client.get("/api/v1/configure/academic-years")).status_code == 403
    finally:
        app.dependency_overrides.clear()
