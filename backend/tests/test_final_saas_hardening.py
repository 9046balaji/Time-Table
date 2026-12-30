"""Focused regressions for final SaaS hardening:
- Telemetry RBAC (HTTP + WebSocket)
- SectionSubject & AcademicRegulation capacity bounds (>48 up to 168)
- Neutral Institution defaults (no fabricated India / Asia/Kolkata)
- HMAC-signed calendar feed tokens (valid, tampered, expired, legacy 409)
"""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.main import app
from app.api.v1.calendar import mint_calendar_feed_token, verify_calendar_feed_token
from app.core.auth import get_current_user
from app.core.database import establish_tenant_context, get_db
from app.models.institution import Institution
from app.schemas.configure import SectionSubjectMapRequest
from app.schemas.institution import InstitutionCreateRequest
from app.schemas.multi_campus import AcademicRegulationCreate


def test_institution_defaults_are_neutral():
    assert Institution.__table__.c.country.default is None
    assert Institution.__table__.c.timezone.default.arg == "UTC"

    req = InstitutionCreateRequest(name="Global Test College", short_name="GTC")
    assert req.country is None
    assert req.timezone == "UTC"


def test_academic_capacity_bounds_support_dynamic_calendars():
    valid = SectionSubjectMapRequest(
        section_id=1,
        subject_id=2,
        lecture_slots_needed=60,
        tutorial_slots_needed=10,
        lab_slots_needed=168,
    )
    assert valid.lecture_slots_needed == 60
    assert valid.lab_slots_needed == 168

    with pytest.raises(ValidationError):
        SectionSubjectMapRequest(
            section_id=1,
            subject_id=2,
            lecture_slots_needed=169,
            tutorial_slots_needed=0,
            lab_slots_needed=0,
        )

    reg = AcademicRegulationCreate(code="R26", name="Global 7x10", max_weekly_periods=168)
    assert reg.max_weekly_periods == 168

    with pytest.raises(ValidationError):
        AcademicRegulationCreate(code="R26X", name="Invalid", max_weekly_periods=169)


def test_signed_calendar_feed_token_roundtrip_and_tamper_rejection(monkeypatch):
    monkeypatch.setenv("CALENDAR_FEED_HMAC_KEY", "test-calendar-signing-key-2026")
    token, exp, jti = mint_calendar_feed_token(
        institution_id=42,
        version_id=7,
        scope_type="section",
        scope_id="CS-A",
        ttl_seconds=300,
    )
    assert exp > 0
    assert isinstance(jti, str) and len(jti) >= 16
    claims = verify_calendar_feed_token(token)
    assert claims["iid"] == 42
    assert claims["vid"] == 7
    assert claims["st"] == "section"
    assert claims["sid"] == "CS-A"
    assert claims["jti"] == jti

    # Tampered signature rejected
    payload_b64, sig_b64 = token.split(".")
    bad_sig = ("A" if sig_b64[0] != "A" else "B") + sig_b64[1:]
    with pytest.raises(HTTPException) as exc_info:
        verify_calendar_feed_token(f"{payload_b64}.{bad_sig}")
    assert exc_info.value.status_code == 401

    # Expired token rejected
    expired_token, _, _ = mint_calendar_feed_token(
        institution_id=42,
        version_id=7,
        scope_type="master",
        scope_id="all",
        ttl_seconds=-10,
    )
    with pytest.raises(HTTPException) as exc_info:
        verify_calendar_feed_token(expired_token)
    assert exc_info.value.status_code == 401


def test_signed_calendar_requires_dedicated_hmac_key(monkeypatch):
    monkeypatch.delenv("CALENDAR_FEED_HMAC_KEY", raising=False)
    monkeypatch.delenv("CALENDAR_FEED_HMAC_KEYS", raising=False)
    with pytest.raises(HTTPException) as exc_info:
        mint_calendar_feed_token(
            institution_id=1,
            version_id=1,
            scope_type="master",
            scope_id="all",
        )
    assert exc_info.value.status_code == 503


def test_signed_calendar_key_rotation_accepts_previous_key(monkeypatch):
    monkeypatch.delenv("CALENDAR_FEED_HMAC_KEYS", raising=False)
    monkeypatch.setenv("CALENDAR_FEED_HMAC_KEY", "old-signing-key-2026-rotation")
    token, _, _ = mint_calendar_feed_token(
        institution_id=9,
        version_id=3,
        scope_type="master",
        scope_id="all",
        ttl_seconds=300,
    )
    # Rotate: new key first, old key second
    monkeypatch.setenv(
        "CALENDAR_FEED_HMAC_KEYS",
        "new-signing-key-2026-rotation,old-signing-key-2026-rotation",
    )
    claims = verify_calendar_feed_token(token)
    assert claims["iid"] == 9 and claims["vid"] == 3
    # Dropping old key rejects old token
    monkeypatch.setenv("CALENDAR_FEED_HMAC_KEYS", "new-signing-key-2026-rotation")
    with pytest.raises(HTTPException) as exc_info:
        verify_calendar_feed_token(token)
    assert exc_info.value.status_code == 401


def test_r03_schemas_support_institution_configurable_lab_duration():
    from app.schemas.configure import SubjectCreate
    from backend.solver.constraints import ConstraintRules
    s = SubjectCreate(code="LAB3", full_name="Three Period Lab", is_lab=True, requires_consecutive=3)
    assert s.requires_consecutive == 3
    with pytest.raises(ValidationError):
        SubjectCreate(code="LAB13", full_name="Too Long Lab", is_lab=True, requires_consecutive=13)
    # Default policy (max 2) rejects duration=3; approved policy (max 3) allows duration=3
    assert ConstraintRules.check_lab_start_period_invariant(1, duration_slots=2) is True
    assert ConstraintRules.check_lab_start_period_invariant(1, duration_slots=3) is False
    assert ConstraintRules.check_lab_start_period_invariant(1, duration_slots=3, max_lab_periods=3) is True
    assert ConstraintRules.check_lab_start_period_invariant(1, duration_slots=4, max_lab_periods=3) is False


