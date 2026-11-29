"""Phase 3 tests: Multi-campus hierarchy, dynamic TimeGrid presets, shifts, baskets & tenant isolation."""

from datetime import time
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.exceptions import ConflictException
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.department import Department
from app.models.institution import Institution
from app.models.room import Room
from app.models.section import Section
from app.models.subject import Subject
from app.schemas.institutional_configure import TimeSlotCreate
from app.schemas.multi_campus import (
    AcademicRegulationCreate,
    BuildingCreate,
    CampusCreate,
    ElectiveBasketCreate,
    ProgramCreate,
    RoomProfileUpsert,
    SectionBatchCreate,
    SectionProfileUpsert,
    SubjectProfileUpsert,
    TimeGridPresetRequest,
)
from app.services.institutional_configure_service import InstitutionalConfigureService
from app.services.multi_campus_timegrid_service import MultiCampusTimeGridService
from app.services.solver_calendar_inputs import (
    InvalidSolverCalendar,
    build_dynamic_timegrid_inputs,
    load_tenant_solver_calendar,
)


async def _seed_two_tenants(session: AsyncSession) -> dict[str, int]:
    inst1 = await session.get(Institution, 1)
    if inst1 is None:
        inst1 = Institution(
            id=1,
            short_name="T1",
            name="Tenant One University",
            working_days=["MON", "TUE", "WED", "THU", "FRI", "SAT"],
            daily_periods=8,
            is_active=True,
        )
        session.add(inst1)
    inst2 = await session.get(Institution, 2)
    if inst2 is None:
        inst2 = Institution(
            id=2,
            short_name="T2",
            name="Tenant Two Gulf Campus",
            working_days=["SUN", "MON", "TUE", "WED", "THU"],
            daily_periods=7,
            is_active=True,
        )
        session.add(inst2)
    await session.flush()

    session.info["institution_id"] = 1
    dept1 = Department(institution_id=1, code="ACSE", name="Advanced CSE")
    session.add(dept1)
    await session.flush()

    br1 = Branch(institution_id=1, code="CSE1", name="CSE Branch 1", dept_id=dept1.id)
    ay1 = AcademicYear(institution_id=1, year=2, semester=1, label="II Yr Sem I", is_current=True)
    room1 = Room(institution_id=1, dept_id=dept1.id, code="GPU-101", capacity=70, room_type="lab")
    session.add_all([br1, ay1, room1])
    await session.flush()

    sec1 = Section(
        institution_id=1,
        name="II-CSE-A",
        branch_id=br1.id,
        academic_year_id=ay1.id,
        year_level=2,
        label="A",
        strength=60,
    )
    sub1 = Subject(
        institution_id=1,
        dept_id=dept1.id,
        code="CS201",
        full_name="Deep Learning",
        slot_type="P",
        is_lab=True,
        lab_hours=4,
    )
    session.add_all([sec1, sub1])
    await session.flush()

    session.info["institution_id"] = 2
    dept2 = Department(institution_id=2, code="ECSE", name="Engineering CSE")
    session.add(dept2)
    await session.flush()

    br2 = Branch(institution_id=2, code="CSE2", name="CSE Branch 2", dept_id=dept2.id)
    ay2 = AcademicYear(institution_id=2, year=2, semester=1, label="Y2 S1", is_current=True)
    room2 = Room(institution_id=2, dept_id=dept2.id, code="RM-201", capacity=60, room_type="classroom")
    session.add_all([br2, ay2, room2])
    await session.flush()

    sec2 = Section(
        institution_id=2,
        name="Y2-GULF-A",
        branch_id=br2.id,
        academic_year_id=ay2.id,
        year_level=2,
        label="A",
        strength=50,
    )
    sub2 = Subject(
        institution_id=2,
        dept_id=dept2.id,
        code="CS202",
        full_name="Algorithms",
        slot_type="L",
        is_lab=False,
        lecture_hours=3,
    )
    session.add_all([sec2, sub2])
    await session.commit()
    session.info["institution_id"] = 1
    return {
        "dept1": dept1.id,
        "dept2": dept2.id,
        "ay1": ay1.id,
        "ay2": ay2.id,
        "room1": room1.id,
        "room2": room2.id,
        "sec1": sec1.id,
        "sec2": sec2.id,
        "sub1": sub1.id,
        "sub2": sub2.id,
    }


