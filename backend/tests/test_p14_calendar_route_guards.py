"""Calendar routes fail closed until their source semantics are authoritative."""

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from app.core.database import establish_tenant_context, get_db
from app.core.auth import get_current_user
from app.services.timetable_service import TimetableService
from app.services.calendar_sync_service import (
    CalendarExceptionContractUnavailable,
    CalendarSyncService,
)
from app.api.v1.export import resolve_export_version_id


@pytest.fixture
def dependency_overrides():
    async def fake_db():
        yield object()

    async def fake_tenant_context():
        yield

    async def fake_export_version():
        return 5

    app.dependency_overrides[get_db] = fake_db
    app.dependency_overrides[establish_tenant_context] = fake_tenant_context
    app.dependency_overrides[resolve_export_version_id] = fake_export_version
    try:
        yield
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(establish_tenant_context, None)
        app.dependency_overrides.pop(resolve_export_version_id, None)


def test_legacy_calendar_urls_do_not_return_invented_dates_or_claim_publication(dependency_overrides):
    client = TestClient(app)
    for path in (
        "/api/v1/calendar/section/II%20CS-A.ics",
        "/api/v1/calendar/faculty/501.ics",
    ):
        response = client.get(path)
        assert response.status_code == 409
        assert "published-feed/token contract" in response.json()["detail"]
        assert "DTSTART" not in response.text
        assert "20261005" not in response.text


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/export/ical/master",
        "/api/v1/export/ical/cohort/YEAR_2",
        "/api/v1/export/ical/section/II%20CS-A",
        "/api/v1/export/ical/faculty/501",
    ],
)
def test_authenticated_ics_exports_reject_legacy_versions(dependency_overrides, monkeypatch, path):
    async def legacy_read(*args, **kwargs):
        return {
            "entries": [{"section": "II CS-A", "day": "MON", "period": 1}],
            "session_contract_status": "UNAVAILABLE_LEGACY",
            "session_contract_snapshot": None,
        }

    monkeypatch.setattr(TimetableService, "get_version_timetable", legacy_read)
    response = TestClient(app).get(path)
    assert response.status_code == 409
    assert "verified canonical session snapshot" in response.json()["detail"]
    assert "DTSTART" not in response.text


def test_exception_export_validates_date_period_sequence_and_ics_text():
    with pytest.raises(ValueError, match="ISO date"):
        CalendarSyncService.generate_exception_ical("event@example.test", "2026-02-30")
    with pytest.raises(ValueError, match="period"):
        CalendarSyncService.generate_exception_ical("event@example.test", "2026-11-16", period=9)
    with pytest.raises(ValueError, match="sequence"):
        CalendarSyncService.generate_exception_ical("event@example.test", "2026-11-16", sequence=-1)
    with pytest.raises(ValueError, match="single-line"):
        CalendarSyncService.generate_exception_ical("event@example.test\r\nATTENDEE:attacker", "2026-11-16")

    ics_text = CalendarSyncService.generate_exception_ical(
        "event@example.test", "2026-11-16", subject="Math\r\nATTENDEE:attacker", new_room="R,1"
    )
    assert "SUMMARY:[RESCHEDULED] Math\\nATTENDEE:attacker (Section)" in ics_text
    assert "LOCATION:R\\,1" in ics_text
    assert "\r\nATTENDEE:attacker" not in ics_text


@pytest.mark.asyncio
async def test_entry_exception_service_never_uses_canonical_entry_as_mutation_approval():
    class UnusedDB:
        async def execute(self, _statement):
            pytest.fail("exception service must fail closed before reading source data")

    with pytest.raises(CalendarExceptionContractUnavailable, match="persisted approved timetable mutation"):
        await CalendarSyncService.generate_entry_exception_ical(
            UnusedDB(), entry_id=1, occurrence_date="2026-11-16", new_room="NB-999", sequence=0
        )


def test_entry_exception_endpoint_fails_closed_for_unpersisted_mutation(dependency_overrides, monkeypatch):
    async def exception_builder_must_not_run(*args, **kwargs):
        raise AssertionError("unapproved caller-controlled exception reached the ICS builder")

    monkeypatch.setattr(CalendarSyncService, "generate_entry_exception_ical", exception_builder_must_not_run)
    response = TestClient(app).get(
        "/api/v1/export/ical/entry/999/exception?occurrence_date=2026-11-16"
        "&new_faculty=Unapproved&new_room=NB-999&reason=Changed&sequence=0"
    )
    assert response.status_code == 409
    assert "canonical teaching sessions" in response.json()["detail"]
    assert "BEGIN:VCALENDAR" not in response.text


def test_entry_exception_endpoint_rejects_unverified_master_series(dependency_overrides, monkeypatch):
    async def exception_builder_must_not_run(*args, **kwargs):
        raise AssertionError("canonical series alone must not authorize an exception")

    monkeypatch.setattr(CalendarSyncService, "generate_entry_exception_ical", exception_builder_must_not_run)
    response = TestClient(app).get(
        "/api/v1/export/ical/entry/1/exception?occurrence_date=2026-11-16&new_room=NB-303&sequence=2"
    )
    assert response.status_code == 409
    assert "canonical teaching sessions" in response.json()["detail"]
    assert "BEGIN:VCALENDAR" not in response.text


