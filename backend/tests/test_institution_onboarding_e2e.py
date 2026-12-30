"""Comprehensive end-to-end backend tests for Institution Onboarding, Presets, Session Switch, Governance & Readiness."""

from __future__ import annotations

from typing import Any, Dict
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import auth as auth_mod
from app.core.auth import get_current_user, validate_access_token
from app.core.auth_database import get_auth_db
from app.core.database import establish_tenant_context, get_db
from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
from app.core.security import authenticate_membership
from app.models.institution import Institution
from app.models.institution_config import InstitutionPeriodConfig, SectionBatch
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.time_slot import TimeSlot
from app.models.user import User
from app.schemas.institution import InstitutionCreateRequest
from app.schemas.multi_campus import TimeGridPresetRequest
from app.services.institution_service import InstitutionService
from app.services.multi_campus_timegrid_service import MultiCampusTimeGridService
from app.services.multi_campus_timegrid_service import get_preset_catalog, resolve_preset_defaults
from main import app


@pytest.mark.no_db
def test_institution_create_rejects_invalid_calendar_inputs_instead_of_coercing_them():
    valid = InstitutionCreateRequest(
        name="Preset Validation College",
        short_name="PRESET-VALIDATION",
        preset_key="DUAL_SHIFT_MORNING_EVENING",
        working_days=["monday", "SAT"],
        morning_start="08:15",
        defer_timegrid=True,
    )
    assert valid.preset_key == "DUAL_SHIFT_MORNING_EVENING"
    assert valid.working_days == ["MON", "SAT"]
    custom_defaults = resolve_preset_defaults("CUSTOM")
    assert custom_defaults["working_days"] == ["MON", "TUE", "WED", "THU", "FRI"]
    assert any(item["key"] == "CUSTOM" for item in get_preset_catalog())

    with pytest.raises(ValidationError, match="preset_key"):
        InstitutionCreateRequest(
            name="Preset Validation College",
            short_name="PRESET-VALIDATION",
            preset_key="INTERNATIONAL_5X7_MWFX",
            defer_timegrid=True,
        )

    with pytest.raises(ValidationError, match="morning_start"):
        InstitutionCreateRequest(
            name="Invalid Clock College",
            short_name="INVALID-CLOCK",
            morning_start="99:99",
            defer_timegrid=True,
        )

    with pytest.raises(ValidationError, match="working_days"):
        InstitutionCreateRequest(
            name="Invalid Day College",
            short_name="INVALID-DAY",
            working_days=["MON", "MONDAY"],
            defer_timegrid=True,
        )

    with pytest.raises(ValidationError, match="admin_role"):
        InstitutionCreateRequest(
            name="Invalid Admin Role College",
            short_name="INVALID-ADMIN-ROLE",
            admin_role="SUPER_ADMIN",
            defer_timegrid=True,
        )

    with pytest.raises(ValueError, match="Unsupported time-grid preset key"):
        resolve_preset_defaults("INTERNATIONAL_5X7_MWFX")


@pytest.mark.no_db
def test_per_day_period_caps_are_strict_and_normalized_in_both_calendar_requests():
    institution = InstitutionCreateRequest(
        name="Period Caps College",
        short_name="PERIOD-CAPS",
        per_day_period_caps={"mon": 3, "SAT": 5},
        defer_timegrid=True,
    )
    calendar = TimeGridPresetRequest(
        working_days=["MON", "SAT"],
        per_day_period_caps={"mon": 3, "SAT": 5},
    )
    assert institution.per_day_period_caps == {"MON": 3, "SAT": 5}
    assert calendar.per_day_period_caps == {"MON": 3, "SAT": 5}

    for invalid_caps in (
        {"MON": True},
        {"MON": "3"},
        {"MONDAY": 3},
        {"MON": 3, "mon": 4},
        {"MON": 0},
        {"MON": 17},
    ):
        with pytest.raises(ValidationError, match="per_day_period_caps"):
            InstitutionCreateRequest(
                name="Invalid Period Caps College",
                short_name="INVALID-PERIOD-CAPS",
                per_day_period_caps=invalid_caps,
                defer_timegrid=True,
            )
        with pytest.raises(ValidationError, match="per_day_period_caps"):
            TimeGridPresetRequest(per_day_period_caps=invalid_caps)


