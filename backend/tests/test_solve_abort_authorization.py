"""Role gate for the legacy durable-solve abort alias."""

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.v1 import solve
from app.core.auth import get_current_user
from app.core.database import get_db


@pytest.mark.asyncio
async def test_solve_abort_alias_requires_coordinator_or_admin(monkeypatch):
    app = FastAPI()
    app.include_router(solve.router, prefix="/api/v1/solve")
    actor = {"role": "STUDENT", "sub": "user-1", "institution_id": 1}
    calls = []
    job = SimpleNamespace(id="job-1")

    async def get_test_db():
        return SimpleNamespace(info={"institution_id": 1})

    async def request_cancel(_db, institution_id, run_id):
        calls.append((institution_id, run_id))
        return job

    app.dependency_overrides[get_db] = get_test_db
    app.dependency_overrides[get_current_user] = lambda: actor
    monkeypatch.setattr(solve, "request_cancel", request_cancel)
    monkeypatch.setattr(solve, "job_payload", lambda _job: {"run_id": "job-1"})

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            denied = await client.post("/api/v1/solve/job-1/abort")
            assert denied.status_code == 403
            assert calls == []

            actor["role"] = "DEPT_COORDINATOR"
            allowed = await client.post("/api/v1/solve/job-1/abort")
            assert allowed.status_code == 200
            assert allowed.json() == {"run_id": "job-1"}
            assert calls == [(1, "job-1")]
    finally:
        app.dependency_overrides.clear()