def test_exception_creation_uses_post_and_keeps_get_fail_closed(dependency_overrides, monkeypatch):
    class FakeResult:
        @staticmethod
        def scalar_one_or_none():
            return None

    class FakeDB:
        info = {"institution_id": 1}

        async def execute(self, _statement):
            return FakeResult()

    async def fake_db():
        yield FakeDB()

    async def fake_tenant_context():
        yield

    app.dependency_overrides[get_db] = fake_db
    app.dependency_overrides[establish_tenant_context] = fake_tenant_context
    try:
        client = TestClient(app)
        post = client.post("/api/v1/export/ical/entry/1/exception?mutation_id=5")
        get = client.get("/api/v1/export/ical/entry/1/exception?mutation_id=5")
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(establish_tenant_context, None)
    assert post.status_code == 409
    assert "canonical teaching sessions" in post.json()["detail"]
    assert get.status_code == 409
    assert "/ical/series/{series_id}/exception" in get.json()["detail"]


def test_exception_generator_uses_requested_canonical_timezone_and_times():
    ics_text = CalendarSyncService.generate_exception_ical(
        "series@example.test",
        "2026-11-16",
        timezone_name="America/New_York",
        start_time="08:30",
        end_time="10:00",
    )
    assert "X-WR-TIMEZONE:America/New_York" in ics_text
    assert "RECURRENCE-ID;TZID=America/New_York:20261116T083000" in ics_text
    assert "DTSTART;TZID=America/New_York:20261116T083000" in ics_text
    assert "DTEND;TZID=America/New_York:20261116T100000" in ics_text


def test_custom_exception_endpoint_fails_closed_for_caller_controlled_event_identity(dependency_overrides, monkeypatch):
    def arbitrary_exception_must_not_be_built(*args, **kwargs):
        raise AssertionError("caller-controlled exception reached the ICS builder")

    monkeypatch.setattr(CalendarSyncService, "generate_exception_ical", arbitrary_exception_must_not_be_built)
    response = TestClient(app).post(
        "/api/v1/export/ical/exception",
        json={"event_uid": "made-up-series@example.test", "occurrence_date": "2026-11-16", "period": 3},
    )
    assert response.status_code == 409
    assert "tenant-owned" in response.json()["detail"]
    assert "/ical/entry/{entry_id}/exception" in response.json()["detail"]


def test_custom_exception_endpoint_rejects_empty_request_without_fabricating_defaults(dependency_overrides, monkeypatch):
    def arbitrary_exception_must_not_be_built(*args, **kwargs):
        raise AssertionError("empty request reached the ICS builder")

    monkeypatch.setattr(CalendarSyncService, "generate_exception_ical", arbitrary_exception_must_not_be_built)
    response = TestClient(app).post("/api/v1/export/ical/exception")
    assert response.status_code == 409
    assert "cannot be verified" in response.json()["detail"]


def test_occurrence_mutation_routes_bind_tenant_actor_and_idempotency_key(dependency_overrides, monkeypatch):
    from app.services import calendar_mutation_service

    seen = {}
    async def fake_submit(db, **kwargs):
        seen["submit"] = kwargs
        return {"mutation_id": 23, "status": "PENDING", "revision": 1}

    async def fake_decide(db, **kwargs):
        seen["decide"] = kwargs
        return {"mutation_id": 23, "status": "APPROVED", "revision": 2}

    monkeypatch.setattr(calendar_mutation_service, "submit_occurrence_mutation", fake_submit)
    monkeypatch.setattr(calendar_mutation_service, "decide_occurrence_mutation", fake_decide)
    app.dependency_overrides[get_current_user] = lambda: {
        "sub": "scheduler@example.test", "role": "ADMIN", "institution_id": 8,
    }
    try:
        client = TestClient(app)
        submitted = client.post(
            "/api/v1/export/ical/series/17/mutations",
            headers={"Idempotency-Key": "proposal-abc"},
            json={
                "occurrence_start": "2026-11-18T08:00:00+05:30",
                "replacement_start": "2026-11-18T09:00:00+05:30",
                "replacement_end": "2026-11-18T10:00:00+05:30",
                "summary": "Database Systems", "room": "NB-204",
                "faculty": "Faculty 501", "reason": "Room maintenance",
            },
        )
        decision = client.post(
            "/api/v1/export/ical/mutations/23/decision",
            headers={"Idempotency-Key": "decision-abc"},
            json={"decision": "APPROVED", "expected_revision": 1,
                  "reference": "committee-42", "provenance": "signed meeting record"},
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)
    assert submitted.status_code == 201
    assert submitted.json()["status"] == "PENDING"
    assert seen["submit"]["claims"]["sub"] == "scheduler@example.test"
    assert seen["submit"]["idempotency_key"] == "proposal-abc"
    assert decision.status_code == 200
    assert decision.json()["status"] == "APPROVED"
    assert seen["decide"]["idempotency_key"] == "decision-abc"
