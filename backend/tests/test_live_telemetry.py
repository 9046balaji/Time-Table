import pytest
from httpx import AsyncClient, ASGITransport
from main import app
from app.services.telemetry_service import TelemetryService
from app.api.v1.telemetry import get_system_events
from app.core.auth import create_access_token
from app.models.user import User
from app.models.solver_run import SolverRun
from app.models.agent import AgentSession, AgentEvent
from sqlalchemy import select


@pytest.mark.asyncio
async def test_telemetry_service_gather_full():
    data = await TelemetryService.gather_full_telemetry()
    assert data["status"] in ("UP", "DEGRADED")
    assert "system" in data
    assert "database" in data
    assert "redis" in data
    assert "iot_smartclass" in data
    assert "solver" in data
    assert "agent_society" in data
    assert data["database"]["deadlocks_count"] == 0
    assert len(data["system"]["containers"]) == 9
    assert data["iot_smartclass"]["monitored_rooms_count"] >= 0


@pytest.mark.asyncio
async def test_live_full_telemetry_endpoint():
    from app.core.auth import get_current_user
    from app.core.database import establish_tenant_context
    async def fake_admin():
        return {"sub": "admin@test", "role": "ADMIN", "institution_id": 1}
    async def fake_tenant():
        yield
    app.dependency_overrides[get_current_user] = fake_admin
    app.dependency_overrides[establish_tenant_context] = fake_tenant
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            res = await ac.get("/api/v1/telemetry/live-full")
            assert res.status_code == 200
            body = res.json()
            assert body["status"] in ("UP", "DEGRADED")
            assert body["iot_smartclass"]["monitored_rooms_count"] >= 0
            assert "containers" in body["system"]
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(establish_tenant_context, None)


@pytest.mark.asyncio
async def test_telemetry_endpoints_reject_non_admin_roles():
    from app.core.auth import get_current_user
    async def fake_student():
        return {"sub": "student_telemetry@test.edu", "email": "student_telemetry@test.edu", "role": "STUDENT", "institution_id": 1}
    prev = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = fake_student
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            for path in (
                "/api/v1/telemetry/live-full",
                "/api/v1/telemetry/events",
                "/api/v1/telemetry/metrics",
            ):
                res = await ac.get(path)
                assert res.status_code == 403, f"{path} returned {res.status_code}"
    finally:
        if prev is not None:
            app.dependency_overrides[get_current_user] = prev
        else:
            app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_get_system_events_empty(async_db_session):
    """Verify get_system_events runs cleanly on empty session without error."""
    events = await get_system_events(async_db_session)
    assert isinstance(events, list)


@pytest.mark.asyncio
async def test_get_system_events_populated_categories(async_db_session):
    """Verify that get_system_events gathers real events across all operational categories."""
    session = async_db_session

    # 1. Seed solver run
    run = SolverRun(
        id=9001,
        institution_id=1,
        algorithm="CP-SAT",
        status="completed",
        fitness_score=98.5,
        hard_violations=0,
        soft_violations=2,
        runtime_seconds=4.2,
    )
    session.add(run)

    # 2. Seed agent session & events
    agent_sess = AgentSession(
        id=9000,
        institution_id=1,
        goal="Test Telemetry Agent Session",
    )
    session.add(agent_sess)
    await session.flush()

    iot_event = AgentEvent(
        id=9002,
        institution_id=1,
        session_id=agent_sess.id,
        sequence_number=1,
        event_type="CAPACITY_SURGE",
        source="RoomTelemetryAgent",
        severity="medium",
        room_code="514A",
        summary="Capacity surge in 514A",
    )
    session.add(iot_event)

    alert_event = AgentEvent(
        id=9003,
        institution_id=1,
        session_id=agent_sess.id,
        sequence_number=2,
        event_type="FACULTY_UNAVAILABLE",
        source="mission_simulator",
        severity="high",
        summary="Faculty unavailable",
    )
    session.add(alert_event)
    await session.commit()

    events = await get_system_events(session)
    assert isinstance(events, list)
    assert len(events) >= 3
    categories = {e["category"] for e in events}
    assert "IoT" in categories
    assert "Alerts" in categories
    assert "Solver" in categories
    for ev in events:
        assert isinstance(ev["id"], str)
        assert ev["category"] in ("Alerts", "Solver", "IoT", "General")
        assert isinstance(ev["title"], str) and len(ev["title"]) > 0
        assert isinstance(ev["description"], str)
        assert isinstance(ev["timestamp"], str)
        assert ev["type"] in ("critical", "warning", "info", "success")
        assert isinstance(ev["read"], bool)
        assert isinstance(ev["link"], str) and ev["link"].startswith("/")


@pytest.mark.asyncio
async def test_telemetry_events_http_endpoint(async_db_session):
    """Verify HTTP GET /api/v1/telemetry/events returns 200 with authenticated JWT."""
    session = async_db_session
    user = User(
        email="test_telemetry_admin@vfstr.test",
        password_hash="test_hash_val",
        role="ADMIN",
        institution_id=1,
        is_active=True,
    )
    session.add(user)
    await session.commit()

    token = create_access_token(data={
        "sub": "test_telemetry_admin@vfstr.test",
        "email": "test_telemetry_admin@vfstr.test",
        "role": "ADMIN",
        "institution_id": 1,
    })
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        res = await ac.get(
            "/api/v1/telemetry/events",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res.status_code == 200
        events = res.json()
        assert isinstance(events, list)