async def _ensure_inst1(session: AsyncSession) -> None:
    inst1 = await session.get(Institution, 1)
    if inst1 is None:
        session.add(
            Institution(
                id=1,
                name="Primary Flagship University",
                short_name="FLAGSHIP",
                working_days=["MON", "TUE", "WED", "THU", "FRI"],
                daily_periods=7,
                is_active=True,
            )
        )
        await session.flush()


@pytest.mark.asyncio
async def test_institution_member_cannot_read_another_institutions_timegrid(
    async_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
):
    """Tenant membership is checked before any institution-scoped service query."""
    async def override_db():
        yield async_db_session

    async def override_user():
        return {"sub": "member@example.test", "role": "INSTITUTION_ADMIN", "institution_id": 1}

    service_read = AsyncMock()
    monkeypatch.setattr(InstitutionService, "list_timegrid", service_read)
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_auth_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/api/v1/institutions/2/timegrid")

        assert response.status_code == 403
        service_read.assert_not_awaited()
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_onboarding_presets_overrides_dual_shift_and_admin_login(async_db_session: AsyncSession):
    await _ensure_inst1(async_db_session)

    async def override_db():
        yield async_db_session

    current_actor: Dict[str, Any] = {
        "sub": "superadmin@platform.io",
        "role": "SUPER_ADMIN",
        "institution_id": 1,
        "dept_id": 1,
    }

    async def override_user():
        return current_actor

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            presets_res = await client.get("/api/v1/institutions/presets")
            assert presets_res.status_code == 200
            presets = {p["key"]: p for p in presets_res.json()}
            assert presets["INTERNATIONAL_5X7_MWF"]["period_duration_minutes"] == 55
            assert presets["DUAL_SHIFT_MORNING_EVENING"]["shift_codes"] == ["REGULAR", "EVENING"]

            # Create dual-shift college with custom country/timezone/start/caps and admin user
            create_res = await client.post(
                "/api/v1/institutions",
                json={
                    "name": "Gulf Skyline Polytechnic",
                    "short_name": "GSP-POLY",
                    "domain": "gsp.edu.ae",
                    "country": "AE",
                    "timezone": "Asia/Dubai",
                    "academic_year_start_month": 9,
                    "preset_key": "DUAL_SHIFT_MORNING_EVENING",
                    "working_days": ["SUN", "MON", "TUE", "WED", "THU"],
                    "daily_periods": 8,
                    "period_duration_minutes": 45,
                    "morning_start": "07:45",
                    "breaks": [
                        {
                            "label": "TEA",
                            "interval_type": "INSTITUTIONAL_BREAK",
                            "after_period": 2,
                            "duration_minutes": 10,
                        },
                        {
                            "label": "THU PRAYER",
                            "interval_type": "PRAYER_INTERVAL",
                            "after_period": 4,
                            "duration_minutes": 25,
                            "days": ["THU"],
                        },
                        {
                            "label": "FINAL BREAK",
                            "interval_type": "MEAL_INTERVAL",
                            "after_period": 8,
                            "duration_minutes": 35,
                            "days": ["SUN", "MON", "TUE", "WED"],
                        },
                    ],
                    "per_day_period_caps": {"THU": 5},
                    "admin_email": "dean@gsp.edu.ae",
                    "admin_password": "StrongPassword#2026",
                    "admin_role": "INSTITUTION_ADMIN",
                },
            )
            assert create_res.status_code == 201, create_res.text
            body = create_res.json()
            inst = body["institution"]
            gsp_id = int(inst["id"])
            assert inst["country"] == "AE"
            assert inst["timezone"] == "Asia/Dubai"
            assert inst["academic_year_start_month"] == 9
            assert set(inst["working_days"]) == {"SUN", "MON", "TUE", "WED", "THU"}
            assert inst["daily_periods"] == 8
            assert inst["period_duration_minutes"] == 45
            assert inst["morning_start"] == "07:45"
            assert body["admin_user"]["email"] == "dean@gsp.edu.ae"

            # Verify dual shifts & THU cap applied in TimeGrid endpoint
            tg_res = await client.get(f"/api/v1/institutions/{gsp_id}/timegrid")
            assert tg_res.status_code == 200
            tg_rows = tg_res.json()
            assert {r["shift_id"] for r in tg_rows} == {"REGULAR", "EVENING"}
            thu_regular = [r for r in tg_rows if r["shift_id"] == "REGULAR" and r["day"] == "THU" and not r["is_blocked"]]
            assert len(thu_regular) == 5
            for shift_code in ("REGULAR", "EVENING"):
                shift_rows = [r for r in tg_rows if r["shift_id"] == shift_code]
                tea = next(r for r in shift_rows if r["day"] == "SUN" and r["slot_label"] == "TEA")
                assert tea["is_blocked"] is True
                assert tea["interval_type"] == "INSTITUTIONAL_BREAK"
                assert tea["duration_minutes"] == 10
                prayer = next(r for r in shift_rows if r["day"] == "THU" and r["slot_label"] == "THU PRAYER")
                assert prayer["interval_type"] == "PRAYER_INTERVAL"
                assert prayer["duration_minutes"] == 25
                final_break = next(r for r in shift_rows if r["day"] == "SUN" and r["slot_label"] == "FINAL BREAK")
                assert final_break["interval_type"] == "MEAL_INTERVAL"
                assert final_break["duration_minutes"] == 35
                assert final_break["start_time"] == "13:55:00"

            # Verify seeded admin authenticates cleanly via membership auth
            auth_user = await authenticate_membership(async_db_session, "dean@gsp.edu.ae", "StrongPassword#2026")
            assert auth_user is not None
            assert auth_user["institution_id"] == gsp_id
            assert auth_user["role"] == "INSTITUTION_ADMIN"

            # Verify metadata update works cleanly
            upd_res = await client.put(
                f"/api/v1/institutions/{gsp_id}",
                json={"academic_year_start_month": 10, "timezone": "Asia/Muscat"},
            )
            assert upd_res.status_code == 200
            assert upd_res.json()["academic_year_start_month"] == 10
            assert upd_res.json()["timezone"] == "Asia/Muscat"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_dual_shift_onboarding_rolls_back_tenant_when_second_shift_fails(
    async_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
):
    await _ensure_inst1(async_db_session)
    original_generate = MultiCampusTimeGridService.generate_timegrid_from_preset

    async def fail_evening(self, payload, *, commit=True):
        if payload.shift_code == "EVENING":
            raise RuntimeError("simulated evening calendar failure")
        return await original_generate(self, payload, commit=commit)

    monkeypatch.setattr(MultiCampusTimeGridService, "generate_timegrid_from_preset", fail_evening)
    payload = InstitutionCreateRequest(
        name="Atomic Dual Shift College",
        short_name="ATOMIC-DS",
        preset_key="DUAL_SHIFT_MORNING_EVENING",
        working_days=["MON", "TUE", "WED", "THU", "FRI"],
        daily_periods=7,
        period_duration_minutes=45,
        breaks=[],
    )

    with pytest.raises(RuntimeError, match="simulated evening calendar failure"):
        await InstitutionService.create_institution(async_db_session, payload)
    await async_db_session.rollback()

    assert await async_db_session.scalar(
        select(Institution.id).where(Institution.short_name == "ATOMIC-DS")
    ) is None
    assert await async_db_session.scalar(
        select(InstitutionPeriodConfig.id).where(InstitutionPeriodConfig.institution_id != 1)
    ) is None


