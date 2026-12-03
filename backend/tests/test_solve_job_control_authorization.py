"""Route-level role checks for durable solve-job controls."""

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.v1 import solve_jobs
from app.core.auth import get_current_user
from app.core.database import get_db


@pytest.mark.asyncio
async def test_cancel_and_retry_solve_jobs_require_coordinator_or_admin(monkeypatch):
    app = FastAPI()
    app.include_router(solve_jobs.router, prefix="/api/v1/solve/jobs")
    actor = {"role": "STUDENT", "sub": "user-1", "institution_id": 1}
    calls = []
    job = SimpleNamespace(id="job-1")

    async def get_test_db():
        return SimpleNamespace(info={"institution_id": 1})

    async def request_cancel(_db, institution_id, job_id):
        calls.append(("cancel", institution_id, job_id))
        return job

    async def retry_job(_db, institution_id, job_id):
        calls.append(("retry", institution_id, job_id))
        return job

    async def ensure_dispatched(_db, institution_id, job_id, sender):
        return job, None

    app.dependency_overrides[get_db] = get_test_db
    app.dependency_overrides[get_current_user] = lambda: actor
    monkeypatch.setattr(solve_jobs, "request_cancel", request_cancel)
    monkeypatch.setattr(solve_jobs, "retry_job", retry_job)
    monkeypatch.setattr(solve_jobs, "ensure_job_dispatched", ensure_dispatched)
    monkeypatch.setattr(solve_jobs, "job_payload", lambda _job: {"run_id": "job-1"})

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for action in ("cancel", "retry"):
                denied = await client.post(f"/api/v1/solve/jobs/job-1/{action}")
                assert denied.status_code == 403
            assert calls == []

            actor["role"] = "DEPT_COORDINATOR"
            cancelled = await client.post("/api/v1/solve/jobs/job-1/cancel")
            retried = await client.post("/api/v1/solve/jobs/job-1/retry")
            assert cancelled.status_code == 200
            assert retried.status_code == 202
            assert calls == [("cancel", 1, "job-1"), ("retry", 1, "job-1")]
    finally:
        app.dependency_overrides.clear()
