import pytest
from httpx import AsyncClient, ASGITransport
from main import app


@pytest.mark.asyncio
async def test_system_settings_db_persistence():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        get_res = await ac.get("/api/v1/configure/settings")
        assert get_res.status_code == 200
        data = get_res.json()
        assert "profile" in data
        assert "solver_config" in data

        # Test updating settings
        update_payload = {
            "solver_config": {
                "laya_confidence_threshold": 0.75
            }
        }
        post_res = await ac.post("/api/v1/configure/settings", json=update_payload)
        assert post_res.status_code == 200
        post_data = post_res.json()
        assert post_data["solver_config"]["laya_confidence_threshold"] == 0.75


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_ical_calendar_feeds(async_db_session):
    from app.models.faculty import Faculty
    from app.core.database import get_db

    async_db_session.add(Faculty(name="Calendar Feed Faculty", employee_id="VF-ACSE-001"))
    await async_db_session.commit()

    async def override_db():
        yield async_db_session

    app.dependency_overrides[get_db] = override_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            # Test faculty iCal feed
            f_res = await ac.get("/api/v1/calendar/faculty/VF-ACSE-001.ics")
            assert f_res.status_code == 200
            assert "BEGIN:VCALENDAR" in f_res.text
            assert "END:VCALENDAR" in f_res.text

            # Test section iCal feed
            s_res = await ac.get("/api/v1/calendar/section/II%20CSBS.ics")
            assert s_res.status_code == 200
            assert "BEGIN:VCALENDAR" in s_res.text
            assert "END:VCALENDAR" in s_res.text
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_what_if_scenario_simulation():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        payload = {
            "scenario_name": "Faculty Welfare Mode",
            "preset": "faculty_welfare",
            "soft_constraint_weights": {
                "SC-01 Workload Equity": 90,
                "SC-02 Daily Faculty Fatigue": 90
            },
            "room_capacity_multiplier": 1.1,
            "max_daily_classes_override": 4
        }
        res = await ac.post("/api/v1/scenario/simulate", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert "scenario_id" in data
        assert data["scenario_name"] == "Faculty Welfare Mode"
        assert "baseline_fitness" in data
        assert "scenario_fitness" in data
        assert "recommendation" in data


@pytest.mark.asyncio
async def test_substitute_absence_and_webhook():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Absence log
        payload = {
            "faculty_id": 1,
            "absence_date": "2026-10-05",
            "impacted_periods": [3, 4],
            "reason": "Emergency Medical Leave"
        }
        res = await ac.post("/api/v1/substitute/absence", json=payload)
        assert res.status_code == 200
        data = res.json()
        assert "dispatch_id" in data
        assert len(data["candidates_notified"]) > 0

        # Twilio WhatsApp Webhook
        wh_res = await ac.post(
            "/api/v1/substitute/whatsapp-webhook",
            data={"From": "whatsapp:+919876543210", "Body": "YES"}
        )
        assert wh_res.status_code == 200
        assert "<Response>" in wh_res.text
        assert "accept" in wh_res.text.lower()