@pytest.mark.no_db
def test_build_dynamic_timegrid_inputs_supports_sun_thu_12_periods_prayer_and_rejects_overlap():
    institution = SimpleNamespace(working_days=["SUN", "MON", "TUE", "WED", "THU"], daily_periods=12)
    rows = []
    idx = 1
    for day in ("SUN", "MON", "TUE", "WED", "THU"):
        for period in range(1, 13):
            # 45-min slots starting 07:30, leaving a window at 12:30-13:00 on THU for prayer
            base_min = 7 * 60 + 30 + (period - 1) * 45
            if period >= 7:
                base_min += 30
            sh, sm = divmod(base_min, 60)
            eh, em = divmod(base_min + 45, 60)
            rows.append(
                SimpleNamespace(
                    id=idx,
                    shift_id="REGULAR",
                    day=day,
                    period=period,
                    slot_label=f"P{period}",
                    start_time=time(sh, sm),
                    end_time=time(eh, em),
                    is_blocked=False,
                    block_reason=None,
                )
            )
            idx += 1

    rows.append(
        SimpleNamespace(
            id=999,
            shift_id="REGULAR",
            day="THU",
            period=0,
            slot_label="Jummah Prayer",
            start_time=time(12, 0),
            end_time=time(12, 30),
            is_blocked=True,
            block_reason="PRAYER_INTERVAL:Jummah",
        )
    )

    result = build_dynamic_timegrid_inputs(institution, rows)
    assert len(result.teaching_slots) == 60
    assert result.teaching_slots[0]["day"] == "SUN"
    assert result.teaching_slots[-1]["period"] == 12
    assert len(result.blocked_intervals) == 1
    assert result.blocked_intervals[0]["interval_type"] == "PRAYER_INTERVAL"

    # Overlapping blocked interval must fail closed
    overlapping_rows = list(rows) + [
        SimpleNamespace(
            id=1000,
            shift_id="REGULAR",
            day="THU",
            period=0,
            slot_label="Bad Overlap",
            start_time=time(12, 20),
            end_time=time(12, 50),
            is_blocked=True,
            block_reason="INSTITUTIONAL_BREAK",
        )
    ]
    with pytest.raises(InvalidSolverCalendar, match="overlaps"):
        build_dynamic_timegrid_inputs(institution, overlapping_rows)


@pytest.mark.asyncio
async def test_generate_timegrid_presets_shifts_and_backward_compatibility(async_db_session: AsyncSession):
    await _seed_two_tenants(async_db_session)

    async_db_session.info["institution_id"] = 2
    svc_t2 = MultiCampusTimeGridService(async_db_session, institution_id=2)
    me_res = await svc_t2.generate_timegrid_from_preset(
        TimeGridPresetRequest(
            preset_key="MIDDLE_EAST_SUN_THU",
            sync_legacy_time_slots=True,
        )
    )
    assert me_res["working_days"] == ["SUN", "MON", "TUE", "WED", "THU"]
    assert me_res["daily_periods"] == 7

    # Dynamic loader accepts SUN..THU cleanly
    me_slots = await load_tenant_solver_calendar(async_db_session, 2, allow_dynamic=True)
    assert len(me_slots) == 35
    assert {s["day"] for s in me_slots} == {"SUN", "MON", "TUE", "WED", "THU"}

    # Legacy 6x8 loader rejects SUN as unsupported
    with pytest.raises(InvalidSolverCalendar, match="SUN"):
        await load_tenant_solver_calendar(async_db_session, 2, allow_dynamic=False)

    # Dual shift on tenant 1 preserves REGULAR while adding EVENING shift
    async_db_session.info["institution_id"] = 1
    svc_t1 = MultiCampusTimeGridService(async_db_session, institution_id=1)
    aicte_res = await svc_t1.generate_timegrid_from_preset(
        TimeGridPresetRequest(
            preset_key="INDIAN_AICTE_6X8",
            shift_code="REGULAR",
            sync_legacy_time_slots=True,
        )
    )
    assert aicte_res["created_period_configs"] == 60  # 6*(8 periods + 2 breaks)
    assert aicte_res["synced_legacy_slots"] == 60

    evening_res = await svc_t1.generate_timegrid_from_preset(
        TimeGridPresetRequest(
            preset_key="DUAL_SHIFT_MORNING_EVENING",
            sync_legacy_time_slots=False,
        )
    )
    assert evening_res["shift_code"] == "EVENING"

    legacy_t1 = await load_tenant_solver_calendar(async_db_session, 1, allow_dynamic=False)
    evening_t1 = await load_tenant_solver_calendar(async_db_session, 1, shift_id="EVENING", allow_dynamic=True)
    assert len(legacy_t1) == 48
    assert len(evening_t1) == 72
    assert all(slot["shift_id"] == "EVENING" for slot in evening_t1)