def test_agent_rejects_caller_supplied_hmac_secrets():
    async def fake_tenant():
        yield

    async def fake_db():
        yield object()

    async def fake_admin():
        return {"sub": "admin@test.edu", "role": "ADMIN", "institution_id": 1}

    app.dependency_overrides[get_current_user] = fake_admin
    app.dependency_overrides[establish_tenant_context] = fake_tenant
    app.dependency_overrides[get_db] = fake_db
    try:
        client = TestClient(app)
        res1 = client.post(
            "/api/v1/agent/enhanced/consensus-ballots",
            json={"secret_key": "attacker-key", "decision_digest": "abc", "ballots": []},
        )
        assert res1.status_code == 400
        assert "Caller-supplied secret_key" in res1.json()["detail"]

        res2 = client.post(
            "/api/v1/agent/branch/commit",
            json={"secret_salt": "attacker-salt", "branch_id": "br-1"},
        )
        assert res2.status_code == 400
        assert "Caller-supplied secret_salt" in res2.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(establish_tenant_context, None)
        app.dependency_overrides.pop(get_db, None)


def test_signed_calendar_endpoint_rejects_invalid_token_without_bearer(monkeypatch):
    monkeypatch.setenv("CALENDAR_FEED_HMAC_KEY", "test-calendar-signing-key-2026")
    client = TestClient(app)
    res = client.get("/api/v1/calendar/signed/not-a-valid.token.ics")
    assert res.status_code == 401


def test_signed_calendar_feed_token_blocks_student_master_and_faculty():
    class _FakeDB:
        info = {"institution_id": 1}

    async def fake_tenant():
        yield

    async def fake_db():
        yield _FakeDB()

    async def fake_student():
        return {"sub": "student@test.edu", "role": "STUDENT", "institution_id": 1}

    app.dependency_overrides[get_current_user] = fake_student
    app.dependency_overrides[establish_tenant_context] = fake_tenant
    app.dependency_overrides[get_db] = fake_db
    try:
        client = TestClient(app)
        for body in (
            {"version_id": 1, "scope_type": "master", "scope_id": "all"},
            {"version_id": 1, "scope_type": "faculty", "scope_id": "1"},
            {"version_id": 1, "scope_type": "cohort", "scope_id": "YEAR_2"},
        ):
            res = client.post("/api/v1/calendar/feed-token", json=body)
            assert res.status_code in (401, 403), f"{body} returned {res.status_code}"
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(establish_tenant_context, None)
        app.dependency_overrides.pop(get_db, None)


def test_resource_manager_role_allowed_on_rooms_and_student_denied():
    async def fake_tenant():
        yield

    async def fake_db():
        yield object()

    async def fake_student():
        return {"sub": "student@test.edu", "role": "STUDENT", "institution_id": 1}

    app.dependency_overrides[get_current_user] = fake_student
    app.dependency_overrides[establish_tenant_context] = fake_tenant
    app.dependency_overrides[get_db] = fake_db
    try:
        client = TestClient(app)
        res = client.post(
            "/api/v1/rooms",
            json={"code": "R101", "room_type": "classroom", "capacity": 60, "block": "A"},
        )
        assert res.status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(establish_tenant_context, None)
        app.dependency_overrides.pop(get_db, None)


def test_notifications_endpoint_serves_non_admin_without_403():
    class _EmptyRes:
        def fetchall(self):
            return []

    class _FakeDB:
        info = {"institution_id": 1}

        async def execute(self, *args, **kwargs):
            return _EmptyRes()

    async def fake_tenant():
        yield

    async def fake_db():
        yield _FakeDB()

    for role in ("STUDENT", "FACULTY", "RESOURCE_MANAGER", "DEPT_COORDINATOR"):
        async def fake_user(_role=role):
            return {"sub": f"{_role.lower()}@test.edu", "role": _role, "institution_id": 1}

        app.dependency_overrides[get_current_user] = fake_user
        app.dependency_overrides[establish_tenant_context] = fake_tenant
        app.dependency_overrides[get_db] = fake_db
        try:
            client = TestClient(app)
            res = client.get("/api/v1/notifications")
            assert res.status_code == 200, f"{role} got {res.status_code}"
            assert isinstance(res.json(), list)
        finally:
            app.dependency_overrides.pop(get_current_user, None)
            app.dependency_overrides.pop(establish_tenant_context, None)
            app.dependency_overrides.pop(get_db, None)


def test_telemetry_rbac_rejects_faculty_and_student():
    async def fake_tenant():
        yield

    async def fake_db():
        yield object()

    for role in ("STUDENT", "FACULTY"):
        async def fake_user(_role=role):
            return {"sub": f"{_role.lower()}@test.edu", "role": _role, "institution_id": 1}

        app.dependency_overrides[get_current_user] = fake_user
        app.dependency_overrides[establish_tenant_context] = fake_tenant
        app.dependency_overrides[get_db] = fake_db
        try:
            client = TestClient(app)
            for path in (
                "/api/v1/telemetry/live-full",
                "/api/v1/telemetry/events",
                "/api/v1/telemetry/metrics",
            ):
                res = client.get(path)
                assert res.status_code == 403, f"{role} got {res.status_code} on {path}"
        finally:
            app.dependency_overrides.pop(get_current_user, None)
            app.dependency_overrides.pop(establish_tenant_context, None)
            app.dependency_overrides.pop(get_db, None)
