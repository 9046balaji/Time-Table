"""Phase 3 tests: Multi-campus hierarchy, dynamic TimeGrid presets, shifts, baskets & tenant isolation."""

from datetime import time
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.auth import get_current_user
from app.core.database import get_db
from app.core.exceptions import ConflictException
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.campus import CalendarShift
from app.models.department import Department
from app.models.institution import Institution
from app.models.institution_config import InstitutionPeriodConfig
from app.models.room import Room
from app.models.section import Section
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.schemas.institutional_configure import TimeSlotCreate
from app.schemas.multi_campus import (
    AcademicRegulationCreate,
    BreakWindowInput,
    BuildingCreate,
    CalendarShiftCreate,
    CalendarShiftUpdate,
    CampusCreate,
    ElectiveBasketCreate,
    ProgramCreate,
    PeriodConfigCalendarReplace,
    PeriodConfigSlotInput,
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


@pytest.mark.no_db
@pytest.mark.parametrize("period", [1.5, "1.5", float("nan"), float("inf")])
def test_dynamic_timegrid_rejects_non_integral_periods_instead_of_truncating(period):
    institution = SimpleNamespace(working_days=["MON"], daily_periods=2)
    row = SimpleNamespace(
        id=1, shift_id="REGULAR", day="MON", period=period, slot_label="P1",
        start_time=time(8, 0), end_time=time(8, 50), is_blocked=False, block_reason=None,
    )

    with pytest.raises(InvalidSolverCalendar, match="Period must be an integer"):
        build_dynamic_timegrid_inputs(institution, [row])


@pytest.mark.no_db
def test_dynamic_timegrid_requires_explicit_shift_for_mixed_shift_solver_domain():
    institution = SimpleNamespace(working_days=["MON"], daily_periods=1)
    rows = [
        SimpleNamespace(
            id=1, shift_id="MORNING", day="MON", period=1, slot_label="P1",
            start_time=time(8, 0), end_time=time(8, 50), is_blocked=False, block_reason=None,
        ),
        SimpleNamespace(
            id=2, shift_id="EVENING", day="MON", period=1, slot_label="P1",
            start_time=time(14, 0), end_time=time(14, 50), is_blocked=False, block_reason=None,
        ),
    ]

    with pytest.raises(InvalidSolverCalendar, match="multiple shifts; select one shift"):
        build_dynamic_timegrid_inputs(institution, rows)

    morning = build_dynamic_timegrid_inputs(institution, rows, shift_id="MORNING")
    assert len(morning.teaching_slots) == 1
    assert morning.teaching_slots[0]["shift_id"] == "MORNING"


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
async def test_new_shift_preset_persists_requested_name_and_rejects_rename(async_db_session: AsyncSession):
    ids = await _seed_two_tenants(async_db_session)
    service = MultiCampusTimeGridService(async_db_session, institution_id=1)

    await service.generate_timegrid_from_preset(TimeGridPresetRequest(
        academic_year_id=ids["ay1"],
        preset_key="CUSTOM",
        shift_code="AFTERNOON",
        shift_name="Afternoon Teaching Shift",
        working_days=["MON"],
        daily_periods=2,
        period_duration_minutes=45,
        breaks=[BreakWindowInput(
            label="Tea Break",
            after_period=1,
            duration_minutes=10,
        )],
    ))

    created_shift = (await async_db_session.execute(select(CalendarShift).where(
        CalendarShift.institution_id == 1,
        CalendarShift.academic_year_id == ids["ay1"],
        CalendarShift.code == "AFTERNOON",
    ))).scalar_one()
    assert created_shift.name == "Afternoon Teaching Shift"
    saved_rows = await service.list_period_configs("AFTERNOON", academic_year_id=ids["ay1"])
    assert len(saved_rows) == 3
    assert sum(row.is_blocked for row in saved_rows) == 1

    with pytest.raises(ConflictException, match="only be supplied when creating a new shift"):
        await service.generate_timegrid_from_preset(TimeGridPresetRequest(
            academic_year_id=ids["ay1"],
            preset_key="CUSTOM",
            shift_code="AFTERNOON",
            shift_name="A Different Name",
            working_days=["MON"],
            daily_periods=2,
            period_duration_minutes=45,
            breaks=[BreakWindowInput(label="Tea Break", after_period=1, duration_minutes=10)],
        ))


@pytest.mark.asyncio
async def test_academic_year_calendar_replaces_default_days_and_breaks(async_db_session: AsyncSession):
    ids = await _seed_two_tenants(async_db_session)
    service = MultiCampusTimeGridService(async_db_session, institution_id=1)
    await service.generate_timegrid_from_preset(TimeGridPresetRequest(
        preset_key="INDIAN_AICTE_6X8",
        shift_code="REGULAR",
    ))

    # Academic period one has a different week and a Sunday-only break.
    await service.generate_timegrid_from_preset(TimeGridPresetRequest(
        academic_year_id=ids["ay1"],
        preset_key="CUSTOM",
        shift_code="REGULAR",
        working_days=["SUN", "MON", "TUE", "WED", "THU"],
        daily_periods=4,
        period_duration_minutes=45,
        breaks=[BreakWindowInput(
            label="SUNDAY PRAYER",
            interval_type="PRAYER_INTERVAL",
            after_period=2,
            duration_minutes=20,
            days=["SUN"],
        )],
    ))

    ay3 = AcademicYear(
        institution_id=1,
        year=3,
        semester=1,
        label="AY 3 / Semester I",
        is_current=False,
    )
    async_db_session.add(ay3)
    await async_db_session.flush()
    await service.generate_timegrid_from_preset(TimeGridPresetRequest(
        academic_year_id=int(ay3.id),
        preset_key="CUSTOM",
        shift_code="REGULAR",
        working_days=["MON", "TUE", "WED", "THU", "FRI"],
        daily_periods=3,
        period_duration_minutes=50,
        breaks=[BreakWindowInput(
            label="WEDNESDAY MEAL",
            interval_type="MEAL_INTERVAL",
            after_period=1,
            duration_minutes=35,
            days=["WED"],
        )],
    ))

    institution_rows = await service.list_period_configs(
        "REGULAR", academic_year_id=None, institution_wide_only=True,
    )
    assert institution_rows
    assert all(row.academic_year_id is None for row in institution_rows)
    # The configure admin list keeps its existing broad no-year semantics;
    # only explicit institution-wide preview/edit callers request defaults.
    all_year_rows = await service.list_period_configs("REGULAR", academic_year_id=None)
    assert {row.academic_year_id for row in all_year_rows} == {
        None, ids["ay1"], int(ay3.id),
    }
    from app.services.institution_service import InstitutionService

    preview_rows = await InstitutionService.list_timegrid(
        async_db_session, 1, shift_code="REGULAR",
    )
    assert preview_rows
    assert all(row["academic_year_id"] is None for row in preview_rows)

    global_readback = await service.replace_period_calendar(PeriodConfigCalendarReplace(
        shift_id="REGULAR",
        rows=[PeriodConfigSlotInput(
            day="MON", period=1, slot_label="P1",
            start_time=time(8, 0), end_time=time(8, 45),
        )],
    ))
    assert len(global_readback) == 1
    assert global_readback[0].academic_year_id is None

    year_rows = await service.list_period_configs("REGULAR", academic_year_id=ids["ay1"])
    assert {row.day for row in year_rows} == {"SUN", "MON", "TUE", "WED", "THU"}
    assert not any(row.day == "FRI" and row.period > 0 for row in year_rows)
    assert [(row.day, row.block_reason) for row in year_rows if row.is_blocked] == [
        ("SUN", "SUNDAY PRAYER"),
    ]
    ay3_rows = await service.list_period_configs("REGULAR", academic_year_id=int(ay3.id))
    assert {row.day for row in ay3_rows} == {"MON", "TUE", "WED", "THU", "FRI"}
    assert [(row.day, row.block_reason) for row in ay3_rows if row.is_blocked] == [
        ("WED", "WEDNESDAY MEAL"),
    ]

    solver_slots = await load_tenant_solver_calendar(
        async_db_session,
        1,
        shift_id="REGULAR",
        academic_year_id=ids["ay1"],
        allow_dynamic=True,
    )
    assert len(solver_slots) == 20
    assert {row["day"] for row in solver_slots} == {"SUN", "MON", "TUE", "WED", "THU"}
    ay3_solver_slots = await load_tenant_solver_calendar(
        async_db_session,
        1,
        shift_id="REGULAR",
        academic_year_id=int(ay3.id),
        allow_dynamic=True,
    )
    assert len(ay3_solver_slots) == 15
    assert {row["day"] for row in ay3_solver_slots} == {"MON", "TUE", "WED", "THU", "FRI"}


@pytest.mark.asyncio
async def test_year_and_shift_calendars_persist_distinct_breaks_and_read_back(async_db_session: AsyncSession):
    ids = await _seed_two_tenants(async_db_session)
    async_db_session.info["institution_id"] = 1
    service = MultiCampusTimeGridService(async_db_session, institution_id=1)

    year_three = AcademicYear(
        institution_id=1,
        year=3,
        semester=1,
        label="AY 3 / Semester I",
        is_current=False,
    )
    async_db_session.add(year_three)
    await async_db_session.flush()

    calendars = [
        (ids["ay1"], "MORNING", time(8, 0), 2, 45, "MORNING TEA", 1, 15),
        (ids["ay1"], "EVENING", time(14, 0), 2, 50, "EVENING MEAL", 1, 20),
        (int(year_three.id), "MORNING", time(9, 0), 3, 40, "YEAR 3 BREAK", 2, 25),
    ]
    for year_id, shift_code, start_time, period_count, duration, label, after_period, break_minutes in calendars:
        await service.create_shift(CalendarShiftCreate(
            academic_year_id=year_id,
            code=shift_code,
            name=f"{shift_code.title()} {year_id}",
            start_time=start_time,
            end_time=time(18, 0),
            is_default=shift_code == "MORNING",
        ))
        await service.generate_timegrid_from_preset(TimeGridPresetRequest(
            academic_year_id=year_id,
            preset_key="CUSTOM",
            shift_code=shift_code,
            working_days=["MON"],
            daily_periods=period_count,
            period_duration_minutes=duration,
            morning_start=start_time,
            breaks=[BreakWindowInput(
                label=label,
                interval_type="INSTITUTIONAL_BREAK",
                after_period=after_period,
                duration_minutes=break_minutes,
            )],
        ))

    expected = [
        (ids["ay1"], "MORNING", "MORNING TEA", time(8, 45), time(9, 0), 2),
        (ids["ay1"], "EVENING", "EVENING MEAL", time(14, 50), time(15, 10), 2),
        (int(year_three.id), "MORNING", "YEAR 3 BREAK", time(10, 20), time(10, 45), 3),
    ]
    for year_id, shift_code, label, start, end, period_count in expected:
        rows = await service.list_period_configs(shift_code, academic_year_id=year_id)
        teaching_rows = [row for row in rows if not row.is_blocked]
        blocked_rows = [row for row in rows if row.is_blocked]
        assert len(teaching_rows) == period_count
        assert len(blocked_rows) == 1
        assert (blocked_rows[0].block_reason, blocked_rows[0].start_time, blocked_rows[0].end_time) == (
            label, start, end,
        )
        solver_slots = await load_tenant_solver_calendar(
            async_db_session,
            1,
            shift_id=shift_code,
            academic_year_id=year_id,
            allow_dynamic=True,
        )
        assert [(slot["day"], slot["period"], slot["start_time"], slot["end_time"]) for slot in solver_slots] == [
            (row.day, row.period, row.start_time.strftime("%H:%M"), row.end_time.strftime("%H:%M"))
            for row in teaching_rows
        ]

    # The selected year/shift read must not leak another shift or year’s break.
    ay1_morning = await service.list_period_configs("MORNING", academic_year_id=ids["ay1"])
    ay1_evening = await service.list_period_configs("EVENING", academic_year_id=ids["ay1"])
    year3_morning = await service.list_period_configs("MORNING", academic_year_id=int(year_three.id))
    assert [row.block_reason for row in ay1_morning if row.is_blocked] == ["MORNING TEA"]
    assert [row.block_reason for row in ay1_evening if row.is_blocked] == ["EVENING MEAL"]
    assert [row.block_reason for row in year3_morning if row.is_blocked] == ["YEAR 3 BREAK"]


@pytest.mark.asyncio
async def test_composite_teaching_span_and_transition_intervals_round_trip(async_db_session: AsyncSession):
    ids = await _seed_two_tenants(async_db_session)
    service = MultiCampusTimeGridService(async_db_session, institution_id=1)
    rows = await service.replace_period_calendar(PeriodConfigCalendarReplace(
        academic_year_id=ids["ay1"],
        shift_id="CSE-Y4",
        create_shift=True,
        shift_name="CSE Fourth Year",
        rows=[
            PeriodConfigSlotInput(
                day="MON", period=1, slot_label="P1–P2 LAB",
                start_time=time(8, 30), end_time=time(10, 30),
                coordinate_span=2,
            ),
            PeriodConfigSlotInput(
                day="MON", period=-1, slot_label="TRANSITION 1",
                start_time=time(10, 30), end_time=time(10, 50),
                is_blocked=True, interval_type="TRANSITION",
            ),
            PeriodConfigSlotInput(
                day="MON", period=3, slot_label="P3",
                start_time=time(10, 50), end_time=time(11, 40),
            ),
        ],
    ))

    lab = next(row for row in rows if row.period == 1)
    transition = next(row for row in rows if row.interval_type == "TRANSITION")
    assert (lab.start_time, lab.end_time, lab.coordinate_span, lab.is_blocked) == (
        time(8, 30), time(10, 30), 2, False,
    )
    assert (transition.period, transition.slot_label, transition.start_time, transition.end_time) == (
        -1, "TRANSITION 1", time(10, 30), time(10, 50),
    )
    assert transition.is_blocked is True
    assert next(row for row in rows if row.period == 3).coordinate_span == 1


@pytest.mark.asyncio
async def test_irregular_year_calendar_is_saved_atomically_without_mutating_inherited_shift(async_db_session: AsyncSession):
    ids = await _seed_two_tenants(async_db_session)
    async_db_session.info["institution_id"] = 1
    service = MultiCampusTimeGridService(async_db_session, institution_id=1)
    inherited = await service.create_shift(CalendarShiftCreate(
        code="REGULAR",
        name="Institution Regular",
        start_time=time(8, 15),
        end_time=time(16, 0),
        is_default=True,
    ))
    rows = [
        PeriodConfigSlotInput(day="MON", period=1, slot_label="P1", start_time=time(8, 15), end_time=time(9, 0)),
        PeriodConfigSlotInput(
            day="MON", period=-1, slot_label="TEA", start_time=time(9, 0), end_time=time(9, 15),
            is_blocked=True, block_reason="TEA", interval_type="INSTITUTIONAL_BREAK",
        ),
        PeriodConfigSlotInput(day="MON", period=2, slot_label="P2", start_time=time(9, 15), end_time=time(10, 0)),
        PeriodConfigSlotInput(day="MON", period=3, slot_label="P3", start_time=time(10, 20), end_time=time(11, 10)),
    ]

    saved = await service.replace_period_calendar(PeriodConfigCalendarReplace(
        academic_year_id=ids["ay1"], shift_id="REGULAR", rows=rows,
    ))
    assert len(saved) == 4
    assert [(row.period, row.start_time, row.end_time) for row in saved if not row.is_blocked] == [
        (1, time(8, 15), time(9, 0)),
        (2, time(9, 15), time(10, 0)),
        (3, time(10, 20), time(11, 10)),
    ]
    assert [(row.block_reason, row.start_time, row.end_time) for row in saved if row.is_blocked] == [
        ("TEA", time(9, 0), time(9, 15)),
    ]

    inherited_after = await async_db_session.get(CalendarShift, inherited.id)
    year_override = (await async_db_session.execute(select(CalendarShift).where(
        CalendarShift.institution_id == 1,
        CalendarShift.academic_year_id == ids["ay1"],
        CalendarShift.code == "REGULAR",
    ))).scalar_one()
    assert inherited_after is not None
    assert (inherited_after.start_time, inherited_after.end_time) == (time(8, 15), time(16, 0))
    assert (year_override.start_time, year_override.end_time) == (time(8, 15), time(11, 10))
    global_rows = (await async_db_session.execute(select(InstitutionPeriodConfig).where(
        InstitutionPeriodConfig.institution_id == 1,
        InstitutionPeriodConfig.academic_year_id.is_(None),
        InstitutionPeriodConfig.shift_id == "REGULAR",
    ))).scalars().all()
    assert global_rows == []

    invalid_rows = [rows[0], rows[1], rows[2].model_copy(update={"start_time": time(9, 5)})]
    with pytest.raises(ConflictException, match="overlap"):
        await service.replace_period_calendar(PeriodConfigCalendarReplace(
            academic_year_id=ids["ay1"], shift_id="REGULAR", rows=invalid_rows,
        ))
    after_failed_edit = await service.list_period_configs("REGULAR", academic_year_id=ids["ay1"])
    assert [(row.period, row.start_time, row.end_time) for row in after_failed_edit] == [
        (row.period, row.start_time, row.end_time) for row in saved
    ]


@pytest.mark.asyncio
async def test_irregular_calendar_put_route_round_trips_complete_scope(async_db_session: AsyncSession):
    ids = await _seed_two_tenants(async_db_session)
    async_db_session.info["institution_id"] = 1
    from backend.main import app

    async def override_db():
        yield async_db_session

    async def admin_user():
        return {"sub": "admin@vfstr.edu", "role": "ADMIN", "institution_id": 1}

    old_db_override = app.dependency_overrides.get(get_db)
    old_user_override = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = admin_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            legacy_single_slot = await client.post(
                "/api/v1/configure/period-configs/slot",
                json={
                    "academic_year_id": ids["ay1"],
                    "shift_id": "MORNING",
                    "day": "MON",
                    "period": 1,
                    "slot_label": "P1",
                    "start_time": "08:00:00",
                    "end_time": "08:40:00",
                },
            )
            assert legacy_single_slot.status_code == 409, legacy_single_slot.text
            assert "complete year/shift calendar" in legacy_single_slot.json()["detail"]

            payload = {
                "academic_year_id": ids["ay1"],
                "shift_id": "MORNING",
                "create_shift": True,
                "shift_name": "Year-specific morning",
                "rows": [
                    {"day": "MON", "period": 1, "slot_label": "P1", "start_time": "08:00:00", "end_time": "08:40:00"},
                    {"day": "MON", "period": -1, "slot_label": "TEA", "start_time": "08:40:00", "end_time": "08:55:00", "is_blocked": True, "block_reason": "TEA", "interval_type": "INSTITUTIONAL_BREAK"},
                    {"day": "MON", "period": 2, "slot_label": "P2", "start_time": "08:55:00", "end_time": "09:40:00"},
                    {"day": "TUE", "period": 1, "slot_label": "P1", "start_time": "08:05:00", "end_time": "08:45:00"},
                ],
            }
            invalid_payload = {
                **payload,
                "rows": [
                    *payload["rows"][:2],
                    {**payload["rows"][2], "start_time": "08:50:00"},
                    payload["rows"][3],
                ],
            }
            rejected = await client.put("/api/v1/configure/period-configs/calendar", json=invalid_payload)
            assert rejected.status_code == 409, rejected.text
            no_teaching = await client.put("/api/v1/configure/period-configs/calendar", json={
                **payload,
                "rows": [payload["rows"][1]],
            })
            assert no_teaching.status_code == 409, no_teaching.text
            assert (await async_db_session.execute(select(func.count()).select_from(CalendarShift).where(
                CalendarShift.institution_id == 1,
                CalendarShift.academic_year_id == ids["ay1"],
                CalendarShift.code == "MORNING",
            ))).scalar_one() == 0

            saved = await client.put("/api/v1/configure/period-configs/calendar", json=payload)
            assert saved.status_code == 200, saved.text
            assert len(saved.json()) == 4
            assert {row["day"] for row in saved.json()} == {"MON", "TUE"}
            assert [row["block_reason"] for row in saved.json() if row["is_blocked"]] == ["TEA"]

            read_back = await client.get(
                "/api/v1/configure/period-configs",
                params={"academic_year_id": ids["ay1"], "shift_id": "MORNING"},
            )
            assert read_back.status_code == 200, read_back.text
            assert read_back.json() == saved.json()
    finally:
        if old_db_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = old_db_override
        if old_user_override is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = old_user_override


@pytest.mark.asyncio
async def test_calendar_preset_only_removes_unmaterialized_rows_and_preserves_clock_identity(async_db_session: AsyncSession):
    ids = await _seed_two_tenants(async_db_session)
    calendar_service = MultiCampusTimeGridService(async_db_session, institution_id=1)
    initial = TimeGridPresetRequest(
        academic_year_id=ids["ay1"],
        preset_key="CUSTOM",
        shift_code="REGULAR",
        working_days=["MON", "TUE"],
        daily_periods=2,
        period_duration_minutes=45,
        breaks=[],
    )
    await calendar_service.generate_timegrid_from_preset(initial)

    saved_configs = (await async_db_session.execute(select(InstitutionPeriodConfig).where(
        InstitutionPeriodConfig.institution_id == 1,
        InstitutionPeriodConfig.academic_year_id == ids["ay1"],
        InstitutionPeriodConfig.shift_id == "REGULAR",
    ).order_by(InstitutionPeriodConfig.day, InstitutionPeriodConfig.period))).scalars().all()
    saved_config_state = [
        (row.id, row.day, row.period, row.slot_label, row.start_time, row.end_time, row.duration_minutes)
        for row in saved_configs
    ]
    assert len(saved_config_state) == 4

    await InstitutionalConfigureService(async_db_session).create_time_slot(TimeSlotCreate(
        academic_year_id=ids["ay1"],
        shift_code="REGULAR",
        day="MON",
        period=1,
        slot_label="Calendar P1",
        start_time=time(8, 15),
        end_time=time(9, 0),
    ))
    saved_time_slot_ids = (await async_db_session.execute(select(TimeSlot.id).where(
        TimeSlot.institution_id == 1,
        TimeSlot.academic_year_id == ids["ay1"],
        TimeSlot.shift_code == "REGULAR",
    ).order_by(TimeSlot.id))).scalars().all()
    assert saved_time_slot_ids

    removal_request = TimeGridPresetRequest(
        academic_year_id=ids["ay1"],
        preset_key="CUSTOM",
        shift_code="REGULAR",
        working_days=["MON"],
        daily_periods=1,
        period_duration_minutes=50,
        breaks=[],
        replace_existing_shift=True,
    )
    with pytest.raises(ConflictException, match="already materialized as timetable time slots"):
        await calendar_service.generate_timegrid_from_preset(removal_request)

    unchanged_configs = (await async_db_session.execute(select(InstitutionPeriodConfig).where(
        InstitutionPeriodConfig.institution_id == 1,
        InstitutionPeriodConfig.academic_year_id == ids["ay1"],
        InstitutionPeriodConfig.shift_id == "REGULAR",
    ).order_by(InstitutionPeriodConfig.day, InstitutionPeriodConfig.period))).scalars().all()
    assert [
        (row.id, row.day, row.period, row.start_time, row.end_time)
        for row in unchanged_configs
    ] == [
        (row.id, row.day, row.period, row.start_time, row.end_time)
        for row in saved_configs
    ]

    safe_removal_request = TimeGridPresetRequest(
        academic_year_id=ids["ay1"],
        preset_key="CUSTOM",
        shift_code="REGULAR",
        working_days=["MON"],
        daily_periods=1,
        period_duration_minutes=45,
        breaks=[],
        replace_existing_shift=True,
    )
    await calendar_service.generate_timegrid_from_preset(safe_removal_request)

    remaining_configs = (await async_db_session.execute(select(InstitutionPeriodConfig).where(
        InstitutionPeriodConfig.institution_id == 1,
        InstitutionPeriodConfig.academic_year_id == ids["ay1"],
        InstitutionPeriodConfig.shift_id == "REGULAR",
    ).order_by(InstitutionPeriodConfig.day, InstitutionPeriodConfig.period))).scalars().all()
    remaining_config_state = [
        (row.id, row.day, row.period, row.slot_label, row.start_time, row.end_time, row.duration_minutes)
        for row in remaining_configs
    ]
    remaining_time_slot_ids = (await async_db_session.execute(select(TimeSlot.id).where(
        TimeSlot.institution_id == 1,
        TimeSlot.academic_year_id == ids["ay1"],
        TimeSlot.shift_code == "REGULAR",
    ).order_by(TimeSlot.id))).scalars().all()

    assert len(remaining_config_state) == 1
    assert remaining_config_state[0][0] == saved_config_state[0][0]
    assert remaining_config_state[0][1:3] == ("MON", 1)
    assert remaining_time_slot_ids == saved_time_slot_ids

    in_place_update = TimeGridPresetRequest(
        academic_year_id=ids["ay1"],
        preset_key="CUSTOM",
        shift_code="REGULAR",
        working_days=["MON", "TUE"],
        daily_periods=2,
        period_duration_minutes=50,
        breaks=[],
        replace_existing_shift=True,
    )
    with pytest.raises(ConflictException, match="already materialized as timetable time slots"):
        await calendar_service.generate_timegrid_from_preset(in_place_update)

    unchanged_after_clock_rejection = (await async_db_session.execute(select(InstitutionPeriodConfig).where(
        InstitutionPeriodConfig.institution_id == 1,
        InstitutionPeriodConfig.academic_year_id == ids["ay1"],
        InstitutionPeriodConfig.shift_id == "REGULAR",
    ).order_by(InstitutionPeriodConfig.day, InstitutionPeriodConfig.period))).scalars().all()
    assert len(unchanged_after_clock_rejection) == 1
    assert unchanged_after_clock_rejection[0].start_time == saved_config_state[0][4]
    assert unchanged_after_clock_rejection[0].end_time == saved_config_state[0][5]

    await calendar_service.generate_timegrid_from_preset(TimeGridPresetRequest(
        academic_year_id=ids["ay1"],
        preset_key="CUSTOM",
        shift_code="REGULAR",
        working_days=["MON", "TUE"],
        daily_periods=2,
        period_duration_minutes=45,
        breaks=[],
        replace_existing_shift=True,
    ))
    updated_configs = (await async_db_session.execute(select(InstitutionPeriodConfig).where(
        InstitutionPeriodConfig.institution_id == 1,
        InstitutionPeriodConfig.academic_year_id == ids["ay1"],
        InstitutionPeriodConfig.shift_id == "REGULAR",
    ).order_by(InstitutionPeriodConfig.day, InstitutionPeriodConfig.period))).scalars().all()
    assert len(updated_configs) == 4
    assert updated_configs[0].id == saved_config_state[0][0]
    assert all(row.duration_minutes == 45 for row in updated_configs)
    assert (await async_db_session.execute(select(TimeSlot.id).where(
        TimeSlot.institution_id == 1,
        TimeSlot.academic_year_id == ids["ay1"],
        TimeSlot.shift_code == "REGULAR",
    ).order_by(TimeSlot.id))).scalars().all() == saved_time_slot_ids


@pytest.mark.asyncio
async def test_academic_year_with_calendar_configuration_cannot_be_deleted(async_db_session: AsyncSession):
    await _seed_two_tenants(async_db_session)
    academic_year = AcademicYear(
        institution_id=1,
        year=5,
        semester=1,
        label="Calendar safety regression",
        is_current=False,
    )
    async_db_session.add(academic_year)
    await async_db_session.flush()

    calendar_service = MultiCampusTimeGridService(async_db_session, institution_id=1)
    await calendar_service.generate_timegrid_from_preset(TimeGridPresetRequest(
        academic_year_id=int(academic_year.id),
        preset_key="CUSTOM",
        shift_code="REGULAR",
        working_days=["MON", "TUE"],
        daily_periods=2,
        period_duration_minutes=45,
        breaks=[],
    ))
    await InstitutionalConfigureService(async_db_session).create_time_slot(TimeSlotCreate(
        academic_year_id=int(academic_year.id),
        shift_code="REGULAR",
        day="MON",
        period=1,
        slot_label="Calendar safety P1",
        start_time=time(8, 15),
        end_time=time(9, 0),
        is_blocked=False,
    ))

    shift_ids = (await async_db_session.execute(select(CalendarShift.id).where(
        CalendarShift.institution_id == 1,
        CalendarShift.academic_year_id == academic_year.id,
    ))).scalars().all()
    period_config_ids = (await async_db_session.execute(select(InstitutionPeriodConfig.id).where(
        InstitutionPeriodConfig.institution_id == 1,
        InstitutionPeriodConfig.academic_year_id == academic_year.id,
    ))).scalars().all()
    time_slot_ids = (await async_db_session.execute(select(TimeSlot.id).where(
        TimeSlot.institution_id == 1,
        TimeSlot.academic_year_id == academic_year.id,
    ))).scalars().all()
    assert shift_ids and period_config_ids and time_slot_ids

    configure_service = InstitutionalConfigureService(async_db_session)
    with pytest.raises(ConflictException, match="calendar shifts|period configurations|time slots"):
        await configure_service.delete_academic_year(int(academic_year.id))

    assert (await async_db_session.execute(select(func.count()).select_from(AcademicYear).where(
        AcademicYear.institution_id == 1,
        AcademicYear.id == academic_year.id,
    ))).scalar_one() == 1
    assert (await async_db_session.execute(select(CalendarShift.id).where(
        CalendarShift.institution_id == 1,
        CalendarShift.academic_year_id == academic_year.id,
    ))).scalars().all() == shift_ids
    assert (await async_db_session.execute(select(InstitutionPeriodConfig.id).where(
        InstitutionPeriodConfig.institution_id == 1,
        InstitutionPeriodConfig.academic_year_id == academic_year.id,
    ))).scalars().all() == period_config_ids
    assert (await async_db_session.execute(select(TimeSlot.id).where(
        TimeSlot.institution_id == 1,
        TimeSlot.academic_year_id == academic_year.id,
    ))).scalars().all() == time_slot_ids


@pytest.mark.asyncio
async def test_multi_campus_hierarchy_cross_tenant_isolation_and_entity_profiles(async_db_session: AsyncSession):
    ids = await _seed_two_tenants(async_db_session)
    svc_t1 = MultiCampusTimeGridService(async_db_session, institution_id=1)
    svc_t2 = MultiCampusTimeGridService(async_db_session, institution_id=2)
    await svc_t1.create_shift(CalendarShiftCreate(code="REGULAR", name="Regular", is_default=True))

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
    with pytest.raises(ConflictException, match="not active in this institution"):
        await svc_t1.upsert_room_profile(RoomProfileUpsert(
            room_id=ids["room1"], allowed_shift_codes=["UNREGISTERED"],
        ))
    # Invalid shift writes do not overwrite the previously verified room profile.
    retained_shift_profile = await svc_t1.get_room_profile(ids["room1"])
    assert retained_shift_profile["allowed_shift_codes"] == ["REGULAR"]
    night_shift = await svc_t1.create_shift(CalendarShiftCreate(code="NIGHT", name="Night"))
    await svc_t1.upsert_room_profile(RoomProfileUpsert(
        room_id=ids["room1"], campus_id=campus1.id, building_id=bld1.id,
        equipment_tags=["A100", "GPU"], allowed_shift_codes=["REGULAR", "NIGHT"],
    ))
    with pytest.raises(ConflictException, match="room profiles allow it"):
        await svc_t1.update_shift(night_shift.id, CalendarShiftUpdate(is_active=False))
    with pytest.raises(ConflictException, match="room profiles allow it"):
        await svc_t1.delete_shift("NIGHT")

    campus2 = await svc_t1.create_campus(CampusCreate(code="EAST", name="East Campus"))
    bld2 = await svc_t1.create_building(BuildingCreate(
        campus_id=campus2.id, code="EAST-BLD", name="East Building", floors_count=3,
    ))
    with pytest.raises(ConflictException, match="building.*without its campus"):
        await svc_t1.upsert_room_profile(RoomProfileUpsert(
            room_id=ids["room1"], building_id=bld1.id, equipment_tags=["PROJECTOR"],
        ))
    with pytest.raises(ConflictException, match="does not belong to campus"):
        await svc_t1.upsert_room_profile(RoomProfileUpsert(
            room_id=ids["room1"], campus_id=campus1.id, building_id=bld2.id,
            equipment_tags=["PROJECTOR"],
        ))
    # Invalid hierarchy writes must leave the valid same-campus profile intact.
    retained_profile = await svc_t1.get_room_profile(ids["room1"])
    assert retained_profile["campus_id"] == campus1.id
    assert retained_profile["building_id"] == bld1.id
    assert retained_profile["equipment_tags"] == ["A100", "GPU"]

    # Both optional location fields may still be cleared together.
    cleared_profile = await svc_t1.upsert_room_profile(RoomProfileUpsert(
        room_id=ids["room1"], equipment_tags=["GPU"],
    ))
    assert cleared_profile["campus_id"] is None
    assert cleared_profile["building_id"] is None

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
    with pytest.raises(ConflictException, match="not configured for the academic year"):
        await svc_t1.upsert_section_profile(SectionProfileUpsert(
            section_id=ids["sec1"], shift_code="UNREGISTERED",
        ))
    retained_section_profile = await svc_t1.get_section_profile(ids["sec1"])
    assert retained_section_profile["shift_code"] == "REGULAR"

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
async def test_section_profile_fields_read_back_through_fresh_tenant_scoped_api_sessions(
    async_db_session: AsyncSession,
):
    ids = await _seed_two_tenants(async_db_session)
    svc_t1 = MultiCampusTimeGridService(async_db_session, institution_id=1)
    campus = await svc_t1.create_campus(CampusCreate(code="PROFILE", name="Profile Campus"))
    program = await svc_t1.create_program(
        ProgramCreate(dept_id=ids["dept1"], code="PROFILE-PROG", name="Profile Program")
    )
    regulation = await svc_t1.create_regulation(
        AcademicRegulationCreate(program_id=program.id, code="PROFILE-R25", name="Profile Regulation")
    )
    await svc_t1.create_shift(CalendarShiftCreate(
        academic_year_id=ids["ay1"], code="MORNING", name="Morning Shift",
    ))

    active_tenant = {"id": 1}
    fresh_sessions = async_sessionmaker(async_db_session.bind, expire_on_commit=False, class_=AsyncSession)

    async def fresh_db():
        async with fresh_sessions() as session:
            session.info["institution_id"] = active_tenant["id"]
            yield session

    async def tenant_admin():
        return {
            "sub": f"admin-{active_tenant['id']}@synthetic.test",
            "role": "ADMIN",
            "institution_id": active_tenant["id"],
        }

    from backend.main import app

    app.dependency_overrides[get_db] = fresh_db
    app.dependency_overrides[get_current_user] = tenant_admin
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            saved = await client.put(f"/api/v1/configure/sections/{ids['sec1']}/profile", json={
                "section_id": ids["sec1"],
                "campus_id": campus.id,
                "program_id": program.id,
                "regulation_id": regulation.id,
                "shift_code": "morning",
            })
            assert saved.status_code == 200, saved.text
            assert saved.json() == {
                "id": saved.json()["id"],
                "section_id": ids["sec1"],
                "campus_id": campus.id,
                "program_id": program.id,
                "regulation_id": regulation.id,
                "shift_code": "MORNING",
            }

            # This GET uses a newly-created AsyncSession and proves the saved
            # values survive outside the upsert request/session.
            readback = await client.get(f"/api/v1/configure/sections/{ids['sec1']}/profile")
            assert readback.status_code == 200, readback.text
            expected = {
                "id": saved.json()["id"],
                "section_id": ids["sec1"],
                "campus_id": campus.id,
                "program_id": program.id,
                "regulation_id": regulation.id,
                "shift_code": "MORNING",
            }
            assert readback.json() == expected

            # Change both the authenticated actor and DB tenant context. Tenant
            # 2 cannot list/read tenant 1's profile or attach it to its section.
            active_tenant["id"] = 2
            foreign_list = await client.get("/api/v1/configure/sections/profiles")
            assert foreign_list.status_code == 200, foreign_list.text
            assert foreign_list.json() == []
            foreign_read = await client.get(f"/api/v1/configure/sections/{ids['sec1']}/profile")
            assert foreign_read.status_code == 404, foreign_read.text
            foreign_write = await client.put(f"/api/v1/configure/sections/{ids['sec1']}/profile", json={
                "section_id": ids["sec1"],
                "campus_id": campus.id,
                "program_id": program.id,
                "regulation_id": regulation.id,
                "shift_code": "HACK",
            })
            assert foreign_write.status_code == 409, foreign_write.text

            active_tenant["id"] = 1
            unchanged = await client.get(f"/api/v1/configure/sections/{ids['sec1']}/profile")
            assert unchanged.status_code == 200, unchanged.text
            assert unchanged.json() == expected
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_assignment_api_roundtrip_rejects_practical_override_change_without_mutation(async_db_session: AsyncSession):
    from app.models.campus import AcademicRegulation
    ids = await _seed_two_tenants(async_db_session)
    async_db_session.add(AcademicRegulation(
        institution_id=1,
        code="REG-P3-LAB",
        name="Phase 3 Lab Regulation",
        min_weekly_periods=1,
        max_weekly_periods=168,
        default_lab_block_size=2,
        max_lab_block_size=2,
        is_active=True,
    ))
    await async_db_session.commit()
    active_tenant = {"id": 1}
    fresh_sessions = async_sessionmaker(async_db_session.bind, expire_on_commit=False, class_=AsyncSession)

    async def fresh_db():
        async with fresh_sessions() as session:
            session.info["institution_id"] = active_tenant["id"]
            yield session

    async def tenant_admin():
        return {
            "sub": f"admin-{active_tenant['id']}@synthetic.test",
            "role": "ADMIN",
            "institution_id": active_tenant["id"],
        }

    from backend.main import app

    app.dependency_overrides[get_db] = fresh_db
    app.dependency_overrides[get_current_user] = tenant_admin
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post("/api/v1/configure/assignments", json={
                "section_id": ids["sec1"],
                "subject_id": ids["sub1"],
                "lecture_slots_needed": 0,
                "tutorial_slots_needed": 0,
                "lab_slots_needed": 4,
                "lab_consecutive_override": 2,
            })
            assert created.status_code == 200, created.text
            assert created.json()["lab_consecutive_override"] == 2

            # This GET uses a new request/session and proves persisted read-back.
            readback = await client.get(f"/api/v1/configure/assignments?section_id={ids['sec1']}")
            assert readback.status_code == 200, readback.text
            assert len(readback.json()) == 1
            assert readback.json()[0]["id"] == created.json()["id"]
            assert readback.json()[0]["lab_consecutive_override"] == 2

            # 3 remains readable for legacy records, but cannot replace a valid value.
            changed = await client.post("/api/v1/configure/assignments", json={
                "section_id": ids["sec1"],
                "subject_id": ids["sub1"],
                "lecture_slots_needed": 0,
                "tutorial_slots_needed": 0,
                "lab_slots_needed": 4,
                "lab_consecutive_override": 3,
                "expected_updated_at": created.json()["updated_at"],
            })
            assert changed.status_code == 409, changed.text

            unchanged = await client.get(f"/api/v1/configure/assignments?section_id={ids['sec1']}")
            assert unchanged.status_code == 200, unchanged.text
            assert unchanged.json()[0]["lab_consecutive_override"] == 2

            active_tenant["id"] = 2
            foreign_write = await client.post("/api/v1/configure/assignments", json={
                "section_id": ids["sec1"],
                "subject_id": ids["sub1"],
                "lecture_slots_needed": 0,
                "tutorial_slots_needed": 0,
                "lab_slots_needed": 4,
                "lab_consecutive_override": 2,
            })
            assert foreign_write.status_code == 404, foreign_write.text

            active_tenant["id"] = 1
            final_readback = await client.get(f"/api/v1/configure/assignments?section_id={ids['sec1']}")
            assert final_readback.status_code == 200, final_readback.text
            assert len(final_readback.json()) == 1
            assert final_readback.json()[0]["lab_consecutive_override"] == 2
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_elective_basket_and_section_batch_update_api_is_tenant_scoped(async_db_session: AsyncSession):
    ids = await _seed_two_tenants(async_db_session)
    async_db_session.info["institution_id"] = 1
    from backend.main import app

    async def override_db():
        yield async_db_session

    async def admin_user():
        return {"sub": "admin@vfstr.edu", "role": "ADMIN", "institution_id": 1}

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = admin_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            basket_create = await client.post("/api/v1/configure/elective-baskets", json={
                "academic_year_id": ids["ay1"], "code": "PE-AI", "name": "Professional Elective",
                "year_level": 3, "slots_per_week": 3, "subject_ids": [ids["sub1"]],
            })
            assert basket_create.status_code == 201, basket_create.text
            basket_id = basket_create.json()["id"]
            basket_update = await client.put(f"/api/v1/configure/elective-baskets/{basket_id}", json={
                "name": "Updated Elective", "slots_per_week": 4,
            })
            assert basket_update.status_code == 200, basket_update.text
            assert basket_update.json()["name"] == "Updated Elective"
            assert basket_update.json()["slots_per_week"] == 4
            assert basket_update.json()["code"] == "PE-AI"
            assert basket_update.json()["subject_ids"] == [ids["sub1"]]

            batch_create = await client.post("/api/v1/configure/section-batches", json={
                "section_id": ids["sec1"], "batch_name": "B1", "student_count": 30,
            })
            assert batch_create.status_code == 201, batch_create.text
            batch_id = batch_create.json()["id"]
            batch_update = await client.put(f"/api/v1/configure/section-batches/{batch_id}", json={
                "student_count": 24,
            })
            assert batch_update.status_code == 200, batch_update.text
            assert batch_update.json()["student_count"] == 24
            assert batch_update.json()["section_id"] == ids["sec1"]
            assert batch_update.json()["batch_name"] == "B1"

            # IDs from another tenant cannot be supplied as destination ownership.
            invalid_basket = await client.put(f"/api/v1/configure/elective-baskets/{basket_id}", json={
                "academic_year_id": ids["ay2"],
            })
            assert invalid_basket.status_code == 409, invalid_basket.text
            invalid_batch = await client.put(f"/api/v1/configure/section-batches/{batch_id}", json={
                "section_id": ids["sec2"],
            })
            assert invalid_batch.status_code == 409, invalid_batch.text
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_calendar_shift_metadata_update_is_tenant_scoped_and_preserves_calendar(async_db_session: AsyncSession):
    ids = await _seed_two_tenants(async_db_session)
    async_db_session.info["institution_id"] = 1
    from backend.main import app

    async def override_db():
        yield async_db_session

    async def admin_user():
        return {"sub": "admin@vfstr.edu", "role": "ADMIN", "institution_id": 1}

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = admin_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            first = await client.post("/api/v1/configure/shifts", json={
                "academic_year_id": ids["ay1"], "code": "MORNING", "name": "Morning",
                "start_time": "08:00:00", "end_time": "13:00:00", "is_default": True,
            })
            second = await client.post("/api/v1/configure/shifts", json={
                "academic_year_id": ids["ay1"], "code": "EVENING", "name": "Evening",
                "start_time": "14:00:00", "end_time": "19:00:00", "is_default": False,
            })
            assert first.status_code == 201, first.text
            assert second.status_code == 201, second.text
            first_id, second_id = first.json()["id"], second.json()["id"]

            svc = MultiCampusTimeGridService(async_db_session, institution_id=1)
            await svc.generate_timegrid_from_preset(TimeGridPresetRequest(
                preset_key="CUSTOM", academic_year_id=ids["ay1"], shift_code="EVENING",
                working_days=["MON"], daily_periods=2, per_day_period_caps={"MON": 2},
                breaks=[], sync_legacy_time_slots=False,
            ))
            configs_before = await svc.list_period_configs(shift_id="EVENING", academic_year_id=ids["ay1"])
            assert len([row for row in configs_before if not row.is_blocked]) == 2

            updated = await client.put(f"/api/v1/configure/shifts/{second_id}", json={
                "name": "Evening Study", "is_default": True,
            })
            assert updated.status_code == 200, updated.text
            assert updated.json()["name"] == "Evening Study"
            assert updated.json()["is_default"] is True
            shifts = (await client.get(f"/api/v1/configure/shifts?academic_year_id={ids['ay1']}")).json()
            assert next(row for row in shifts if row["id"] == first_id)["is_default"] is False
            configs_after = await svc.list_period_configs(shift_id="EVENING", academic_year_id=ids["ay1"])
            assert [(row.day, row.period, row.start_time, row.end_time) for row in configs_after] == [
                (row.day, row.period, row.start_time, row.end_time) for row in configs_before
            ]

            protected = await client.put(f"/api/v1/configure/shifts/{second_id}", json={"is_active": False})
            assert protected.status_code == 409, protected.text

            tenant_two = MultiCampusTimeGridService(async_db_session, institution_id=2)
            async_db_session.info["institution_id"] = 2
            other_tenant_shift = await tenant_two.create_shift(CalendarShiftCreate(
                academic_year_id=ids["ay2"], code="LOCAL", name="Local", is_default=False,
            ))
            async_db_session.info["institution_id"] = 1
            foreign_update = await client.put(f"/api/v1/configure/shifts/{other_tenant_shift.id}", json={"name": "Changed"})
            assert foreign_update.status_code == 404, foreign_update.text
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_user, None)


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
async def test_phase3_safe_delete_guards_and_shift_lifecycle(async_db_session: AsyncSession, monkeypatch):
    ids = await _seed_two_tenants(async_db_session)
    async_db_session.info["institution_id"] = 1
    svc = MultiCampusTimeGridService(async_db_session, institution_id=1)
    from app.services import multi_campus_timegrid_service as timegrid_service_module
    real_scope_lock = timegrid_service_module.lock_period_config_scope
    scope_lock_calls = []

    async def record_scope_lock(db, institution_id, academic_year_id, shift_id):
        scope_lock_calls.append((institution_id, academic_year_id, shift_id))
        await real_scope_lock(db, institution_id, academic_year_id, shift_id)

    monkeypatch.setattr(timegrid_service_module, "lock_period_config_scope", record_scope_lock)

    created_shift = await svc.create_shift(CalendarShiftCreate(
        academic_year_id=ids["ay1"], code="LOCK_TEST", name="Lock Test",
    ))
    assert scope_lock_calls[-1] == (1, ids["ay1"], "LOCK_TEST")
    updated_shift = await svc.update_shift(
        created_shift.id, CalendarShiftUpdate(name="Updated Lock Test"),
    )
    assert updated_shift.name == "Updated Lock Test"
    assert scope_lock_calls[-1] == (1, ids["ay1"], "LOCK_TEST")

    c = await svc.create_campus(CampusCreate(code="SOUTH", name="South Campus"))
    b = await svc.create_building(BuildingCreate(campus_id=c.id, code="SB", name="South Block"))
    with pytest.raises(ConflictException, match="building"):
        await svc.delete_campus(c.id)
    await svc.delete_building(b.id)
    await svc.delete_campus(c.id)

    await svc.generate_timegrid_from_preset(
        TimeGridPresetRequest(preset_key="DUAL_SHIFT_MORNING_EVENING", sync_legacy_time_slots=False)
    )
    default_shift = await svc.create_shift(CalendarShiftCreate(
        academic_year_id=None, code="MAIN_DAY", name="Main Day", is_default=True,
    ))
    with pytest.raises(ConflictException, match="default"):
        await svc.delete_shift(default_shift.code)
    assert scope_lock_calls[-1] == (1, None, "MAIN_DAY")
    await svc.delete_shift("EVENING")
    assert scope_lock_calls[-1] == (1, None, "EVENING")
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
