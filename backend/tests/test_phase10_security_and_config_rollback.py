"""Phase 10 security, JSONB parameter validation, fail-closed calendar, and config rollback tests."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from app.core.security_headers import SecurityHeadersMiddleware
from app.models.academic_year import AcademicYear
from app.models.institution_config import InstitutionConstraintConfig
from app.models.timetable import TimetableVersion
from app.schemas.constraint import ConstraintCreate, ConstraintUpdate
from app.services.institution_service import InstitutionService


@pytest.mark.no_db
def test_constraint_parameters_jsonb_validation_rejects_unsafe_payloads():
    valid = ConstraintCreate(code="HC-TEST", name="Test", parameters={"max_hours": 4, "days": ["MON"]})
    assert valid.parameters == {"max_hours": 4, "days": ["MON"]}

    # Reject $-prefixed operator keys
    with pytest.raises(ValidationError):
        ConstraintUpdate(parameters={"$where": "1==1"})

    # Reject excessive nesting (>4)
    with pytest.raises(ValidationError):
        ConstraintCreate(code="HC-DEEP", name="Deep", parameters={"a": {"b": {"c": {"d": {"e": 1}}}}})

    # Reject >32KB payload
    with pytest.raises(ValidationError):
        ConstraintUpdate(parameters={"blob": "x" * 33000})


@pytest.mark.no_db
def test_security_headers_and_cookie_csrf_guard():
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/api/v1/ping")
    def ping():
        return {"ok": True}

    @app.post("/api/v1/mutate")
    def mutate():
        return {"mutated": True}

    client = TestClient(app)
    r_get = client.get("/api/v1/ping")
    assert r_get.status_code == 200
    assert r_get.headers["X-Content-Type-Options"] == "nosniff"
    assert r_get.headers["X-Frame-Options"] == "DENY"
    assert r_get.headers["Cache-Control"] == "no-store"

    # Cookie-authenticated POST without X-CSRF-Token is rejected with 403
    r_csrf_fail = client.post(
        "/api/v1/mutate",
        cookies={"access_token": "cookie-jwt", "csrf_token": "secret123"},
    )
    assert r_csrf_fail.status_code == 403

    # Matching double-submit X-CSRF-Token succeeds
    r_csrf_ok = client.post(
        "/api/v1/mutate",
        cookies={"access_token": "cookie-jwt", "csrf_token": "secret123"},
        headers={"X-CSRF-Token": "secret123"},
    )
    assert r_csrf_ok.status_code == 200

    # Stateless Bearer API clients bypass cookie CSRF check
    r_bearer = client.post(
        "/api/v1/mutate",
        headers={"Authorization": "Bearer test-token"},
    )
    assert r_bearer.status_code == 200


@pytest.mark.asyncio
async def test_config_rollback_from_version_snapshot_and_fail_closed_missing(async_db_session):
    year = AcademicYear(institution_id=1, year=2033, semester=1, label="Phase 10 AY")
    async_db_session.add(year)
    await async_db_session.flush()

    c1 = InstitutionConstraintConfig(institution_id=1, constraint_code="P10-R1", is_active=False)
    c2 = InstitutionConstraintConfig(institution_id=1, constraint_code="P10-R2", is_active=True)
    ver_ok = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label="P10-SNAP-OK",
        source="SOLVER",
        is_current=False,
        constraint_config_snapshot={"schema_version": 1, "active_rule_codes": ["P10-R1"]},
    )
    ver_no_snap = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label="P10-NO-SNAP",
        source="MANUAL",
        is_current=False,
    )
    async_db_session.add_all([c1, c2, ver_ok, ver_no_snap])
    await async_db_session.flush()

    with pytest.raises(HTTPException) as exc_info:
        await InstitutionService.rollback_config_from_version(async_db_session, 1, ver_no_snap.id)
    assert exc_info.value.status_code == 409

    res = await InstitutionService.rollback_config_from_version(async_db_session, 1, ver_ok.id)
    assert res["status"] == "ROLLED_BACK"
    assert res["restored_active_rule_count"] == 1
    await async_db_session.refresh(c1)
    await async_db_session.refresh(c2)
    assert c1.is_active is True
    assert c2.is_active is False
