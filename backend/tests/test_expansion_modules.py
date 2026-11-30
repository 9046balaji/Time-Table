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
        assert set(data) == {"profile"}

        # Only the supported coordinator profile is persisted through this API.
        update_payload = {"profile": {"name": "Test Coordinator", "department": "ACSE"}}
        expected_profile = {
            "name": "Test Coordinator",
            "employee_id": "",
            "designation": "",
            "department": "ACSE",
            "email": "",
            "phone": "",
            "office_location": "",
        }
        post_res = await ac.post("/api/v1/configure/settings", json=update_payload)
        assert post_res.status_code == 200
        post_data = post_res.json()
        assert post_data == {"profile": expected_profile}

        persisted_res = await ac.get("/api/v1/configure/settings")
        assert persisted_res.status_code == 200
        assert persisted_res.json() == {"profile": expected_profile}

        rejected_legacy_write = await ac.post(
            "/api/v1/configure/settings", json={"solver_config": {"timeout_seconds": 10}}
        )
        assert rejected_legacy_write.status_code == 422
        after_rejection = await ac.get("/api/v1/configure/settings")
        assert after_rejection.status_code == 200
        assert after_rejection.json() == {"profile": expected_profile}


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
            assert f_res.status_code == 409
            assert "published-feed/token contract" in f_res.json()["detail"]

            # Test section iCal feed
            s_res = await ac.get("/api/v1/calendar/section/II%20CSBS.ics")
            assert s_res.status_code == 409
            assert "published-feed/token contract" in s_res.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.asyncio
async def test_what_if_scenario_rejects_old_unmeasured_overrides_without_enqueue(async_db_session, monkeypatch):
    from app.core.database import get_db
    from app.models.academic_year import AcademicYear
    from app.models.timetable import TimetableVersion
    from app.api.v1 import scenario as scenario_api

    year = AcademicYear(institution_id=1, year=2032, semester=1, label="Scenario Test", is_current=False)
    async_db_session.add(year)
    await async_db_session.flush()
    version = TimetableVersion(
        institution_id=1, academic_year_id=year.id, version_label="SCENARIO-BASE",
        is_current=True, source="MANUAL",
    )
    async_db_session.add(version)
    await async_db_session.commit()

    async def override_db():
        yield async_db_session

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_db
    def fail_if_enqueued(*_args, **_kwargs):
        raise AssertionError("Unsupported legacy scenario request must not enqueue a solver job")
    monkeypatch.setattr(scenario_api, "create_job", fail_if_enqueued)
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
        res = await ac.post(
            "/api/v1/scenario/simulate", json=payload,
            headers={"Idempotency-Key": "legacy-scenario-contract"},
        )
        try:
            assert res.status_code == 422
            assert "detail" in res.json()
        finally:
            if previous_override is None:
                app.dependency_overrides.pop(get_db, None)
            else:
                app.dependency_overrides[get_db] = previous_override


@pytest.mark.asyncio
async def test_substitute_absence_fails_closed_for_unknown_faculty():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # Absence log
        payload = {
            "faculty_id": 1,
            "absence_date": "2026-10-05",
            "impacted_periods": [3, 4],
            "reason": "Emergency Medical Leave"
        }
        res = await ac.post("/api/v1/substitute/absence", json=payload)
        assert res.status_code == 404
        assert res.json()["detail"] == "Faculty member was not found in this institution"
