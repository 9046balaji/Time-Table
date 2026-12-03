"""Route-level authorization regression for agent-created timetable drafts."""

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.v1.agent import router as agent_router
from app.core.auth import get_current_user
from app.core.database import get_db
from app.core import tenant_context
from app.models.agent import AgentSession
from app.services.agent_service import AgentService


@pytest.mark.asyncio
async def test_agent_schedule_publish_requires_timetable_publisher_role():
    app = FastAPI()
    app.include_router(agent_router, prefix="/api/v1/agent")
    actor = {"role": "STUDENT", "sub": "user-1", "institution_id": 1}

    async def get_test_db():
        return SimpleNamespace(info={"institution_id": 1})

    app.dependency_overrides[get_db] = get_test_db
    app.dependency_overrides[get_current_user] = lambda: actor

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/v1/agent/sessions/1/publish", json={},
            )
            assert response.status_code == 403

            # The approved timetable publishing roles pass authorization and
            # reach the handler's payload validation before touching persistence.
            for role in ("ADMIN", "INSTITUTION_ADMIN", "TIMETABLE_COMMITTEE"):
                actor["role"] = role
                response = await client.post(
                    "/api/v1/agent/sessions/1/publish", json={},
                )
                assert response.status_code == 400
                assert response.json()["detail"] == "version_label is required"
    finally:
        app.dependency_overrides.clear()


def test_agent_session_queries_require_and_apply_explicit_tenant(monkeypatch):
    class Session:
        def __init__(self, info):
            self.info = info

    monkeypatch.setattr(tenant_context, "current_institution_id", lambda: None)
    with pytest.raises(ValueError, match="Authenticated institution scope"):
        AgentService._session_stmt(Session({}), 42)

    statement = AgentService._session_stmt(Session({"institution_id": 7}), 42)
    sql = str(statement.compile(compile_kwargs={"literal_binds": True}))
    assert f"{AgentSession.__tablename__}.id = 42" in sql
    assert f"{AgentSession.__tablename__}.institution_id = 7" in sql