@pytest.mark.asyncio
async def test_multi_campus_hierarchy_cross_tenant_isolation_and_entity_profiles(async_db_session: AsyncSession):
    ids = await _seed_two_tenants(async_db_session)
    svc_t1 = MultiCampusTimeGridService(async_db_session, institution_id=1)
    svc_t2 = MultiCampusTimeGridService(async_db_session, institution_id=2)

    campus1 = await svc_t1.create_campus(CampusCreate(code="MAIN", name="Main Campus", is_default=True))
    bld1 = await svc_t1.create_building(BuildingCreate(campus_id=campus1.id, code="NB", name="New Block", floors_count=6))
    prog1 = await svc_t1.create_program(ProgramCreate(dept_id=ids["dept1"], code="BTECH-AI", name="B.Tech AI"))
    reg1 = await svc_t1.create_regulation(AcademicRegulationCreate(program_id=prog1.id, code="R25", name="Reg 2025"))

    basket1 = await svc_t1.create_elective_basket(
        ElectiveBasketCreate(
            academic_year_id=ids["ay1"],
            code="PE-AI",
            name="AI Professional Elective",
            year_level=3,
            slots_per_week=3,
            subject_ids=[ids["sub1"]],
        )
    )
    assert basket1["subject_ids"] == [ids["sub1"]]

    batch1 = await svc_t1.create_section_batch(SectionBatchCreate(section_id=ids["sec1"], batch_name="B1", student_count=30))
    assert batch1.batch_name == "B1"

    room_prof = await svc_t1.upsert_room_profile(
        RoomProfileUpsert(
            room_id=ids["room1"],
            campus_id=campus1.id,
            building_id=bld1.id,
            equipment_tags=["gpu", "a100", "GPU"],
            allowed_shift_codes=["REGULAR"],
        )
    )
    assert room_prof["equipment_tags"] == ["A100", "GPU"]

    sec_prof = await svc_t1.upsert_section_profile(
        SectionProfileUpsert(
            section_id=ids["sec1"],
            campus_id=campus1.id,
            program_id=prog1.id,
            regulation_id=reg1.id,
            shift_code="REGULAR",
        )
    )
    assert sec_prof["regulation_id"] == reg1.id

    sub_prof = await svc_t1.upsert_subject_profile(
        SubjectProfileUpsert(
            subject_id=ids["sub1"],
            delivery_modality="LABORATORY",
            required_equipment_tags=["gpu"],
            lab_batch_required=True,
        )
    )
    assert sub_prof["required_equipment_tags"] == ["GPU"]

    # Cross-tenant FK references must all fail closed with ConflictException
    async_db_session.info["institution_id"] = 2
    with pytest.raises(ConflictException):
        await svc_t2.create_building(BuildingCreate(campus_id=campus1.id, code="HACK", name="Hijacked"))
    with pytest.raises(ConflictException):
        await svc_t2.create_program(ProgramCreate(dept_id=ids["dept1"], code="HACK", name="Hijacked"))
    with pytest.raises(ConflictException):
        await svc_t2.create_regulation(AcademicRegulationCreate(program_id=prog1.id, code="HACK", name="Hijacked"))
    with pytest.raises(ConflictException):
        await svc_t2.create_elective_basket(
            ElectiveBasketCreate(
                academic_year_id=ids["ay1"],
                code="HACK",
                name="Hijacked",
                year_level=2,
                subject_ids=[ids["sub1"]],
            )
        )
    with pytest.raises(ConflictException):
        await svc_t2.create_section_batch(SectionBatchCreate(section_id=ids["sec1"], batch_name="B1", student_count=20))
    with pytest.raises(ConflictException):
        await svc_t2.upsert_room_profile(RoomProfileUpsert(room_id=ids["room1"], equipment_tags=["GPU"]))
    with pytest.raises(ConflictException):
        await svc_t2.upsert_section_profile(SectionProfileUpsert(section_id=ids["sec1"], campus_id=campus1.id))
    with pytest.raises(ConflictException):
        await svc_t2.upsert_subject_profile(SubjectProfileUpsert(subject_id=ids["sub1"]))