@pytest.mark.asyncio
async def test_institution_onboarding_can_defer_calendar_materialization(
    async_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
):
    """A custom-calendar tenant can be created without an implicit legacy grid."""
    await _ensure_inst1(async_db_session)
    generate_grid = AsyncMock()
    monkeypatch.setattr(MultiCampusTimeGridService, "generate_timegrid_from_preset", generate_grid)

    payload = InstitutionCreateRequest(
        name="Deferred Calendar College",
        short_name="DEFER-CAL",
        defer_timegrid=True,
    )

    await InstitutionService.create_institution(async_db_session, payload)

    institution_id = await async_db_session.scalar(
        select(Institution.id).where(Institution.short_name == "DEFER-CAL")
    )
    assert institution_id is not None
    generate_grid.assert_not_awaited()
    assert await async_db_session.scalar(
        select(InstitutionPeriodConfig.id).where(InstitutionPeriodConfig.institution_id == institution_id)
    ) is None
    assert await async_db_session.scalar(
        select(TimeSlot.id).where(TimeSlot.institution_id == institution_id)
    ) is None


@pytest.mark.asyncio
async def test_super_admin_switch_session_and_constraints_and_bootstrap_validation(
    async_db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(auth_mod, "_ensure_not_revoked", AsyncMock(return_value=None))
    await _ensure_inst1(async_db_session)
    # Seed a foreign-tenant reference before any request establishes tenant 2
    # on this session; the preview must never resolve it for the new tenant.
    async_db_session.add(Faculty(
        institution_id=1,
        employee_id="FOREIGN-ONLY-FACULTY",
        name="Foreign Tenant Test Faculty",
    ))
    # Seed SUPER_ADMIN user row for token validation test
    async_db_session.add(
        User(
            institution_id=1,
            email="super@platform.io",
            password_hash="not_used_directly",
            role="SUPER_ADMIN",
            is_active=True,
        )
    )
    await async_db_session.flush()

    async def override_db():
        yield async_db_session

    current_actor: Dict[str, Any] = {
        "sub": "super@platform.io",
        "role": "SUPER_ADMIN",
        "institution_id": 1,
        "dept_id": 1,
    }

    async def override_user():
        return current_actor

    async def override_tenant_context():
        token = set_current_institution_id(current_actor["institution_id"])
        try:
            yield
        finally:
            reset_current_institution_id(token)

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_auth_db] = override_db
    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[establish_tenant_context] = override_tenant_context
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            async def preview_bootstrap(payload: Dict[str, Any]):
                return await client.post(f"/api/v1/institutions/{nordic_id}/bootstrap/preview", json=payload)

            async def confirm_bootstrap(payload: Dict[str, Any], preview_response: Any):
                return await client.post(
                    f"/api/v1/institutions/{nordic_id}/bootstrap",
                    json={"payload": payload, "preview_token": preview_response.json()["preview_token"]},
                )

            create_res = await client.post(
                "/api/v1/institutions",
                json={
                    "name": "Nordic Design College",
                    "short_name": "NORDIC",
                    "preset_key": "INTERNATIONAL_5X7_MWF",
                },
            )
            assert create_res.status_code == 201
            nordic_id = int(create_res.json()["institution"]["id"])

            # Switch session issues scoped JWT accepted by validate_access_token
            sw_res = await client.post(f"/api/v1/institutions/{nordic_id}/switch-session")
            assert sw_res.status_code == 200, sw_res.text
            sw_data = sw_res.json()
            assert sw_data["institution_id"] == nordic_id
            validated = await validate_access_token(sw_data["access_token"], db=async_db_session)
            assert validated["institution_id"] == nordic_id
            assert validated["home_institution_id"] == 1
            assert validated["role"] == "SUPER_ADMIN"

            # Non-SUPER_ADMIN cannot switch tenant session
            current_actor = {"sub": "staff@nordic.edu", "role": "ADMIN", "institution_id": nordic_id}
            denied_sw = await client.post("/api/v1/institutions/1/switch-session")
            assert denied_sw.status_code == 403

            # Toggle constraint policy inside onboarding
            cons_res = await client.get(f"/api/v1/institutions/{nordic_id}/constraints")
            assert cons_res.status_code == 200
            cons_list = cons_res.json()
            assert len(cons_list) == 6
            first_code = cons_list[0]["constraint_code"]
            put_c = await client.put(
                f"/api/v1/institutions/{nordic_id}/constraints/{first_code}",
                json={"is_enabled": False, "weight": 250},
            )
            assert put_c.status_code == 200
            assert put_c.json()["is_enabled"] is False
            assert put_c.json()["weight"] == 250

            # Unknown faculty reference returns clean 422 instead of dropping instructor
            missing_bootstrap_identity = await client.post(
                f"/api/v1/institutions/{nordic_id}/bootstrap/preview",
                json={},
            )
            assert missing_bootstrap_identity.status_code == 422
            missing_fields = {str(item["loc"][-1]) for item in missing_bootstrap_identity.json()["detail"]}
            assert {"department_code", "academic_year", "campus_code"} <= missing_fields

            bootstrap_identity = {
                "department_code": "MECH",
                "department_name": "Mechanical Engineering",
                "branch_code": "MECH",
                "branch_name": "B.Tech Mechanical Engineering",
                "academic_year": 2026,
                "semester": 1,
                "academic_label": "2026-27 Semester 1",
                "campus_code": "NORDIC-MAIN",
                "campus_name": "Nordic Main Campus",
                "building_code": "NORDIC-A",
                "building_name": "Academic Block A",
            }
            empty_bootstrap_preview = await preview_bootstrap(bootstrap_identity)
            assert empty_bootstrap_preview.status_code == 200, empty_bootstrap_preview.text

            missing_section_configuration = await preview_bootstrap({
                **bootstrap_identity,
                "sections": [{"label": "A", "name": "DES-A"}],
            })
            assert missing_section_configuration.status_code == 422
            section_error_fields = {
                str(item["loc"][-1]) for item in missing_section_configuration.json()["detail"]
            }
            assert {"year_level", "strength", "shift_code"} <= section_error_fields

            missing_assignment_demand = await preview_bootstrap({
                **bootstrap_identity,
                "assignments": [{"section_name": "DES-A", "subject_code": "DES101"}],
            })
            assert missing_assignment_demand.status_code == 422
            demand_error_fields = {
                str(item["loc"][-1]) for item in missing_assignment_demand.json()["detail"]
            }
            assert {"lecture_slots", "tutorial_slots", "lab_slots"} <= demand_error_fields

            bad_payload = {
                    **bootstrap_identity,
                    "rooms": [{"code": "N101", "room_type": "classroom", "capacity": 50, "block": "A", "gpu_capable": False, "is_ada_accessible": True}],
                    "faculty": [{"employee_id": "NF1", "name": "Prof. Astrid", "designation": "Assistant Professor", "max_hours_per_week": 18, "max_daily_classes": 5}],
                    "subjects": [{"code": "DES101", "full_name": "Design Studio", "lecture_hours": 3, "tutorial_hours": 0, "lab_hours": 0, "is_lab": False, "gpu_required": False, "slot_type": "L", "delivery_modality": "THEORY", "lab_batch_required": False}],
                    "sections": [{
                        "year_level": 1,
                        "label": "A",
                        "name": "DES-A",
                        "strength": 40,
                        "shift_code": "REGULAR",
                    }],
                    "assignments": [
                        {
                            "section_name": "DES-A",
                            "subject_code": "DES101",
                            "lecture_slots": 3,
                            "tutorial_slots": 0,
                            "lab_slots": 0,
                            "lecture_faculty_emp_id": "NON_EXISTENT",
                        }
                    ],
                }
            bad_preview = await preview_bootstrap(bad_payload)
            assert bad_preview.status_code == 200, bad_preview.text
            assert bad_preview.json()["summary"]["rejected"] > 0
            bad_boot = await confirm_bootstrap(bad_payload, bad_preview)
            assert bad_boot.status_code == 422

            duplicate_payload = {
                **bad_payload,
                "rooms": [
                    {"code": "DUP-N101", "room_type": "classroom", "capacity": 50, "block": "A", "gpu_capable": False, "is_ada_accessible": True},
                    {"code": " dup-n101 ", "room_type": "classroom", "capacity": 50, "block": "A", "gpu_capable": False, "is_ada_accessible": True},
                ],
            }
            duplicate_preview = await preview_bootstrap(duplicate_payload)
            assert duplicate_preview.status_code == 200, duplicate_preview.text
            assert any(
                operation.get("code") == "DUPLICATE_NATURAL_KEY"
                and operation.get("entity") == "rooms"
                for operation in duplicate_preview.json()["operations"]
            )
            duplicate_confirmation = await confirm_bootstrap(duplicate_payload, duplicate_preview)
            assert duplicate_confirmation.status_code == 422

            cross_tenant_payload = {
                **bad_payload,
                "faculty": [],
                "assignments": [{
                    "section_name": "DES-A",
                    "subject_code": "DES101",
                    "lecture_slots": 3,
                    "tutorial_slots": 0,
                    "lab_slots": 0,
                    "lecture_faculty_emp_id": "FOREIGN-ONLY-FACULTY",
                }],
            }
            cross_tenant_preview = await preview_bootstrap(cross_tenant_payload)
            assert cross_tenant_preview.status_code == 200, cross_tenant_preview.text
            assert any(
                operation.get("code") == "UNKNOWN_FACULTY"
                for operation in cross_tenant_preview.json()["operations"]
            )
            cross_tenant_confirmation = await confirm_bootstrap(cross_tenant_payload, cross_tenant_preview)
            assert cross_tenant_confirmation.status_code == 422

            # Bootstrap with unassigned faculty triggers MISSING_INSTRUCTOR in readiness report
            bootstrap_payload = {
                **bootstrap_identity,
                "rooms": [
                    {"code": "N101", "room_type": "classroom", "capacity": 30, "block": "A", "gpu_capable": False, "is_ada_accessible": True},
                    {"code": "N102", "room_type": "lab", "capacity": 30, "block": "A", "gpu_capable": False, "is_ada_accessible": True},
                ],
                "faculty": [{"employee_id": "NF1", "name": "Prof. Astrid", "designation": "Assistant Professor", "max_hours_per_week": 18, "max_daily_classes": 5}],
                "subjects": [{
                    "code": "DES101",
                    "full_name": "Design Studio",
                    "lecture_hours": 3,
                    "tutorial_hours": 0,
                    "lab_hours": 2,
                    "is_lab": True,
                    "gpu_required": False,
                    "slot_type": "L",
                    "delivery_modality": "THEORY",
                    "lab_batch_required": True,
                }],
                "sections": [{
                    "year_level": 1,
                    "label": "A",
                    "name": "DES-A",
                    "strength": 55,
                    "shift_code": "REGULAR",
                }],
                "assignments": [
                    {
                        "section_name": "DES-A",
                        "subject_code": "DES101",
                        "lecture_slots": 3,
                        "tutorial_slots": 0,
                        "lab_slots": 2,
                    }
                ],
            }
            room_count_before_preview = await async_db_session.scalar(select(func.count()).select_from(Room).where(Room.institution_id == nordic_id))
            initial_preview = await preview_bootstrap(bootstrap_payload)
            assert initial_preview.status_code == 200, initial_preview.text
            assert initial_preview.json()["status"] == "PREVIEW"
            assert initial_preview.json()["summary"]["create"] > 0
            room_count_after_preview = await async_db_session.scalar(select(func.count()).select_from(Room).where(Room.institution_id == nordic_id))
            assert room_count_after_preview == room_count_before_preview
            ok_boot = await confirm_bootstrap(bootstrap_payload, initial_preview)
            assert ok_boot.status_code == 200
            assert ok_boot.json()["readback"]["verified"] is True
            readback_fields = {
                (row["entity"], row["key"]): row["values"]
                for row in ok_boot.json()["readback"]["persisted"]
            }
            assert readback_fields[("rooms", "N101")]["capacity"] == 30
            assert readback_fields[("room_profiles", "N101")]["allowed_shift_codes"] is None
            assert readback_fields[("sections", "2026/1:DES-A")]["strength"] == 55
            assert readback_fields[("academic_periods", "2026/1")]["label"] == "2026-27 Semester 1"
            assert readback_fields[("departments", "MECH")]["name"] == "Mechanical Engineering"

            # Read the persisted entities back through their tenant-scoped API
            # list routes; service-internal planner output alone does not prove
            # the configuration consumers can see the committed records.
            # The overridden request DB session must mirror the authenticated
            # tenant just as the production get_db dependency does.
            async_db_session.info["institution_id"] = nordic_id
            tenant_headers = {"Authorization": f"Bearer {sw_data['access_token']}"}
            years_read = await client.get("/api/v1/configure/academic-years", headers=tenant_headers)
            departments_read = await client.get("/api/v1/configure/departments", headers=tenant_headers)
            branches_read = await client.get("/api/v1/configure/branches", headers=tenant_headers)
            campuses_read = await client.get("/api/v1/configure/campuses", headers=tenant_headers)
            buildings_read = await client.get("/api/v1/configure/buildings", headers=tenant_headers)
            rooms_read = await client.get("/api/v1/rooms", headers=tenant_headers)
            faculty_read = await client.get("/api/v1/faculty", headers=tenant_headers)
            subjects_read = await client.get("/api/v1/configure/subjects", headers=tenant_headers)
            sections_read = await client.get("/api/v1/configure/sections", headers=tenant_headers)
            for response in (
                years_read, departments_read, branches_read, campuses_read,
                buildings_read, rooms_read, faculty_read, subjects_read, sections_read,
            ):
                assert response.status_code == 200, response.text

            year_row = next(row for row in years_read.json() if row["year"] == 2026 and row["semester"] == 1)
            department_row = next(row for row in departments_read.json() if row["code"] == "MECH")
            branch_row = next(row for row in branches_read.json() if row["code"] == "MECH")
            campus_row = next(row for row in campuses_read.json() if row["code"] == "NORDIC-MAIN")
            building_row = next(row for row in buildings_read.json() if row["code"] == "NORDIC-A")
            room_rows = rooms_read.json()["items"]
            faculty_rows = faculty_read.json()["items"]
            subject_row = next(row for row in subjects_read.json() if row["code"] == "DES101")
            section_row = next(row for row in sections_read.json() if row["name"] == "DES-A")
            assert year_row["label"] == "2026-27 Semester 1"
            assert department_row["name"] == "Mechanical Engineering"
            assert branch_row["name"] == "B.Tech Mechanical Engineering"
            assert campus_row["name"] == "Nordic Main Campus"
            assert building_row["name"] == "Academic Block A"
            assert next(row for row in room_rows if row["code"] == "N101")["capacity"] == 30
            assert next(row for row in faculty_rows if row["employee_id"] == "NF1")["name"] == "Prof. Astrid"
            assert not any(row["employee_id"] == "FOREIGN-ONLY-FACULTY" for row in faculty_rows)
            assert subject_row["full_name"] == "Design Studio"
            assert section_row["strength"] == 55
            assignments_read = await client.get(
                "/api/v1/configure/assignments", params={"section_id": section_row["id"]}, headers=tenant_headers,
            )
            assert assignments_read.status_code == 200, assignments_read.text
            assignment_row = next(row for row in assignments_read.json() if row["subject_code"] == "DES101")
            assert assignment_row["lecture_slots_needed"] == 3

            readback_failure_payload = {
                **bootstrap_payload,
                "rooms": [{**bootstrap_payload["rooms"][0], "capacity": 31}, bootstrap_payload["rooms"][1]],
            }
            readback_failure_preview = await preview_bootstrap(readback_failure_payload)
            assert readback_failure_preview.status_code == 200, readback_failure_preview.text
            with monkeypatch.context() as readback_patch:
                readback_patch.setattr(
                    InstitutionService,
                    "_readback_bootstrap",
                    AsyncMock(side_effect=RuntimeError("driver detail must not escape")),
                )
                readback_failure = await confirm_bootstrap(readback_failure_payload, readback_failure_preview)
            assert readback_failure.status_code == 200, readback_failure.text
            assert readback_failure.json()["saved"] is True
            assert readback_failure.json()["readback"]["verified"] is False
            assert "driver detail must not escape" not in readback_failure.text
            assert "Refresh before continuing" in readback_failure.json()["readback"]["message"]

            retained_preview_payload = {**bootstrap_payload, "rooms": [bootstrap_payload["rooms"][0]]}
            retained_preview = await preview_bootstrap(retained_preview_payload)
            assert retained_preview.status_code == 200, retained_preview.text
            assert any(op["action"] == "retained" and op["key"] == "N102" for op in retained_preview.json()["operations"])
            nested_preview_payload = {
                **bootstrap_payload,
                "sections": [{**bootstrap_payload["sections"][0], "batches": [{"batch_name": "A1", "student_count": 28}]}],
                "elective_baskets": [{"code": "DES-E1", "name": "Design Elective Basket", "year_level": 1, "slots_per_week": 3, "subject_codes": ["DES101"]}],
            }
            nested_preview = await preview_bootstrap(nested_preview_payload)
            assert nested_preview.status_code == 200, nested_preview.text
            nested_entities = {op["entity"] for op in nested_preview.json()["operations"] if op["action"] == "create"}
            assert {"section_batches", "elective_baskets", "elective_basket_subjects"} <= nested_entities
            nested_boot = await confirm_bootstrap(nested_preview_payload, nested_preview)
            assert nested_boot.status_code == 200, nested_boot.text
            assert nested_boot.json()["readback"]["verified"] is True
            baskets_read = await client.get("/api/v1/configure/elective-baskets", headers=tenant_headers)
            batches_read = await client.get(
                "/api/v1/configure/section-batches", params={"section_id": section_row["id"]}, headers=tenant_headers,
            )
            assert baskets_read.status_code == 200, baskets_read.text
            assert batches_read.status_code == 200, batches_read.text
            basket_row = next(row for row in baskets_read.json() if row["code"] == "DES-E1")
            assert basket_row["name"] == "Design Elective Basket"
            assert subject_row["id"] in basket_row["subject_ids"]
            batch_row = next(row for row in batches_read.json() if row["batch_name"] == "A1")
            assert batch_row["student_count"] == 28
            # Preserve the later readiness-gate scenario, which verifies the
            # section remains blocked when its required lab batches are absent.
            readback_batch = await async_db_session.get(SectionBatch, batch_row["id"])
            assert readback_batch is not None
            await async_db_session.delete(readback_batch)
            await async_db_session.flush()
            changed_payload = {
                **bootstrap_payload,
                "rooms": [
                    {**bootstrap_payload["rooms"][0], "capacity": 35},
                    bootstrap_payload["rooms"][1],
                ],
                "sections": [{**bootstrap_payload["sections"][0], "strength": 60}],
            }
            stale_preview = await preview_bootstrap(changed_payload)
            assert stale_preview.status_code == 200, stale_preview.text
            room_row = (await async_db_session.execute(select(Room).where(
                Room.institution_id == nordic_id, Room.code == "N101",
            ))).scalar_one()
            room_row.capacity = 32
            await async_db_session.flush()
            stale_confirmation = await confirm_bootstrap(changed_payload, stale_preview)
            assert stale_confirmation.status_code == 409, stale_confirmation.text

            changed_preview = await preview_bootstrap(changed_payload)
            assert changed_preview.status_code == 200, changed_preview.text
            changed_boot = await confirm_bootstrap(changed_payload, changed_preview)
            assert changed_boot.status_code == 200, changed_boot.text
            assert changed_boot.json()["readback"]["verified"] is True
            changed_summary = changed_boot.json()["reconciliation"]
            assert changed_summary["updated"]["rooms"] == 1
            assert changed_summary["updated"]["sections"] == 1
            assert changed_summary["created"].get("rooms", 0) == 0

            unchanged_preview = await preview_bootstrap(changed_payload)
            assert unchanged_preview.status_code == 200, unchanged_preview.text
            unchanged_boot = await confirm_bootstrap(changed_payload, unchanged_preview)
            assert unchanged_boot.status_code == 200, unchanged_boot.text
            unchanged_summary = unchanged_boot.json()["reconciliation"]
            assert unchanged_summary["unchanged"]["rooms"] == 2
            assert unchanged_summary["unchanged"]["sections"] == 1
            readiness = (await client.get(f"/api/v1/institutions/{nordic_id}/readiness")).json()
            assert readiness["gate_status"] != "READY"
            issue_codes = {item["code"] for item in readiness["master_data_issues"]}
            assert "MISSING_INSTRUCTOR" in issue_codes
            assert "ROOMS_INSUFFICIENT_CAPACITY" in issue_codes
            assert "MISSING_LAB_BATCHES" in issue_codes

            from app.api.v1.solve_jobs import _require_default_readiness
            with pytest.raises(HTTPException) as generation_gate:
                await _require_default_readiness(async_db_session, nordic_id)
            assert generation_gate.value.status_code == 409
            detail = generation_gate.value.detail
            assert isinstance(detail, dict)
            assert detail["code"] == "INSTITUTION_READINESS_BLOCKED"
            assert any("sub-batches" in blocker for blocker in detail["blockers"])

            # List versions returns an empty list cleanly prior to solving
            vers_res = await client.get(f"/api/v1/institutions/{nordic_id}/versions")
            assert vers_res.status_code == 200
            assert vers_res.json() == []
    finally:
        app.dependency_overrides.clear()