@pytest.mark.asyncio
async def test_time_slot_allows_non_vfstr_hours_and_api_enforces_rbac(async_db_session: AsyncSession):
    ids = await _seed_two_tenants(async_db_session)
    async_db_session.info["institution_id"] = 1
    cfg_svc = InstitutionalConfigureService(async_db_session)

    # Historically hardcoded VFSTR breaks (09:55-10:10 & 12:40-13:40) are no longer globally banned
    created = await cfg_svc.create_time_slot(
        TimeSlotCreate(
            day="SUN",
            period=1,
            slot_label="Morning P1",
            start_time=time(9, 55),
            end_time=time(10, 45),
            is_blocked=False,
        )
    )
    assert created.day == "SUN"

    # Adjacent overlapping interval still blocked dynamically
    with pytest.raises(ConflictException, match="overlaps"):
        await cfg_svc.create_time_slot(
            TimeSlotCreate(
                day="SUN",
                period=2,
                slot_label="Overlapping P2",
                start_time=time(10, 30),
                end_time=time(11, 20),
                is_blocked=False,
            )
        )

    from backend.main import app

    async def override_db():
        yield async_db_session

    async def student_user():
        return {"sub": "stud@vfstr.edu", "role": "STUDENT", "institution_id": 1}

    async def admin_user():
        return {"sub": "admin@vfstr.edu", "role": "ADMIN", "institution_id": 1}

    app.dependency_overrides[get_db] = override_db
    try:
        app.dependency_overrides[get_current_user] = student_user
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            denied = await client.get("/api/v1/configure/campuses")
            assert denied.status_code == 403

        app.dependency_overrides[get_current_user] = admin_user
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            c_resp = await client.post(
                "/api/v1/configure/campuses",
                json={"code": "NORTH", "name": "North Campus", "is_default": False},
            )
            assert c_resp.status_code == 201
            assert c_resp.json()["code"] == "NORTH"

            p_resp = await client.post(
                "/api/v1/configure/time-grids/generate-from-preset",
                json={"preset_key": "INTERNATIONAL_5X7_MWF", "sync_legacy_time_slots": False},
            )
            assert p_resp.status_code == 200
            assert p_resp.json()["working_days"] == ["MON", "TUE", "WED", "THU", "FRI"]

            mismatch = await client.put(
                f"/api/v1/configure/rooms/{ids['room1']}/profile",
                json={"room_id": ids["room2"], "equipment_tags": ["GPU"]},
            )
            assert mismatch.status_code == 400

            # Valid profile upsert + GET readback + Campus PUT + safe delete checks
            ok_prof = await client.put(
                f"/api/v1/configure/rooms/{ids['room1']}/profile",
                json={"room_id": ids["room1"], "equipment_tags": ["GPU", "H100"]},
            )
            assert ok_prof.status_code == 200
            prof_list = await client.get("/api/v1/configure/rooms/profiles")
            assert prof_list.status_code == 200
            assert any(p["room_id"] == ids["room1"] for p in prof_list.json())

            single_prof = await client.get(f"/api/v1/configure/rooms/{ids['room1']}/profile")
            assert single_prof.status_code == 200
            assert single_prof.json()["equipment_tags"] == ["GPU", "H100"]

            cid = c_resp.json()["id"]
            u_resp = await client.put(
                f"/api/v1/configure/campuses/{cid}",
                json={"code": "NORTH", "name": "North Flagship Campus", "is_default": False},
            )
            assert u_resp.status_code == 200
            assert u_resp.json()["name"] == "North Flagship Campus"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_phase3_safe_delete_guards_and_shift_lifecycle(async_db_session: AsyncSession):
    await _seed_two_tenants(async_db_session)
    async_db_session.info["institution_id"] = 1
    svc = MultiCampusTimeGridService(async_db_session, institution_id=1)

    c = await svc.create_campus(CampusCreate(code="SOUTH", name="South Campus"))
    b = await svc.create_building(BuildingCreate(campus_id=c.id, code="SB", name="South Block"))
    with pytest.raises(ConflictException, match="building"):
        await svc.delete_campus(c.id)
    await svc.delete_building(b.id)
    await svc.delete_campus(c.id)

    await svc.generate_timegrid_from_preset(
        TimeGridPresetRequest(preset_key="DUAL_SHIFT_MORNING_EVENING", sync_legacy_time_slots=False)
    )
    with pytest.raises(ConflictException, match="REGULAR"):
        await svc.delete_shift("REGULAR")
    await svc.delete_shift("EVENING")
    assert all(s.code != "EVENING" for s in await svc.list_shifts())


@pytest.mark.no_db
def test_phase3_alembic_filter_covers_composite_fks_and_uniques():
    from sqlalchemy import Column, ForeignKeyConstraint, Integer, MetaData, Table, UniqueConstraint
    from app.core.alembic_filter import include_object

    meta = MetaData()
    tbl = Table("buildings", meta, Column("institution_id", Integer), Column("id", Integer), Column("campus_id", Integer))
    for fk_name in (
        "fk_buildings_campus_composite",
        "fk_regulations_program_composite",
        "fk_room_profiles_room_composite",
        "fk_room_profiles_campus_composite",
        "fk_room_profiles_building_composite",
        "fk_section_profiles_section_composite",
        "fk_section_profiles_campus_composite",
        "fk_section_profiles_program_composite",
        "fk_section_profiles_regulation_composite",
        "fk_subject_profiles_subject_composite",
    ):
        fk = ForeignKeyConstraint(["institution_id", "campus_id"], ["buildings.institution_id", "buildings.id"], name=fk_name)
        assert include_object(fk, fk_name, "foreign_key_constraint", True, None) is False

    for uq_name in (
        "uq_campuses_inst_id",
        "uq_buildings_inst_id",
        "uq_programs_inst_id",
        "uq_academic_regulations_inst_id",
    ):
        uq = UniqueConstraint("institution_id", "id", name=uq_name)
        assert include_object(uq, uq_name, "unique_constraint", True, None) is False


@pytest.mark.no_db
def test_dynamic_custom_rules_and_audit_support_sunday_and_period_12():
    from pydantic import ValidationError
    from backend.solver.custom_rules import compile_active_custom_rules
    from backend.solver.custom_rule_audit import evaluate_custom_rules

    compiled = compile_active_custom_rules([
        {
            "code": "BAN-SUN-12",
            "type": "HARD",
            "weight": 100,
            "is_active": True,
            "is_custom": True,
            "parameters": {"kind": "ban_slot", "day": "SUN", "period": 12, "section": "Y2-GULF-A"},
        },
        {
            "code": "WIN-SUN-THU",
            "type": "HARD",
            "weight": 100,
            "is_active": True,
            "is_custom": True,
            "parameters": {
                "kind": "time_window",
                "section": "Y2-GULF-A",
                "allowed_days": ["SUN", "MON", "TUE", "WED", "THU"],
                "allowed_periods": [1, 2, 12],
                "year_level": 7,
            },
        },
    ])
    assert len(compiled) == 2

    ev = evaluate_custom_rules(
        [{"section": "Y2-GULF-A", "day": "SUN", "period": 12, "year_level": 7, "room": "RM-201"}],
        compiled,
    )
    by_code = {item["source_code"]: item for item in ev}
    assert by_code["BAN-SUN-12"]["status"] == "FAIL"
    assert by_code["WIN-SUN-THU"]["status"] == "PASS"

    with pytest.raises((ValidationError, ValueError)):
        compile_active_custom_rules([
            {
                "code": "BAD-P17",
                "type": "HARD",
                "weight": 100,
                "is_active": True,
                "is_custom": True,
                "parameters": {"kind": "ban_slot", "day": "SUN", "period": 17},
            }
        ])


@pytest.mark.asyncio
async def test_constraint_context_service_preserves_custom_building_tokens(async_db_session: AsyncSession):
    from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
    from app.services.constraint_context_service import ConstraintContextService

    ids = await _seed_two_tenants(async_db_session)
    async_db_session.info["institution_id"] = 2
    async_db_session.add(
        Room(institution_id=2, dept_id=ids["dept2"], code="ENG-301", block="North Engineering Wing", capacity=60, room_type="classroom")
    )
    await async_db_session.commit()

    tok = set_current_institution_id(2)
    try:
        ConstraintContextService.invalidate_cache(2)
        await ConstraintContextService.refresh_if_needed(db=async_db_session, force=True)
        state = ConstraintContextService._state()
        assert state["room_to_block"]["ENG-301"] == "NORTH_ENGINEERING_WING"
    finally:
        reset_current_institution_id(tok)
